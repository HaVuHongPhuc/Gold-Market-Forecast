import json
import sqlite3
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Literal

from gold_forecast.data.candles import Candle
from gold_forecast.time_utils import as_utc, utc_text

HORIZON = timedelta(minutes=15)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS candles (
    symbol TEXT NOT NULL, closed_at TEXT NOT NULL, opened_at TEXT NOT NULL,
    observed_at TEXT, open TEXT NOT NULL, high TEXT NOT NULL, low TEXT NOT NULL,
    close TEXT NOT NULL, volume TEXT NOT NULL, source TEXT NOT NULL,
    PRIMARY KEY (symbol, closed_at)
);
CREATE TABLE IF NOT EXISTS forecasts (
    forecast_id TEXT PRIMARY KEY NOT NULL,
    symbol TEXT NOT NULL, base_at TEXT NOT NULL, target_at TEXT NOT NULL,
    generated_at TEXT NOT NULL, base_close TEXT NOT NULL,
    prob_up REAL NOT NULL CHECK (prob_up BETWEEN 0 AND 1),
    model_version TEXT NOT NULL, feature_version TEXT NOT NULL,
    news_cutoff_at TEXT, news_event_ids TEXT NOT NULL, news_source_status TEXT NOT NULL,
    UNIQUE (symbol, base_at, target_at)
);
CREATE TABLE IF NOT EXISTS outcomes (
    forecast_id TEXT PRIMARY KEY NOT NULL REFERENCES forecasts(forecast_id),
    target_close TEXT NOT NULL, label INTEGER NOT NULL CHECK (label IN (0, 1)),
    scored_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS news_items (
    source_id TEXT NOT NULL, item_id TEXT NOT NULL, version TEXT NOT NULL,
    source_group TEXT NOT NULL CHECK (source_group IN ('economy', 'politics')),
    url TEXT NOT NULL, title TEXT NOT NULL, excerpt TEXT NOT NULL,
    published_at TEXT NOT NULL, received_at TEXT NOT NULL, processed_at TEXT,
    category TEXT CHECK (category IN ('economy', 'politics')),
    event_type TEXT, relevant INTEGER CHECK (relevant IN (0, 1)),
    summary TEXT, classifier_version TEXT,
    PRIMARY KEY (source_id, item_id, version),
    UNIQUE (url, version)
);
CREATE INDEX IF NOT EXISTS news_items_received ON news_items (received_at);
CREATE TABLE IF NOT EXISTS news_source_checks (
    source_id TEXT NOT NULL, checked_at TEXT NOT NULL,
    source_group TEXT NOT NULL CHECK (source_group IN ('economy', 'politics')),
    status TEXT NOT NULL CHECK (status IN ('ok', 'error')),
    item_count INTEGER NOT NULL, skipped_count INTEGER NOT NULL, error TEXT,
    PRIMARY KEY (source_id, checked_at)
);
CREATE TABLE IF NOT EXISTS digests (
    hour_at TEXT PRIMARY KEY NOT NULL, cutoff_at TEXT NOT NULL,
    body TEXT NOT NULL, source_ids TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reviews (
    day TEXT PRIMARY KEY NOT NULL, cutoff_at TEXT NOT NULL,
    body TEXT NOT NULL, metrics TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS model_versions (
    version TEXT PRIMARY KEY NOT NULL, artifact_path TEXT NOT NULL,
    feature_version TEXT NOT NULL, train_start_at TEXT NOT NULL, train_end_at TEXT NOT NULL,
    metrics TEXT NOT NULL, is_active INTEGER NOT NULL DEFAULT 0 CHECK (is_active IN (0, 1))
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_model ON model_versions (is_active)
WHERE is_active = 1;
CREATE TABLE IF NOT EXISTS outbox (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('forecast', 'digest', 'review')),
    content_id TEXT NOT NULL,
    destination TEXT NOT NULL CHECK (length(trim(destination)) > 0),
    payload TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'sending', 'sent', 'uncertain', 'expired', 'failed')),
    expires_at TEXT, last_attempt_at TEXT, next_attempt_at TEXT, message_id TEXT,
    UNIQUE (kind, content_id, destination)
);
"""


@dataclass(frozen=True)
class Forecast:
    forecast_id: str
    symbol: str
    base_at: datetime
    target_at: datetime
    generated_at: datetime
    base_close: Decimal
    prob_up: float
    model_version: str
    feature_version: str

    def __post_init__(self) -> None:
        base = as_utc(self.base_at)
        target = as_utc(self.target_at)
        generated = as_utc(self.generated_at)
        if target - base != HORIZON or not base <= generated < target:
            raise ValueError("forecast requires a 15-minute horizon and a valid generation time")
        if not self.base_close.is_finite() or self.base_close <= 0:
            raise ValueError("base_close must be a finite positive price")
        if not 0 <= self.prob_up <= 1:
            raise ValueError("prob_up must be between zero and one")


@dataclass(frozen=True)
class Outcome:
    forecast_id: str
    target_close: Decimal
    label: int
    scored_at: datetime


@dataclass(frozen=True)
class NewsItem:
    source_id: str
    item_id: str
    version: str
    source_group: Literal["economy", "politics"]
    url: str
    title: str
    excerpt: str
    published_at: datetime
    received_at: datetime


@dataclass(frozen=True)
class Delivery:
    destination: str
    payload: str


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True)


class Storage:
    """One SQLite connection with short, explicitly scoped write transactions."""

    def __init__(self, path: Path | str):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, autocommit=True)
        self._db.row_factory = sqlite3.Row
        try:
            self._db.execute("PRAGMA foreign_keys = ON")
            self._db.executescript("BEGIN IMMEDIATE;\n" + _SCHEMA + "\nCOMMIT;")
        except BaseException:
            self._db.close()
            raise

    def __enter__(self) -> "Storage":
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()

    def close(self) -> None:
        """Close this storage connection when it is managed outside a with block."""
        self._db.close()

    @contextmanager
    def _transaction(self) -> Iterator[None]:
        self._db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self._db.execute("COMMIT")
        except BaseException:
            if self._db.in_transaction:
                self._db.execute("ROLLBACK")
            raise

    def save_candles(self, candles: Iterable[Candle]) -> int:
        values = (
            (c.symbol, utc_text(c.closed_at), utc_text(c.opened_at),
             utc_text(c.observed_at) if c.observed_at else None,
             str(c.open), str(c.high), str(c.low), str(c.close), str(c.volume), c.source)
            for c in candles
        )
        with self._transaction():
            return self._db.executemany(
                """INSERT INTO candles
                   (symbol, closed_at, opened_at, observed_at, open, high, low, close, volume, source)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT (symbol, closed_at) DO NOTHING""",
                values,
            ).rowcount

    def candles_since(self, symbol: str, since: datetime) -> tuple[Candle, ...]:
        rows = self._db.execute(
            """SELECT * FROM candles WHERE symbol = ? AND closed_at >= ?
               ORDER BY closed_at""", (symbol, utc_text(since)),
        )
        return tuple(Candle(
            row["symbol"], as_utc(row["opened_at"]), as_utc(row["closed_at"]),
            as_utc(row["observed_at"]) if row["observed_at"] else None,
            *(Decimal(row[key]) for key in ("open", "high", "low", "close", "volume")),
            row["source"],
        ) for row in rows)

    def save_forecast(
        self, forecast: Forecast, delivery: Delivery | None = None, *,
        news_cutoff_at: datetime | None = None,
        news_event_ids: Iterable[str | list[str]] = (),
        news_source_status: dict | None = None,
    ) -> bool:
        generated_at = as_utc(forecast.generated_at)
        if news_cutoff_at is not None and as_utc(news_cutoff_at) > generated_at:
            raise ValueError("news cutoff cannot follow forecast generation")
        base = utc_text(forecast.base_at)
        deadline = utc_text(forecast.target_at)
        with self._transaction():
            written = self._db.execute(
                """INSERT INTO forecasts
                   (forecast_id, symbol, base_at, target_at, generated_at, base_close,
                    prob_up, model_version, feature_version, news_cutoff_at, news_event_ids,
                    news_source_status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT DO NOTHING""",
                (forecast.forecast_id, forecast.symbol, base, deadline,
                 utc_text(generated_at), str(forecast.base_close), forecast.prob_up,
                 forecast.model_version, forecast.feature_version,
                 utc_text(news_cutoff_at) if news_cutoff_at else None,
                 _json(list(news_event_ids)), _json(news_source_status or {})),
            ).rowcount
            if not written:
                existing = self._db.execute(
                    "SELECT 1 FROM forecasts WHERE symbol = ? AND base_at = ? AND target_at = ?",
                    (forecast.symbol, base, deadline),
                ).fetchone()
                if existing is None:
                    raise ValueError("forecast_id already identifies a different forecast")
                return False
            if delivery is not None:
                self._enqueue("forecast", forecast.forecast_id, delivery, deadline)
        return True

    def has_forecast(self, symbol: str, base_at: datetime) -> bool:
        return self._db.execute(
            "SELECT 1 FROM forecasts WHERE symbol = ? AND base_at = ?",
            (symbol, utc_text(base_at)),
        ).fetchone() is not None

    def unscored_matches(self, as_of: datetime) -> list[sqlite3.Row]:
        stamp = utc_text(as_of)
        return self._db.execute(
            """SELECT f.forecast_id, f.base_close, c.close AS target_close
               FROM forecasts f
               JOIN candles c ON c.symbol = f.symbol AND c.closed_at = f.target_at
               LEFT JOIN outcomes o ON o.forecast_id = f.forecast_id
               WHERE o.forecast_id IS NULL AND f.target_at <= ?
                 AND (c.observed_at IS NULL OR c.observed_at <= ?)
               ORDER BY f.base_at, f.forecast_id""",
            (stamp, stamp),
        ).fetchall()

    def save_outcomes(self, outcomes: Iterable[Outcome]) -> int:
        with self._transaction():
            return self._db.executemany(
                """INSERT INTO outcomes (forecast_id, target_close, label, scored_at)
                   VALUES (?, ?, ?, ?) ON CONFLICT (forecast_id) DO NOTHING""",
                ((o.forecast_id, str(o.target_close), o.label, utc_text(o.scored_at))
                 for o in outcomes),
            ).rowcount

    def forecast_results(
        self, symbol: str, *, as_of: datetime | None = None,
    ) -> list[sqlite3.Row]:
        stamp = utc_text(as_of) if as_of is not None else None
        return self._db.execute(
            """SELECT f.*, o.target_close, o.label, o.scored_at
               FROM forecasts f
               LEFT JOIN outcomes o ON o.forecast_id = f.forecast_id
                 AND (? IS NULL OR o.scored_at <= ?)
               WHERE f.symbol = ? AND (? IS NULL OR f.generated_at <= ?)
               ORDER BY f.base_at, f.forecast_id""",
            (stamp, stamp, symbol, stamp, stamp),
        ).fetchall()

    def record_news_poll(
        self, source_id: str, source_group: str, checked_at: datetime,
        items: Iterable[NewsItem] = (), *, skipped_count: int = 0, error: str | None = None,
    ) -> int:
        articles = tuple(items)
        if error is not None and articles:
            raise ValueError("a failed poll cannot include articles")
        if any(
            item.source_id != source_id or item.source_group != source_group
            for item in articles
        ):
            raise ValueError("all articles must belong to the polled source")
        with self._transaction():
            written = self._db.execute(
                """INSERT INTO news_source_checks
                   (source_id, checked_at, source_group, status, item_count, skipped_count, error)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT (source_id, checked_at) DO NOTHING""",
                (source_id, utc_text(checked_at), source_group,
                 "error" if error is not None else "ok", len(articles), skipped_count, error),
            ).rowcount
            if not written:
                return 0
            return self._db.executemany(
                """INSERT INTO news_items
                   (source_id, item_id, version, source_group, url, title, excerpt,
                    published_at, received_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING""",
                ((item.source_id, item.item_id, item.version, item.source_group,
                  item.url, item.title, item.excerpt, utc_text(item.published_at),
                  utc_text(item.received_at)) for item in articles),
            ).rowcount

    def pending_news(self, as_of: datetime, limit: int) -> list[sqlite3.Row]:
        stamp = utc_text(as_of)
        return self._db.execute(
            """SELECT * FROM news_items WHERE processed_at IS NULL
                 AND published_at <= ? AND received_at <= ?
               ORDER BY received_at DESC, rowid DESC LIMIT ?""",
            (stamp, stamp, limit),
        ).fetchall()

    def save_archived_event(
        self, item: NewsItem, *, category: str, event_type: str, relevant: bool,
        summary: str, processed_at: datetime, classifier_version: str,
    ) -> None:
        self._db.execute(
            """INSERT INTO news_items (
                   source_id, item_id, version, source_group, url, title, excerpt,
                   published_at, received_at, processed_at, category, event_type,
                   relevant, summary, classifier_version
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT DO NOTHING""",
            (item.source_id, item.item_id, item.version, item.source_group, item.url,
             item.title, item.excerpt, utc_text(item.published_at), utc_text(item.received_at),
             utc_text(processed_at), category, event_type, int(relevant), summary, classifier_version),
        )

    def classify_news(
        self, source_id: str, item_id: str, version: str, *, category: str,
        event_type: str, relevant: bool, summary: str, processed_at: datetime,
        classifier_version: str,
    ) -> bool:
        stamp = utc_text(processed_at)
        return bool(self._db.execute(
            """UPDATE news_items
               SET category = ?, event_type = ?, relevant = ?, summary = ?,
                   processed_at = ?, classifier_version = ?
               WHERE source_id = ? AND item_id = ? AND version = ?
                 AND processed_at IS NULL AND published_at <= ? AND received_at <= ?""",
            (category, event_type, int(relevant), summary, stamp, classifier_version,
             source_id, item_id, version, stamp, stamp),
        ).rowcount)

    def eligible_news(self, cutoff: datetime, *, since: datetime | None = None) -> list[sqlite3.Row]:
        stamp = utc_text(cutoff)
        earliest = utc_text(since) if since else None
        return self._db.execute(
            """WITH versions AS (
                   SELECT *, row_number() OVER (
                       PARTITION BY source_id, item_id ORDER BY received_at DESC, rowid DESC
                   ) AS rank
                   FROM news_items
                   WHERE published_at < ? AND received_at < ? AND processed_at < ?
               )
               SELECT * FROM versions WHERE rank = 1 AND relevant = 1
                 AND (? IS NULL OR published_at >= ?)
               ORDER BY published_at, source_id, item_id""",
            (stamp, stamp, stamp, earliest, earliest),
        ).fetchall()

    def source_classification_pending(self, source_id: str, cutoff: datetime) -> bool:
        stamp = utc_text(cutoff)
        return self._db.execute(
            """SELECT 1 FROM news_items WHERE source_id = ? AND received_at < ?
               AND published_at >= ? AND published_at < ?
               AND (processed_at IS NULL OR processed_at >= ?)
               LIMIT 1""", (source_id, stamp, utc_text(cutoff - timedelta(days=1)), stamp, stamp)
        ).fetchone() is not None

    def latest_news_checks(self, cutoff: datetime) -> list[sqlite3.Row]:
        return self._db.execute(
            """SELECT s.* FROM news_source_checks s
               JOIN (
                   SELECT source_id, max(checked_at) AS checked_at
                   FROM news_source_checks WHERE checked_at <= ? GROUP BY source_id
               ) latest USING (source_id, checked_at)
               ORDER BY source_id""",
            (utc_text(cutoff),),
        ).fetchall()

    def save_digest(
        self, hour_at: datetime, cutoff_at: datetime, body: str,
        source_ids: Iterable[Sequence[str]], delivery: Delivery | None = None,
    ) -> bool:
        """Save one hourly digest and its outbox row in the same transaction.

        Every article is identified by (source_id, item_id, version) and must be relevant,
        received and classified before the cutoff.
        """
        key = utc_text(hour_at)
        cutoff = utc_text(cutoff_at)
        articles = [list(article) for article in source_ids]
        if cutoff < key:
            raise ValueError("a digest cutoff cannot precede its hour")
        if not articles or any(len(article) != 3 for article in articles):
            raise ValueError("a digest needs (source_id, item_id, version) for each article")
        with self._transaction():
            for source_id, item_id, version in articles:
                if self._db.execute(
                    """SELECT 1 FROM news_items
                       WHERE source_id = ? AND item_id = ? AND version = ? AND relevant = 1
                         AND published_at < ? AND received_at < ? AND processed_at < ?""",
                    (source_id, item_id, version, cutoff, cutoff, cutoff),
                ).fetchone() is None:
                    raise ValueError("digest articles must be relevant and processed before the cutoff")
            written = self._db.execute(
                """INSERT INTO digests (hour_at, cutoff_at, body, source_ids)
                   VALUES (?, ?, ?, ?) ON CONFLICT (hour_at) DO NOTHING""",
                (key, cutoff, body, _json(articles)),
            ).rowcount
            if written and delivery is not None:
                self._enqueue("digest", key, delivery)
        return bool(written)

    def has_digest(self, hour_at: datetime) -> bool:
        return self._db.execute(
            "SELECT 1 FROM digests WHERE hour_at = ?", (utc_text(hour_at),)
        ).fetchone() is not None

    def latest_digest(self, before: datetime | None = None) -> sqlite3.Row | None:
        """The newest digest at or before `before`. Quiet hours keep this one in the channel."""
        stamp = utc_text(before) if before is not None else None
        return self._db.execute(
            """SELECT * FROM digests WHERE (? IS NULL OR hour_at <= ?)
               ORDER BY hour_at DESC LIMIT 1""", (stamp, stamp),
        ).fetchone()

    def digested_news(self, before: datetime, *, since: datetime | None = None) -> list[sqlite3.Row]:
        """Article versions shown in digests for hours before `before`, oldest first."""
        keys = set()
        for row in self._db.execute(
            "SELECT source_ids FROM digests WHERE hour_at < ?", (utc_text(before),)
        ):
            keys.update(tuple(article) for article in json.loads(row["source_ids"]))
        earliest = utc_text(since) if since is not None else None
        rows = (self._db.execute(
            """SELECT * FROM news_items WHERE source_id = ? AND item_id = ? AND version = ?
                 AND (? IS NULL OR published_at >= ?)""",
            (*article, earliest, earliest),
        ).fetchone() for article in keys)
        return sorted((row for row in rows if row is not None),
                      key=lambda row: (row["received_at"], row["source_id"], row["item_id"]))

    def save_review(
        self, day: str, cutoff_at: datetime, body: str, metrics: dict,
        delivery: Delivery | None = None,
    ) -> bool:
        with self._transaction():
            written = self._db.execute(
                """INSERT INTO reviews (day, cutoff_at, body, metrics)
                   VALUES (?, ?, ?, ?) ON CONFLICT (day) DO NOTHING""",
                (day, utc_text(cutoff_at), body, _json(metrics)),
            ).rowcount
            if written and delivery is not None:
                self._enqueue("review", day, delivery)
        return bool(written)

    def register_model(
        self, version: str, artifact_path: Path | str, feature_version: str,
        train_start_at: datetime, train_end_at: datetime, metrics: dict,
    ) -> bool:
        start, end = utc_text(train_start_at), utc_text(train_end_at)
        if start > end:
            raise ValueError("training start must precede training end")
        return bool(self._db.execute(
            """INSERT INTO model_versions
               (version, artifact_path, feature_version, train_start_at, train_end_at, metrics)
               VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (version) DO NOTHING""",
            (version, str(artifact_path), feature_version, start, end, _json(metrics)),
        ).rowcount)

    def set_active_model(self, version: str) -> None:
        with self._transaction():
            self._db.execute("UPDATE model_versions SET is_active = 0 WHERE is_active = 1")
            if not self._db.execute(
                "UPDATE model_versions SET is_active = 1 WHERE version = ?", (version,)
            ).rowcount:
                raise ValueError(f"unknown model version: {version}")

    def active_model(self) -> sqlite3.Row | None:
        return self._db.execute(
            "SELECT * FROM model_versions WHERE is_active = 1"
        ).fetchone()

    def _enqueue(
        self, kind: str, content_id: str, delivery: Delivery, expires_at: str | None = None,
    ) -> None:
        self._db.execute(
            """INSERT INTO outbox (kind, content_id, destination, payload, expires_at)
               VALUES (?, ?, ?, ?, ?) ON CONFLICT (kind, content_id, destination) DO NOTHING""",
            (kind, content_id, delivery.destination, delivery.payload, expires_at),
        )

    def claim_delivery(self, now: datetime, *, destination: str | None = None) -> sqlite3.Row | None:
        stamp = utc_text(now)
        with self._transaction():
            self._db.execute(
                """UPDATE outbox SET status = 'expired'
                   WHERE status = 'pending' AND expires_at <= ?
                     AND (? IS NULL OR destination = ?)""", (stamp, destination, destination),
            )
            rows = self._db.execute(
                """UPDATE outbox SET status = 'sending', last_attempt_at = ?
                   WHERE id = (
                       SELECT id FROM outbox WHERE status = 'pending'
                         AND (next_attempt_at IS NULL OR next_attempt_at <= ?)
                         AND (? IS NULL OR destination = ?)
                       ORDER BY id LIMIT 1
                   ) RETURNING *""",
                (stamp, stamp, destination, destination),
            ).fetchall()
            return rows[0] if rows else None

    def finish_delivery(
        self, delivery_id: int, status: Literal["sent", "uncertain", "failed", "pending", "expired"], *,
        message_id: str | None = None, retry_at: datetime | None = None,
    ) -> bool:
        if status not in {"sent", "uncertain", "failed", "pending", "expired"}:
            raise ValueError("invalid delivery completion status")
        if status == "pending" and retry_at is None:
            raise ValueError("pending deliveries need a retry time")
        if status == "sent" and not message_id:
            raise ValueError("sent deliveries need a confirmed message ID")
        return bool(self._db.execute(
            """UPDATE outbox SET status = ?, message_id = ?, next_attempt_at = ?
               WHERE id = ? AND status = 'sending'""",
            (status, message_id, utc_text(retry_at) if retry_at else None, delivery_id),
        ).rowcount)

    def recover_interrupted_deliveries(self, *, destination: str | None = None) -> int:
        """Call once on startup, before any sender is running."""
        return self._db.execute(
            """UPDATE outbox SET status = 'uncertain' WHERE status = 'sending'
               AND (? IS NULL OR destination = ?)""", (destination, destination),
        ).rowcount

    def delivery_results(self, destination: str) -> list[sqlite3.Row]:
        return self._db.execute(
            "SELECT * FROM outbox WHERE destination = ? ORDER BY id", (destination,)
        ).fetchall()

