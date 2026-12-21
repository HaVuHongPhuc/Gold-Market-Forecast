"""Read-only local API and dashboard smoke contract."""
import json
from datetime import timedelta
from decimal import Decimal

from gold_forecast.api.app import create_app
from gold_forecast.data.candles import INTERVAL, Candle
from gold_forecast.storage import HORIZON, Forecast, NewsItem, Storage
from gold_forecast.time_utils import as_utc, utc_text


def request(app, path="/", method="GET", query=""):
    result = {}
    def start(status, headers):
        result["status"] = status
        result["headers"] = dict(headers)
    body = b"".join(app({"REQUEST_METHOD": method, "PATH_INFO": path,
                         "QUERY_STRING": query}, start))
    return result, body


def test_health_api_and_dashboard_are_available_without_exposing_credentials():
    with Storage(":memory:") as storage:
        app = create_app(storage, clock=lambda: as_utc("2026-12-01T00:00:00Z"))
        result, body = request(app, "/api/health")
        assert result["status"] == "200 OK"
        assert json.loads(body) == {"status": "ok", "checked_at": "2026-12-01T00:00:00.000000Z"}
        page, html = request(app, "/")
        assert page["status"] == "200 OK"
        page_text = html.decode("utf-8")
        assert "Tin tức & nguồn" in page_text and "Lịch sử" in page_text
        assert "Cache-Control" in result["headers"]


def test_api_limits_and_read_only_method_are_enforced():
    with Storage(":memory:") as storage:
        app = create_app(storage)
        bad_limit, body = request(app, "/api/forecasts/history", query="limit=1000")
        assert bad_limit["status"] == "400 Bad Request"
        assert json.loads(body)["error"] == "invalid request"
        denied, body = request(app, "/api/forecasts/history", method="POST")
        assert denied["status"] == "405 Method Not Allowed"
        assert json.loads(body)["error"] == "GET only"


def test_freshness_distinguishes_healthy_empty_feed_from_source_error():
    with Storage(":memory:") as storage:
        t0 = as_utc("2026-12-01T00:00:00Z")
        storage.record_news_poll("fed", "economy", t0, [])
        [healthy] = storage.news_freshness(t0 + timedelta(minutes=1))
        storage.record_news_poll("fed", "economy", t0 + timedelta(minutes=2),
                                 error="ReadTimeout")
        [failed] = storage.news_freshness(t0 + timedelta(minutes=3))
    assert healthy["status"] == "active_no_new_items"
    assert healthy["success_rate_24h"] == 1.0
    assert failed["status"] == "error"
    assert failed["last_success_at"] == "2026-12-01T00:00:00.000000Z"


def test_database_failure_returns_generic_service_error():
    storage = Storage(":memory:")
    app = create_app(storage)
    storage.close()
    result, body = request(app, "/api/forecasts/latest")
    assert result["status"] == "503 Service Unavailable"
    assert json.loads(body)["error"] == "ProgrammingError"


def test_news_marks_old_saved_article_as_display_fallback():
    with Storage(":memory:") as storage:
        now = as_utc("2026-12-10T00:00:00Z")
        then = as_utc("2026-12-01T00:05:00Z")
        item = NewsItem("fed", "old-1", "v1", "economy", "https://example.invalid/old",
                        "Old story", "", as_utc("2026-12-01T00:00:00Z"), then)
        storage.record_news_poll("fed", "economy", then, [item])
        app = create_app(storage, clock=lambda: now)
        _, body = request(app, "/api/news")
    [row] = json.loads(body)["fallback"]
    assert row["item_id"] == "old-1" and row["source_group"] == "economy"


NOW = as_utc("2026-12-10T12:00:00Z")


def add_forecast(storage, base, *, events=()):
    record = Forecast(f"PAXGUSDT/{utc_text(base)}", "PAXGUSDT", base, base + HORIZON,
                      base + timedelta(seconds=5), Decimal("2000"), 0.6, "m1", "f1")
    storage.save_forecast(record, news_cutoff_at=base, news_event_ids=events)
    return record


def add_news(storage, published):
    item = NewsItem("fed", "n-1", "v1", "economy", "https://example.invalid/n",
                    "Rate decision", "", published, published)
    storage.record_news_poll("fed", "economy", published, [item])
    storage.classify_news("fed", "n-1", "v1", category="economy", event_type="rates",
                          relevant=True, summary="s", processed_at=published,
                          classifier_version="test")


def get_json(storage, path, query=""):
    result, body = request(create_app(storage, clock=lambda: NOW), path, query=query)
    return result["status"], json.loads(body)


