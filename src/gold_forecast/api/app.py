"""Small standard-library WSGI API. Bind to localhost unless deployment is reviewed."""
from __future__ import annotations

import csv
import io
import json
import sqlite3
from pathlib import Path
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Callable
from urllib.parse import parse_qs

from gold_forecast.storage import Storage
from gold_forecast.data.candles import INTERVAL
from gold_forecast.data.features import live_news
from gold_forecast.data.news_sources import DEFAULT_SOURCES
from gold_forecast.time_utils import as_utc, now_utc, utc_text

# Time filters offered by the dashboard, in hours.
RANGES = (1, 24, 168)
# Seven days of five-minute forecasts.
MAX_RANGE_ROWS = 7 * 24 * 12
# Chart intervals, in minutes, and how many bars one request returns at most.
INTERVALS = {"5m": 5, "15m": 15, "1h": 60, "4h": 240}
MAX_BARS = 500
CSV_COLUMNS = ("forecast_id", "symbol", "base_at", "target_at", "generated_at", "base_close",
               "prob_up", "model_version", "target_close", "label", "scored_at")


def create_app(storage: Storage, *, clock: Callable = now_utc, freshness_seconds: int = 900):
    if freshness_seconds <= 0:
        raise ValueError("freshness_seconds must be positive")
    def app(environ, start_response):
        if environ.get("REQUEST_METHOD") != "GET":
            return _reply(start_response, "405 Method Not Allowed", {"error": "GET only"})
        path = environ.get("PATH_INFO", "/")
        query = parse_qs(environ.get("QUERY_STRING", ""))
        try:
            if path == "/":
                web = Path(__file__).resolve().parents[3] / "web"
                built = web / "dist" / "index.html"  # React build (web/app)
                page = built if built.is_file() else web / "index.html"
                data = page.read_bytes()
                start_response("200 OK", [("Content-Type", "text/html; charset=utf-8"),
                                            ("Content-Length", str(len(data))),
                                            ("Cache-Control", "no-store")])
                return [data]
            elif path == "/api/health":
                body = {"status": "ok", "checked_at": utc_text(clock())}
            elif path == "/api/forecasts/latest":
                body = _forecasts(storage, 1)
            elif path == "/api/forecasts/history":
                body = _history(storage, query, clock())
            elif path == "/api/forecasts/export.csv":
                return _csv_reply(start_response, _range_rows(storage, query, clock()))
            elif path == "/api/forecasts/news":
                body = storage.forecast_evidence(query.get("forecast_id", [""])[0])
                if body is None:
                    return _reply(start_response, "404 Not Found", {"error": "not found"})
            elif path == "/api/status":
                body = _status(storage, clock(), timedelta(seconds=freshness_seconds))
            elif path == "/api/news":
                body = _news(storage, _limit(query), clock())
            elif path == "/api/market/candles":
                body = _candles(storage, query, clock())
            elif path == "/api/market/checks":
                body = {"items": [dict(row) for row in
                                  storage.market_data_checks("PAXGUSDT", _limit(query))]}
            elif path == "/api/sources/health":
                now = clock()
                sources = storage.news_freshness(now, stale_after_seconds=freshness_seconds)
                known = {row["source_id"] for row in sources}
                sources.extend({"source_id": source.source_id, "group": source.group,
                                "status": "not_checked", "last_check_at": None,
                                "last_success_at": None, "last_success_age_seconds": None,
                                "missed_cycles_since_success": None, "success_rate_24h": None,
                                "timing_basis": "no_verified_article_timing"}
                               for source in DEFAULT_SOURCES if source.source_id not in known)
                body = {"sources": sources,
                        "timing": storage.observed_timing_metrics(now)}
            else:
                return _reply(start_response, "404 Not Found", {"error": "not found"})
        except ValueError as exc:
            return _reply(start_response, "400 Bad Request", {"error": "invalid request"})
        except (OSError, RuntimeError, sqlite3.Error) as exc:
            # Database errors are not returned verbatim: they may include local paths.
            return _reply(start_response, "503 Service Unavailable", {"error": type(exc).__name__})
        return _reply(start_response, "200 OK", body)
    return app


def _forecasts(storage: Storage, limit: int) -> dict:
    return {"items": [dict(row) for row in storage.recent_forecasts(limit=limit)]}


def _range_rows(storage: Storage, query: dict, now: datetime) -> list[dict]:
    """Rows for ?hours=1|24|168, or the newest ?limit= rows when no range is given."""
    if "hours" not in query:
        return [dict(row) for row in storage.recent_forecasts(limit=_limit(query))]
    try:
        hours = int(query["hours"][0])
    except ValueError as exc:
        raise ValueError("invalid hours") from exc
    if hours not in RANGES:
        raise ValueError("unsupported time range")
    since = now - timedelta(hours=hours)
    return [dict(row) for row in storage.recent_forecasts(since=since, limit=MAX_RANGE_ROWS)]


def _history(storage: Storage, query: dict, now: datetime) -> dict:
    items = _range_rows(storage, query, now)
    news = []
    if items:
        end = min(now, as_utc(items[0]["base_at"]) + INTERVAL)
        news = [dict(row) for row in storage.news_between(as_utc(items[-1]["base_at"]), end)]
    return {"items": items, "news": news}


