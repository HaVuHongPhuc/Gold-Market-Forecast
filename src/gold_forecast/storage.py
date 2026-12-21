import json
import re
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
CREATE TABLE IF NOT EXISTS market_data_checks (
    check_id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL, base_at TEXT NOT NULL, checked_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('ok', 'missing_expected_candle', 'error')),
    request_latency_seconds REAL, latest_closed_at TEXT, latest_observed_at TEXT,
    candle_age_seconds REAL, base_candle_observed_at TEXT, error TEXT
);
CREATE INDEX IF NOT EXISTS market_data_checks_recent
    ON market_data_checks (symbol, checked_at DESC);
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
    timing TEXT NOT NULL DEFAULT 'observed'
        CHECK (timing IN ('observed', 'simulated', 'fixture', 'legacy_unknown')),
    review_required INTEGER NOT NULL DEFAULT 0 CHECK (review_required IN (0, 1)),
    review_reason TEXT, review_marked_at TEXT,
    PRIMARY KEY (source_id, item_id, version),
    UNIQUE (url, version)
);
CREATE INDEX IF NOT EXISTS news_items_received ON news_items (received_at);
CREATE TABLE IF NOT EXISTS news_source_checks (
    source_id TEXT NOT NULL, checked_at TEXT NOT NULL,
    source_group TEXT NOT NULL CHECK (source_group IN ('economy', 'politics')),
    status TEXT NOT NULL CHECK (status IN ('ok', 'error')),
    item_count INTEGER NOT NULL, skipped_count INTEGER NOT NULL, error TEXT,
    status_code INTEGER CHECK (status_code IS NULL OR status_code BETWEEN 100 AND 599),
    inserted_count INTEGER NOT NULL DEFAULT 0,
    timing TEXT NOT NULL DEFAULT 'observed'
        CHECK (timing IN ('observed', 'simulated', 'fixture', 'legacy_unknown')),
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
    expires_at TEXT, created_at TEXT, last_attempt_at TEXT, next_attempt_at TEXT,
    sent_at TEXT, message_id TEXT,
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
    timing: Literal["observed", "simulated", "fixture"] = "observed"

    def __post_init__(self) -> None:
        if self.timing not in {"observed", "simulated", "fixture"}:
            raise ValueError("invalid news item timing provenance")


@dataclass(frozen=True)
class Delivery:
    destination: str
    payload: str


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True)


