"""dashboard_data đọc payload thật của API qua httpx.get giả lập."""
import json
from datetime import timedelta
from decimal import Decimal

import httpx
import pandas as pd
import pytest

import dashboard_data as data
from gold_forecast.api.app import create_app
from gold_forecast.storage import Forecast, NewsItem, Storage
from gold_forecast.time_utils import as_utc, now_utc

TABLES = {"/api/forecasts/history": data.forecast_history, "/api/news": data.news,
          "/api/sources/health": data.sources_health, "/api/market/checks": data.market_checks}


def serve(monkeypatch, reply):
    """reply(path, query) returns an httpx.Response or raises."""
    def fake_get(url, **_):
        target = httpx.URL(url)
        response = reply(target.path, target.query.decode())
        response.request = httpx.Request("GET", url)
        return response
    monkeypatch.setattr(httpx, "get", fake_get)


def serve_storage(monkeypatch, storage):
    app = create_app(storage)

    def reply(path, query):
        status = []
        body = b"".join(app({"REQUEST_METHOD": "GET", "PATH_INFO": path, "QUERY_STRING": query},
                            lambda text, _: status.append(int(text[:3]))))
        return httpx.Response(status[0], content=body)
    serve(monkeypatch, reply)


def test_returns_stored_values_with_links_labels_and_binance_status(monkeypatch):
    now = now_utc()
    base = now.replace(minute=now.minute // 5 * 5, second=0, microsecond=0)
    with Storage(":memory:") as db:
        db.save_forecast(Forecast("F1", "PAXGUSDT", base, base + timedelta(minutes=15), now,
                                  Decimal("3616.82"), 0.4913, "model-v1", "features-v1"))
        db.record_news_poll("fed_monetary", "economy", now, [
            NewsItem("fed_monetary", name, "v1", "economy", f"https://example.invalid/{name}", name, "",
                     now - age, now) for name, age in (("moi", timedelta(hours=1)), ("cu", timedelta(hours=25)))])
        db.record_market_check("PAXGUSDT", base, now, status="ok", request_latency_seconds=0.5)
        db.record_market_check("PAXGUSDT", base, now, status="error", error="ReadTimeout")
        serve_storage(monkeypatch, db)
        latest, history, news = data.latest_forecast(), data.forecast_history(), data.news()
        sources, checks = data.sources_health(), data.market_checks()

    assert (latest["prob_up"], latest["base_close"], latest["label"]) == (0.4913, 3616.82, None)
    assert latest["base_at"] == pd.Timestamp(base).tz_convert("Asia/Ho_Chi_Minh").tz_localize(None)
    assert latest["expired"] is False
    assert history["prob_up"].tolist() == [0.4913]
    assert news.set_index("title")["age_label"].to_dict() == {"moi": "Mới", "cu": "Bài cũ"}
    assert news["url"].str.startswith("https://").all()
    assert news[["published_at", "received_at"]].notna().all(axis=None)
    assert {"active_with_items", "not_checked"} == set(sources["status"])
    assert checks["status"].tolist() == ["error", "ok"]


def test_health_reports_status_and_local_check_time(monkeypatch):
    app = create_app(None, clock=lambda: as_utc("2026-12-01T00:00:00Z"))
    body = b"".join(app({"REQUEST_METHOD": "GET", "PATH_INFO": "/api/health"}, lambda *_: None))
    serve(monkeypatch, lambda path, _: httpx.Response(200 if path == "/api/health" else 404, content=body))
    assert data.health() == {"status": "ok", "checked_at": pd.Timestamp("2026-12-01 07:00")}


def test_empty_database_returns_empty_tables_with_columns(monkeypatch):
    with Storage(":memory:") as db:
        serve_storage(monkeypatch, db)
        assert data.latest_forecast() is None
        assert data.forecast_history().empty and "prob_up" in data.forecast_history()
        assert data.news().empty and "age_label" in data.news()
        assert data.market_checks().empty and "status" in data.market_checks()
        assert set(data.sources_health()["status"]) == {"not_checked"}


def test_missing_fields_become_blank(monkeypatch):
    serve(monkeypatch, lambda path, _: httpx.Response(200, json={"items": [{}], "sources": [{}]}))
    assert data.health() == {"status": None, "checked_at": None}
    latest = data.latest_forecast()
    assert latest["prob_up"] is None and latest["target_at"] is None and latest["expired"] is True
    for read in TABLES.values():
        assert len(read()) == 1
    assert data.news()["age_label"].tolist() == ["Không rõ giờ đăng"]


def test_unreachable_api_raises_offline_with_start_command(monkeypatch):
    def reply(*_):
        raise httpx.ConnectError("refused")
    serve(monkeypatch, reply)
    for read in (data.health, data.latest_forecast, *TABLES.values()):
        with pytest.raises(data.ApiOffline, match="serve-api"):
            read()


@pytest.mark.parametrize("response, message", [
    (dict(status_code=503, json={"error": "OperationalError"}), "503"),
    (dict(status_code=200, text="<html>"), "định dạng"),
    (dict(status_code=200, json=[]), "định dạng"),
    (dict(status_code=200, json={"items": ["x"]}), "định dạng"),
])
def test_bad_response_raises_api_error_but_not_offline(monkeypatch, response, message):
    serve(monkeypatch, lambda *_: httpx.Response(**response))
    with pytest.raises(data.ApiError, match=message) as caught:
        data.news()
    assert not isinstance(caught.value, data.ApiOffline)


def test_forecast_past_its_target_is_expired(monkeypatch):
    row = {"prob_up": 0.6, "target_at": "2026-01-01T00:00:00.000000Z", "label": 1}
    serve(monkeypatch, lambda *_: httpx.Response(200, json={"items": [row]}))
    latest = data.latest_forecast()
    assert latest["expired"] is True and latest["label"] == 1


def test_unsafe_article_url_is_removed(monkeypatch):
    rows = [{"url": "javascript:alert(1)"}, {"url": "https://example.invalid/a"}]
    serve(monkeypatch, lambda *_: httpx.Response(200, json={"items": rows}))
    assert data.news()["url"].isna().tolist() == [True, False]


def test_timeout_says_api_is_busy_instead_of_asking_to_start_it(monkeypatch):
    def reply(*_):
        raise httpx.ReadTimeout("busy")
    serve(monkeypatch, reply)
    with pytest.raises(data.ApiOffline, match="đang bận") as caught:
        data.news()
    assert "serve-api" not in str(caught.value)
