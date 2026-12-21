"""Read-only local API and dashboard smoke contract."""
import json
from datetime import timedelta

from gold_forecast.api.app import create_app
from gold_forecast.storage import Storage
from gold_forecast.time_utils import as_utc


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
        assert "Bối cảnh & nguồn" in page_text and "Lịch sử" in page_text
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
