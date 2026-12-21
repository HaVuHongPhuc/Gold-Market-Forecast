"""dashboard_data đọc payload thật của API qua httpx.get giả lập."""
import json
from datetime import timedelta
from decimal import Decimal

import httpx
import pandas as pd
import pytest

import dashboard_data as data
from gold_forecast.api.app import create_app
from gold_forecast.data.candles import INTERVAL, Candle
from gold_forecast.storage import Forecast, NewsItem, Storage
from gold_forecast.time_utils import as_utc, now_utc

TABLES = {"/api/forecasts/history": data.forecast_history, "/api/news": data.news,
          "/api/sources/health": data.sources_health, "/api/market/checks": data.market_checks}


def serve(monkeypatch, reply):
    """reply(path, query) returns an httpx.Response or raises."""
    def fake_get(url, params=None, **_):
        target = httpx.URL(url, params=params) if params else httpx.URL(url)
        response = reply(target.path, target.query.decode())
        response.request = httpx.Request("GET", url)
        return response
    monkeypatch.setattr(httpx, "get", fake_get)


def serve_storage(monkeypatch, storage):
    app = create_app(storage)

    def reply(path, query):
        sent = []
        body = b"".join(app({"REQUEST_METHOD": "GET", "PATH_INFO": path, "QUERY_STRING": query},
                            lambda *args: sent.extend(args)))
        return httpx.Response(int(sent[0][:3]), headers=sent[1], content=body)
    serve(monkeypatch, reply)


def local(stamp):
    return pd.Timestamp(stamp).tz_convert("Asia/Ho_Chi_Minh").tz_localize(None)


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
    assert latest["base_at"] == local(base)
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
    for read in (data.health, data.latest_forecast, data.status, data.candles, data.forecasts_csv,
                 lambda: data.forecast_news("F1"), *TABLES.values()):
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


def store_forecast_with_news(db, base, forecast_id):
    published = base - timedelta(minutes=2)
    db.record_news_poll("fed", "economy", published, [
        NewsItem("fed", "n1", "v1", "economy", "https://example.invalid/n1", "Lãi suất", "", published, published)])
    db.classify_news("fed", "n1", "v1", category="economy", event_type="rates", relevant=True, summary="s",
                     processed_at=published, classifier_version="test")
    db.save_forecast(Forecast(forecast_id, "PAXGUSDT", base, base + timedelta(minutes=15), base,
                              Decimal("3616.82"), 0.4913, "model-v1", "features-v1"),
                     news_cutoff_at=base, news_event_ids=[["fed", "n1", "v1"], ["fed", "gone", "v1"]])


def test_status_reports_each_stage(monkeypatch):
    now = now_utc()
    with Storage(":memory:") as db:
        db.record_market_check("PAXGUSDT", now, now, status="ok")
        serve_storage(monkeypatch, db)
        result = data.status()
    assert result["price"] == {"status": "ok", "updated_at": local(now)}
    assert result["forecast"] == {"status": "no_data", "updated_at": None}
    assert result["news"]["status"] == "no_data"
    assert result["news"]["groups"] == {"economy": "unavailable", "politics": "unavailable"}


def test_status_with_missing_parts_is_blank(monkeypatch):
    serve(monkeypatch, lambda *_: httpx.Response(200, json={"price": None}))
    blank = {"status": None, "updated_at": None}
    assert data.status() == {"price": blank, "news": blank | {"groups": {}}, "forecast": blank}


def test_candles_return_bars_with_forecasts_and_news(monkeypatch):
    base = as_utc("2026-12-01T00:00:00Z")
    prices = [("10", "12", "9", "11"), ("11", "15", "10", "14"), ("14", "14", "8", "9")]
    with Storage(":memory:") as db:
        db.save_candles(Candle("PAXGUSDT", base + INTERVAL * i, base + INTERVAL * (i + 1), base + INTERVAL * (i + 1),
                               *map(Decimal, row), Decimal(1), "test") for i, row in enumerate(prices))
        store_forecast_with_news(db, base + INTERVAL, "F1")
        serve_storage(monkeypatch, db)
        result = data.candles("15m")
    [bar] = result["bars"].to_dict("records")
    assert bar == {"time": pd.Timestamp("2026-12-01 07:00"), "open": 10, "high": 15, "low": 8, "close": 9,
                   "volume": 3, "complete": True}
    assert result["forecasts"]["base_close"].tolist() == [3616.82]
    assert result["news"]["title"].tolist() == ["Lãi suất"]


def test_candles_of_empty_database_are_empty_tables(monkeypatch):
    with Storage(":memory:") as db:
        serve_storage(monkeypatch, db)
        result = data.candles()
    assert all(table.empty for table in result.values()) and "close" in result["bars"]


def test_forecast_news_returns_recorded_articles_for_an_id_with_special_characters(monkeypatch):
    base = as_utc("2026-12-01T00:00:00Z")
    with Storage(":memory:") as db:
        store_forecast_with_news(db, base, "PAXGUSDT/2026&x=1#+")
        serve_storage(monkeypatch, db)
        result = data.forecast_news("PAXGUSDT/2026&x=1#+")
        with pytest.raises(data.ApiError, match="404"):
            data.forecast_news("khong-co")
    assert result["items"]["title"].tolist() == ["Lãi suất"]
    assert (result["missing"], result["news_cutoff_at"]) == (1, pd.Timestamp("2026-12-01 07:00"))


def test_forecasts_csv_filters_by_hours_and_rejects_other_content(monkeypatch):
    now = now_utc()
    with Storage(":memory:") as db:
        store_forecast_with_news(db, now - timedelta(hours=3), "F1")
        serve_storage(monkeypatch, db)
        day, hour = data.forecasts_csv(24), data.forecasts_csv(1)
        with pytest.raises(data.ApiError, match="400"):
            data.forecasts_csv(2)
    assert day.decode("utf-8-sig").splitlines()[1].startswith("F1,PAXGUSDT")
    assert len(hour.decode("utf-8-sig").splitlines()) == 1
    serve(monkeypatch, lambda *_: httpx.Response(200, html="<html>"))
    with pytest.raises(data.ApiError, match="định dạng"):
        data.forecasts_csv()


def test_unsafe_url_is_removed_from_every_news_table(monkeypatch):
    rows = [{"url": "javascript:alert(1)"}]
    serve(monkeypatch, lambda *_: httpx.Response(200, json={"items": rows, "news": rows, "bars": [], "forecasts": []}))
    assert data.forecast_news("F1")["items"]["url"].isna().all()
    assert data.candles()["news"]["url"].isna().all()