def test_history_time_range_filters_rows_and_returns_news_in_the_period():
    with Storage(":memory:") as storage:
        add_news(storage, NOW - timedelta(minutes=28))
        add_forecast(storage, NOW - timedelta(minutes=30))
        add_forecast(storage, NOW - timedelta(minutes=20))
        add_forecast(storage, NOW - timedelta(hours=3))
        _, hour = get_json(storage, "/api/forecasts/history", "hours=1")
        _, day = get_json(storage, "/api/forecasts/history", "hours=24")
        invalid, _ = get_json(storage, "/api/forecasts/history", "hours=2")
    assert len(hour["items"]) == 2 and len(day["items"]) == 3
    assert [row["title"] for row in hour["news"]] == ["Rate decision"]
    assert invalid == "400 Bad Request"


def test_evidence_returns_the_recorded_news_and_counts_missing_ones():
    with Storage(":memory:") as storage:
        add_news(storage, NOW - timedelta(hours=1))
        record = add_forecast(storage, NOW - timedelta(minutes=30),
                              events=[["fed", "n-1", "v1"], ["fed", "gone", "v1"]])
        status, body = get_json(storage, "/api/forecasts/news",
                                f"forecast_id={record.forecast_id}")
        unknown, _ = get_json(storage, "/api/forecasts/news", "forecast_id=nope")
    assert status == "200 OK"
    assert [row["title"] for row in body["items"]] == ["Rate decision"]
    assert body["missing"] == 1
    assert unknown == "404 Not Found"


def test_status_reports_no_data_then_stale_forecast():
    with Storage(":memory:") as storage:
        _, empty = get_json(storage, "/api/status")
        add_forecast(storage, NOW - timedelta(hours=1))
        _, old = get_json(storage, "/api/status")
    assert {empty[key]["status"] for key in ("price", "news", "forecast")} == {"no_data"}
    assert old["forecast"]["status"] == "stale"


def test_status_distinguishes_ready_news_from_waiting_news():
    with Storage(":memory:") as storage:
        for source, group in (("fed", "economy"), ("eu", "politics")):
            storage.record_news_poll(source, group, NOW - timedelta(minutes=1), [])
        _, ready = get_json(storage, "/api/status")
        storage.record_news_poll("eu", "politics", NOW - timedelta(seconds=10),
                                 error="ReadTimeout")
        _, waiting = get_json(storage, "/api/status")
    assert ready["news"]["status"] == "ok"
    assert waiting["news"]["status"] == "waiting"
    assert waiting["news"]["groups"]["politics"] == "unavailable"


def test_csv_export_has_header_rows_and_download_headers():
    with Storage(":memory:") as storage:
        add_forecast(storage, NOW - timedelta(minutes=30))
        result, body = request(create_app(storage, clock=lambda: NOW),
                               "/api/forecasts/export.csv", query="hours=24")
    lines = body.decode("utf-8-sig").splitlines()
    assert result["headers"]["Content-Disposition"].startswith("attachment")
    assert lines[0].startswith("forecast_id,symbol,base_at") and len(lines) == 2


def add_candle(storage, opened, open_, high, low, close, volume):
    storage.save_candles([Candle(
        "PAXGUSDT", opened, opened + INTERVAL, opened + INTERVAL, Decimal(open_), Decimal(high),
        Decimal(low), Decimal(close), Decimal(volume), "test")])


def test_candles_are_grouped_into_bars_and_flag_incomplete_ones():
    with Storage(":memory:") as storage:
        start = NOW - timedelta(minutes=30)
        for index, values in enumerate([("10", "12", "9", "11", "1.5"),
                                        ("11", "15", "10", "14", "2"),
                                        ("14", "14", "8", "9", "0.5"),
                                        ("9", "10", "9", "10", "1")]):
            add_candle(storage, start + INTERVAL * index, *values)
        _, body = get_json(storage, "/api/market/candles", "interval=15m")
        invalid, _ = get_json(storage, "/api/market/candles", "interval=1s")
    first, second = body["bars"]
    assert (first["open"], first["high"], first["low"], first["close"]) == (10, 15, 8, 9)
    assert first["volume"] == 4.0 and first["complete"] is True
    assert second["complete"] is False
    assert first["time"] == int(start.timestamp())
    assert invalid == "400 Bad Request"


def test_candles_without_saved_prices_return_empty_lists():
    with Storage(":memory:") as storage:
        _, body = get_json(storage, "/api/market/candles")
    assert body == {"interval": "5m", "bars": [], "forecasts": [], "news": []}