def _candles(storage: Storage, query: dict, now: datetime) -> dict:
    """Saved candles grouped into the requested interval, with forecasts and news to mark."""
    name = query.get("interval", ["5m"])[0]
    if name not in INTERVALS:
        raise ValueError("unsupported interval")
    minutes = INTERVALS[name]
    per_bar = minutes // 5
    rows = storage.latest_candles("PAXGUSDT", MAX_BARS * per_bar)
    bars = _group_candles(rows, minutes)[-MAX_BARS:]
    forecasts, news = [], []
    if bars:
        start = datetime.fromtimestamp(bars[0]["time"], timezone.utc)
        forecasts = [dict(row) for row in
                     storage.recent_forecasts(since=start, limit=MAX_RANGE_ROWS)]
        news = [dict(row) for row in storage.news_between(start, now)]
    return {"interval": name, "bars": bars, "forecasts": forecasts, "news": news}


def _group_candles(rows: list, minutes: int) -> list[dict]:
    """Combine five-minute candles into bars aligned to UTC, oldest first.

    ``complete`` is false when some five-minute candles of a bar are not saved.
    """
    seconds = minutes * 60
    groups: dict[int, list] = {}
    for row in rows:
        opened = int(as_utc(row["opened_at"]).timestamp())
        groups.setdefault(opened - opened % seconds, []).append(row)
    return [{
        "time": start,
        "open": float(group[0]["open"]),
        "high": max(float(row["high"]) for row in group),
        "low": min(float(row["low"]) for row in group),
        "close": float(group[-1]["close"]),
        "volume": float(sum(Decimal(row["volume"]) for row in group)),
        "complete": len(group) == minutes // 5,
    } for start, group in groups.items()]


def _status(storage: Storage, now: datetime, freshness: timedelta) -> dict:
    """What the database says about each stage. It cannot tell whether a process is running."""
    # A forecast and a price check are expected every five minutes; allow one missed cycle.
    late = INTERVAL * 2
    checks = storage.market_data_checks("PAXGUSDT", 1)
    price = {"status": "no_data", "at": None}
    if checks:
        status = "ok" if checks[0]["status"] == "ok" else "problem"
        if now - as_utc(checks[0]["checked_at"]) > late:
            status = "stale"
        price = {"status": status, "at": checks[0]["checked_at"]}

    context = live_news(storage, now, freshness)
    polls = storage.latest_news_checks(now)
    news = {"status": "no_data" if not polls else "ok" if context.ready else "waiting",
            "at": max((row["checked_at"] for row in polls), default=None),
            "groups": context.statuses}

    rows = storage.recent_forecasts(limit=1)
    forecast = {"status": "no_data", "at": None}
    if rows:
        age = now - as_utc(rows[0]["base_at"])
        forecast = {"status": "ok" if age <= late else "stale", "at": rows[0]["generated_at"]}
    return {"checked_at": utc_text(now), "price": price, "news": news, "forecast": forecast}


def _news(storage: Storage, limit: int, cutoff: datetime) -> dict:
    rows = storage._db.execute(
        """SELECT source_id, item_id, version, source_group, category, title, excerpt,
                  summary, url, published_at, received_at, processed_at, relevant,
                  review_required, timing
           FROM news_items WHERE received_at <= ?
             AND (processed_at IS NULL OR processed_at <= ?)
           ORDER BY published_at DESC, received_at DESC LIMIT ?""",
        (utc_text(cutoff), utc_text(cutoff), limit),
    ).fetchall()
    return {"items": [dict(row) for row in rows], "fallback": _fallback_news(storage, cutoff)}


def _fallback_news(storage: Storage, cutoff: datetime) -> list[dict]:
    """Old articles shown for a group with no eligible event, same rule as Discord.

    Display only: these rows are never used as forecast features.
    """
    since = cutoff - timedelta(days=1)
    covered = {row["category"] for row in storage.eligible_news(cutoff, since=since)
               if as_utc(row["published_at"]) >= since}
    return [dict(row) for row in storage.latest_saved_articles(cutoff)
            if row["source_group"] not in covered]


def _limit(query: dict) -> int:
    try:
        value = int(query.get("limit", ["20"])[0])
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid limit") from exc
    if not 1 <= value <= 100:
        raise ValueError("limit must be between 1 and 100")
    return value


def _csv_cell(value):
    # Spreadsheet programs run text that starts with these characters as a formula.
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def _csv_reply(start_response, rows: list[dict]):
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(CSV_COLUMNS)
    writer.writerows([_csv_cell(row[column]) for column in CSV_COLUMNS] for row in rows)
    data = buffer.getvalue().encode("utf-8-sig")  # BOM so Excel reads UTF-8
    start_response("200 OK", [("Content-Type", "text/csv; charset=utf-8"),
                              ("Content-Disposition", 'attachment; filename="forecasts.csv"'),
                              ("Content-Length", str(len(data))),
                              ("Cache-Control", "no-store"),
                              ("X-Content-Type-Options", "nosniff")])
    return [data]


def _reply(start_response, status: str, payload: dict):
    data = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
    start_response(status, [("Content-Type", "application/json; charset=utf-8"),
                            ("Content-Length", str(len(data))),
                            ("Cache-Control", "no-store"),
                            ("X-Content-Type-Options", "nosniff")])
    return [data]