def _sanitize_source_error(error: str | None) -> str | None:
    if error is None:
        return None
    value = " ".join(str(error).split())
    value = re.sub(
        r"(?i)\b(authorization|api[_-]?key|token|secret|password)(\s*[:=]\s*)\S+",
        r"\1\2[redacted]", value,
    )
    value = re.sub(r"(?i)\bbearer\s+\S+", "Bearer [redacted]", value)
    value = re.sub(
        r"(?i)([?&](?:api[_-]?key|token|secret|password)=)[^&#\s]*",
        r"\1[redacted]", value,
    )
    value = re.sub(r"[\x00-\x1f\x7f]", " ", value)
    value = " ".join(value.split())[:240]
    return value or None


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
            self._migrate_news_trace_schema()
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

    def _migrate_news_trace_schema(self) -> None:
        """Add provenance columns to databases created before T045."""
        with self._transaction():
            news_columns = {
                row["name"] for row in self._db.execute("PRAGMA table_info(news_items)")
            }
            if "timing" not in news_columns:
                self._db.execute(
                    """ALTER TABLE news_items ADD COLUMN timing TEXT NOT NULL
                       DEFAULT 'legacy_unknown'
                       CHECK (timing IN ('observed', 'simulated', 'fixture', 'legacy_unknown'))"""
                )
            if "review_required" not in news_columns:
                self._db.execute(
                    "ALTER TABLE news_items ADD COLUMN review_required INTEGER NOT NULL DEFAULT 0"
                )
            if "review_reason" not in news_columns:
                self._db.execute("ALTER TABLE news_items ADD COLUMN review_reason TEXT")
            if "review_marked_at" not in news_columns:
                self._db.execute("ALTER TABLE news_items ADD COLUMN review_marked_at TEXT")
            self._db.execute(
                """UPDATE news_items SET timing = 'simulated'
                   WHERE timing = 'legacy_unknown' AND classifier_version = 'simulated'"""
            )
            self._db.execute(
                """UPDATE news_items SET timing = 'fixture'
                   WHERE timing = 'legacy_unknown' AND classifier_version = 'fixture'"""
            )

            check_columns = {
                row["name"] for row in self._db.execute("PRAGMA table_info(news_source_checks)")
            }
            if "status_code" not in check_columns:
                self._db.execute(
                    """ALTER TABLE news_source_checks ADD COLUMN status_code INTEGER
                       CHECK (status_code IS NULL OR status_code BETWEEN 100 AND 599)"""
                )
            if "inserted_count" not in check_columns:
                self._db.execute(
                    "ALTER TABLE news_source_checks ADD COLUMN inserted_count INTEGER NOT NULL DEFAULT 0"
                )
            if "timing" not in check_columns:
                self._db.execute(
                    """ALTER TABLE news_source_checks ADD COLUMN timing TEXT NOT NULL
                       DEFAULT 'legacy_unknown'
                       CHECK (timing IN ('observed', 'simulated', 'fixture', 'legacy_unknown'))"""
                )
            outbox_columns = {
                row["name"] for row in self._db.execute("PRAGMA table_info(outbox)")
            }
            if "sent_at" not in outbox_columns:
                self._db.execute("ALTER TABLE outbox ADD COLUMN sent_at TEXT")
            if "created_at" not in outbox_columns:
                self._db.execute("ALTER TABLE outbox ADD COLUMN created_at TEXT")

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

    def latest_candles(self, symbol: str, limit: int) -> list[sqlite3.Row]:
        """The newest saved five-minute candles, returned oldest first."""
        rows = self._db.execute(
            """SELECT opened_at, open, high, low, close, volume FROM candles
               WHERE symbol = ? ORDER BY closed_at DESC LIMIT ?""", (symbol, limit),
        ).fetchall()
        return rows[::-1]

    def record_market_check(
        self, symbol: str, base_at: datetime, checked_at: datetime, *,
        status: Literal['ok', 'missing_expected_candle', 'error'],
        request_latency_seconds: float | None = None,
        latest_closed_at: datetime | None = None,
        latest_observed_at: datetime | None = None,
        candle_age_seconds: float | None = None,
        base_candle_observed_at: datetime | None = None,
        error: str | None = None,
    ) -> None:
        """Persist one live REST attempt and whether it returned the exact forecast candle."""
        with self._transaction():
            self._db.execute(
                """INSERT INTO market_data_checks
                   (symbol, base_at, checked_at, status, request_latency_seconds,
                    latest_closed_at, latest_observed_at, candle_age_seconds,
                    base_candle_observed_at, error)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (symbol, utc_text(base_at), utc_text(checked_at), status,
                 request_latency_seconds,
                 utc_text(latest_closed_at) if latest_closed_at else None,
                 utc_text(latest_observed_at) if latest_observed_at else None,
                 candle_age_seconds,
                 utc_text(base_candle_observed_at) if base_candle_observed_at else None,
                 _sanitize_source_error(error)),
            )

    def market_data_checks(self, symbol: str, limit: int = 50) -> list[sqlite3.Row]:
        if not 1 <= limit <= 100:
            raise ValueError("market check limit must be between 1 and 100")
        return self._db.execute(
            """SELECT * FROM market_data_checks WHERE symbol = ?
               ORDER BY checked_at DESC, check_id DESC LIMIT ?""", (symbol, limit),
        ).fetchall()

    def latest_saved_articles(self, cutoff: datetime, *, limit_per_group: int = 1
                              ) -> tuple[sqlite3.Row, ...]:
        """Return latest saved observed articles for display fallback, including pending ones.

        These rows are display context only and must not be fed back into forecast features.
        """
        stamp = utc_text(cutoff)
        rows = []
        for group in ("economy", "politics"):
            rows.extend(self._db.execute(
                """SELECT source_id, item_id, version, source_group, category, relevant,
                          title, excerpt, summary, url, published_at, received_at, processed_at
                   FROM news_items
                   WHERE source_group = ? AND timing = 'observed'
                     AND published_at <= ?
                     AND received_at <= ? AND (processed_at IS NULL OR processed_at <= ?)
                   ORDER BY published_at DESC, received_at DESC LIMIT ?""",
                (group, stamp, stamp, stamp, limit_per_group),
            ).fetchall())
        return tuple(rows)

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
                self._enqueue("forecast", forecast.forecast_id, delivery, deadline, generated_at)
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

    def recent_forecasts(self, *, since: datetime | None = None, limit: int = 20
                         ) -> list[sqlite3.Row]:
        """Newest forecasts first, with their outcome when already graded."""
        earliest = utc_text(since) if since else None
        return self._db.execute(
            """SELECT f.forecast_id, f.symbol, f.base_at, f.target_at, f.generated_at,
                      f.base_close, f.prob_up, f.model_version,
                      o.target_close, o.label, o.scored_at
               FROM forecasts f LEFT JOIN outcomes o USING (forecast_id)
               WHERE (? IS NULL OR f.base_at >= ?)
               ORDER BY f.base_at DESC LIMIT ?""",
            (earliest, earliest, limit),
        ).fetchall()

    def forecast_evidence(self, forecast_id: str) -> dict | None:
        """The news versions and source statuses recorded when a forecast was made."""
        row = self._db.execute(
            """SELECT news_cutoff_at, news_event_ids, news_source_status
               FROM forecasts WHERE forecast_id = ?""", (forecast_id,),
        ).fetchone()
        if row is None:
            return None
        references = json.loads(row["news_event_ids"])
        items = []
        for reference in references:
            if not isinstance(reference, list) or len(reference) != 3:
                continue
            found = self._db.execute(
                """SELECT source_id, source_group, category, title, summary, url,
                          published_at, received_at, processed_at
                   FROM news_items WHERE source_id = ? AND item_id = ? AND version = ?""",
                reference,
            ).fetchone()
            if found is not None:
                items.append(dict(found))
        return {"news_cutoff_at": row["news_cutoff_at"],
                "source_status": json.loads(row["news_source_status"]),
                "items": items, "missing": len(references) - len(items)}

    def news_between(self, start: datetime, end: datetime, *, limit: int = 200
                     ) -> list[sqlite3.Row]:
        """Relevant observed articles published in a period, latest version of each."""
        return self._db.execute(
            """WITH versions AS (
                   SELECT *, row_number() OVER (
                       PARTITION BY source_id, item_id ORDER BY received_at DESC, rowid DESC
                   ) AS rank
                   FROM news_items WHERE timing = 'observed' AND received_at <= ?
               )
               SELECT source_id, item_id, category, title, url, published_at, received_at
               FROM versions
               WHERE rank = 1 AND relevant = 1 AND published_at >= ? AND published_at <= ?
               ORDER BY published_at DESC LIMIT ?""",
            (utc_text(end), utc_text(start), utc_text(end), limit),
        ).fetchall()

    def record_news_poll(
        self, source_id: str, source_group: str, checked_at: datetime,
        items: Iterable[NewsItem] = (), *, skipped_count: int = 0, error: str | None = None,
        status_code: int | None = None,
        timing: Literal["observed", "simulated", "fixture"] = "observed",
    ) -> int:
        articles = tuple(items)
        safe_error = _sanitize_source_error(error)
        if status_code is not None and not 100 <= status_code <= 599:
            raise ValueError("source HTTP status code must be between 100 and 599")
        if timing not in {"observed", "simulated", "fixture"}:
            raise ValueError("invalid source check timing")
        if skipped_count < 0:
            raise ValueError("skipped_count cannot be negative")
        if safe_error is not None and articles:
            raise ValueError("a failed poll cannot include articles")
        if any(
            item.source_id != source_id or item.source_group != source_group
            for item in articles
        ):
            raise ValueError("all articles must belong to the polled source")
        with self._transaction():
            written = self._db.execute(
                """INSERT INTO news_source_checks
                   (source_id, checked_at, source_group, status, item_count, skipped_count,
                    error, status_code, inserted_count, timing)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                   ON CONFLICT (source_id, checked_at) DO NOTHING""",
                (source_id, utc_text(checked_at), source_group,
                 "error" if safe_error is not None else "ok", len(articles), skipped_count,
                 safe_error, status_code, timing),
            ).rowcount
            if not written:
                return 0
            inserted = self._db.executemany(
                """INSERT INTO news_items
                   (source_id, item_id, version, source_group, url, title, excerpt,
                    published_at, received_at, timing)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING""",
                ((item.source_id, item.item_id, item.version, item.source_group,
                  item.url, item.title, item.excerpt, utc_text(item.published_at),
                  utc_text(item.received_at), item.timing) for item in articles),
            ).rowcount
            self._db.execute(
                """UPDATE news_source_checks SET inserted_count = ?
                   WHERE source_id = ? AND checked_at = ?""",
                (inserted, source_id, utc_text(checked_at)),
            )
            return inserted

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
                   relevant, summary, classifier_version, timing
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT DO NOTHING""",
            (item.source_id, item.item_id, item.version, item.source_group, item.url,
             item.title, item.excerpt, utc_text(item.published_at), utc_text(item.received_at),
             utc_text(processed_at), category, event_type, int(relevant), summary,
             classifier_version, item.timing),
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
                   processed_at = ?, classifier_version = ?, review_required = 0,
                   review_reason = NULL, review_marked_at = NULL
               WHERE source_id = ? AND item_id = ? AND version = ?
                 AND processed_at IS NULL AND published_at <= ? AND received_at <= ?""",
            (category, event_type, int(relevant), summary, stamp, classifier_version,
             source_id, item_id, version, stamp, stamp),
        ).rowcount)

    def mark_news_for_review(
        self, source_id: str, item_id: str, version: str, *, reason: str,
        marked_at: datetime,
    ) -> bool:
        """Keep failed classifications pending and expose a sanitized review marker."""
        return bool(self._db.execute(
            """UPDATE news_items SET review_required = 1, review_reason = ?,
                   review_marked_at = ?
               WHERE source_id = ? AND item_id = ? AND version = ? AND processed_at IS NULL""",
            (_sanitize_source_error(reason), utc_text(marked_at), source_id, item_id, version),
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
            """SELECT s.*,
                      (SELECT max(ok.checked_at) FROM news_source_checks ok
                       WHERE ok.source_id = s.source_id AND ok.status = 'ok'
                         AND ok.checked_at <= ?) AS last_success_at
               FROM news_source_checks s
               JOIN (
                   SELECT source_id, max(checked_at) AS checked_at
                   FROM news_source_checks WHERE checked_at <= ? GROUP BY source_id
               ) latest USING (source_id, checked_at)
               ORDER BY source_id""",
            (utc_text(cutoff), utc_text(cutoff)),
        ).fetchall()

    def news_freshness(self, cutoff: datetime, *, poll_interval_seconds: int = 300,
                       stale_after_seconds: int = 900) -> list[dict]:
        """Return source status and observed timing metrics without inventing timestamps."""
        if poll_interval_seconds <= 0 or stale_after_seconds <= 0:
            raise ValueError("freshness intervals must be positive")
        cutoff = as_utc(cutoff)
        checks = self.latest_news_checks(cutoff)
        result = []
        for check in checks:
            checked_at = as_utc(check["checked_at"])
            success_at = as_utc(check["last_success_at"]) if check["last_success_at"] else None
            age_seconds = max(0, int((cutoff - success_at).total_seconds())) if success_at else None
            if check["status"] != "ok":
                status = "error"
            elif age_seconds is None or age_seconds > stale_after_seconds:
                status = "stale"
            elif check["item_count"] == 0:
                status = "active_no_new_items"
            else:
                status = "active_with_items"
            rows = self._db.execute(
                """SELECT published_at, received_at, processed_at FROM news_items
                   WHERE source_id = ? AND timing = 'observed' AND received_at <= ?
                   ORDER BY received_at DESC LIMIT 500""",
                (check["source_id"], utc_text(cutoff)),
            ).fetchall()
            lags = [(as_utc(row["received_at"]) - as_utc(row["published_at"])).total_seconds()
                    for row in rows]
            process_lags = [(as_utc(row["processed_at"]) - as_utc(row["received_at"])).total_seconds()
                            for row in rows if row["processed_at"]]
            result.append({
                "source_id": check["source_id"], "group": check["source_group"],
                "status": status, "last_check_at": utc_text(checked_at),
                "last_success_at": utc_text(success_at) if success_at else None,
                "last_success_age_seconds": age_seconds,
                "latest_observed_article_age_seconds": (
                    max(0, int((cutoff - as_utc(rows[0]["published_at"])).total_seconds()))
                    if rows else None
                ),
                "missed_cycles_since_success": (max(0, age_seconds // poll_interval_seconds - 1)
                                                  if age_seconds is not None else None),
                "success_rate_24h": self._source_success_rate(check["source_id"], cutoff),
                "publish_to_receive_seconds_avg": (sum(lags) / len(lags) if lags else None),
                "receive_to_process_seconds_avg": (sum(process_lags) / len(process_lags)
                                                     if process_lags else None),
                "timing_basis": "observed" if lags else "no_verified_article_timing",
            })
        return result

    def _source_success_rate(self, source_id: str, cutoff: datetime) -> float | None:
        since = utc_text(cutoff - timedelta(hours=24))
        rows = self._db.execute(
            "SELECT status FROM news_source_checks WHERE source_id = ? AND timing = 'observed' AND checked_at >= ? AND checked_at <= ?",
            (source_id, since, utc_text(cutoff)),
        ).fetchall()
        if not rows:
            return None
        return sum(row["status"] == "ok" for row in rows) / len(rows)

    def observed_timing_metrics(self, cutoff: datetime) -> dict:
        """Aggregate only rows whose receipt/process/send timestamps were observed."""
        cutoff_text = utc_text(cutoff)
        news = self._db.execute(
            """SELECT published_at, received_at, processed_at FROM news_items
               WHERE timing = 'observed' AND received_at <= ?""", (cutoff_text,),
        ).fetchall()
        delivered = self._db.execute(
            """SELECT created_at, sent_at FROM outbox WHERE status = 'sent'
               AND created_at IS NOT NULL AND sent_at IS NOT NULL AND sent_at <= ?""",
            (cutoff_text,),
        ).fetchall()
        pub_receive = [(as_utc(row["received_at"]) - as_utc(row["published_at"])).total_seconds()
                       for row in news]
        receive_process = [(as_utc(row["processed_at"]) - as_utc(row["received_at"])).total_seconds()
                           for row in news if row["processed_at"]]
        queue_send = [(as_utc(row["sent_at"]) - as_utc(row["created_at"])).total_seconds()
                      for row in delivered]
        average = lambda values: sum(values) / len(values) if values else None
        return {
            "basis": "observed_only",
            "news_rows": len(news), "classified_rows": len(receive_process),
            "sent_rows": len(delivered),
            "publish_to_receive_seconds_avg": average(pub_receive),
            "receive_to_process_seconds_avg": average(receive_process),
            "queued_to_confirmed_send_seconds_avg": average(queue_send),
        }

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
                self._enqueue("digest", key, delivery, created_at=cutoff_at)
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
                self._enqueue("review", day, delivery, created_at=cutoff_at)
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
        created_at: datetime | None = None,
    ) -> None:
        self._db.execute(
            """INSERT INTO outbox (kind, content_id, destination, payload, expires_at, created_at)
               VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (kind, content_id, destination) DO NOTHING""",
            (kind, content_id, delivery.destination, delivery.payload, expires_at,
             utc_text(created_at) if created_at else None),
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
        sent_at: datetime | None = None,
    ) -> bool:
        if status not in {"sent", "uncertain", "failed", "pending", "expired"}:
            raise ValueError("invalid delivery completion status")
        if status == "pending" and retry_at is None:
            raise ValueError("pending deliveries need a retry time")
        if status == "sent" and not message_id:
            raise ValueError("sent deliveries need a confirmed message ID")
        return bool(self._db.execute(
            """UPDATE outbox SET status = ?, message_id = ?, next_attempt_at = ?, sent_at = ?
               WHERE id = ? AND status = 'sending'""",
            (status, message_id, utc_text(retry_at) if retry_at else None,
             utc_text(sent_at) if sent_at else None, delivery_id),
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

