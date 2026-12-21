"""Small standard-library WSGI API. Bind to localhost unless deployment is reviewed."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from datetime import datetime
from typing import Callable
from urllib.parse import parse_qs

from gold_forecast.storage import Storage
from gold_forecast.data.news_sources import DEFAULT_SOURCES
from gold_forecast.time_utils import now_utc, utc_text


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
                page = Path(__file__).resolve().parents[3] / "web" / "index.html"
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
                body = _forecasts(storage, _limit(query))
            elif path == "/api/news":
                body = _news(storage, _limit(query), clock())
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
    rows = storage._db.execute(
        """SELECT f.forecast_id, f.symbol, f.base_at, f.target_at, f.generated_at,
                  f.base_close, f.prob_up, f.model_version, o.target_close, o.label, o.scored_at
           FROM forecasts f LEFT JOIN outcomes o USING (forecast_id)
           ORDER BY f.base_at DESC LIMIT ?""", (limit,),
    ).fetchall()
    return {"items": [dict(row) for row in rows]}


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
    return {"items": [dict(row) for row in rows]}


def _limit(query: dict) -> int:
    try:
        value = int(query.get("limit", ["20"])[0])
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid limit") from exc
    if not 1 <= value <= 100:
        raise ValueError("limit must be between 1 and 100")
    return value


def _reply(start_response, status: str, payload: dict):
    data = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
    start_response(status, [("Content-Type", "application/json; charset=utf-8"),
                            ("Content-Length", str(len(data))),
                            ("Cache-Control", "no-store"),
                            ("X-Content-Type-Options", "nosniff")])
    return [data]
