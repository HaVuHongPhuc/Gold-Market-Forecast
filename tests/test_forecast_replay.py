import csv
import json
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import httpx
import pandas as pd

from gold_forecast.config import Settings
from gold_forecast.data.candles import fetch_closed_spot, read_candles
from gold_forecast.data.features import price_at
from gold_forecast.main import main
from gold_forecast.replay import run_replay
from gold_forecast.storage import Storage
from gold_forecast.time_utils import as_utc, utc_text

DATA = Path(__file__).resolve().parents[1] / "data" / "sample"
START = as_utc("2026-11-28T10:00:00Z")
END = START + timedelta(hours=1)


def run(storage, prices=DATA / "candles.csv", *, end=END, events=DATA / "news_events.csv", **kwargs):
    return run_replay(storage, Settings.from_env(environ={}), prices, events, START, end, **kwargs)


def price_fixture(tmp_path, transform):
    with (DATA / "candles.csv").open(encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file)
        rows = list(reader)
        fields = reader.fieldnames
    path = tmp_path / "candles.csv"
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(transform(rows))
    return path


def test_one_hour_delivers_and_scores_once():
    with Storage(":memory:") as storage:
        result = run(storage)
        repeated = run(storage)
    assert len(result.new_messages) == len(result.deliveries) == len(result.forecasts) == 12
    with (DATA / "predictions.csv").open(encoding="utf-8", newline="") as file:
        expected = {as_utc(row["base_at"]): row["forecast_id"] for row in csv.DictReader(file)}
    prices = {c.closed_at: c.close for c in read_candles(DATA / "candles.csv").candles}
    for forecast, sent in zip(result.forecasts, result.deliveries, strict=True):
        base = as_utc(forecast["base_at"])
        target = base + timedelta(minutes=15)
        assert base in expected
        assert forecast["label"] == int(prices[target] > prices[base])
        assert as_utc(sent["last_attempt_at"]) < target
        assert sent["status"] == "sent" and sent["message_id"]
    assert repeated.attempts == {"duplicate": 12}
    assert repeated.new_messages == ()
    assert len(repeated.forecasts) == len(repeated.deliveries) == 12


def test_cli_simulates_12_messages(capsys):
    assert main(["replay", "--simulate", "--db", ":memory:"]) == 0
    assert "new_messages=12 scored=12 pending=0" in capsys.readouterr().out


def test_missing_and_expired_prices(tmp_path):
    delayed = START + timedelta(minutes=5)
    missing = START + timedelta(minutes=10)

    def rows_with_problems(rows):
        result = []
        for row in rows:
            closed = as_utc(row["closed_at"])
            if closed == missing:
                continue
            if closed == delayed:
                row["observed_at"] = utc_text(delayed + timedelta(minutes=15, seconds=1))
            result.append(row)
            if closed == START:
                result.append(row.copy())
        return result

    with Storage(":memory:") as storage:
        result = run(storage, price_fixture(tmp_path, rows_with_problems))
    assert result.duplicate_prices == 1
    assert result.missing_intervals >= 1
    assert result.attempts["waiting_price"] >= 2
    assert result.attempts["expired"] >= 2
    bases = {as_utc(row["base_at"]) for row in result.forecasts}
    assert START in bases and delayed not in bases and missing not in bases


def test_larger_bars_respect_boundaries_and_observed_time():
    candles = read_candles(DATA / "candles.csv").candles
    base = START + timedelta(minutes=10)
    point = price_at(candles, base, base + timedelta(minutes=1))
    assert point["volume_15m"] == price_at(candles, START, base)["volume_15m"]
    assert point["volume_1h"] == price_at(candles, START, base)["volume_1h"]
    last_large = START - timedelta(minutes=55)
    late = tuple(replace(c, observed_at=base + timedelta(minutes=2))
                 if c.closed_at == last_large else c for c in candles)
    assert pd.isna(price_at(late, base, base + timedelta(minutes=1))["volume_1h"])
    assert not pd.isna(price_at(late, base, base + timedelta(minutes=3))["volume_1h"])
    next_base = START + timedelta(minutes=15)
    unobserved = tuple(replace(c, observed_at=next_base + timedelta(minutes=2))
                       if c.closed_at == next_base else c for c in candles)
    assert price_at(unobserved, next_base, next_base + timedelta(minutes=1)) is None


def test_economic_political_and_late_events():
    with Storage(":memory:") as storage:
        result = run(storage)
    first, second = result.forecasts[:2]
    ids = lambda row: {ref[1] for ref in json.loads(row["news_event_ids"])}
    assert ids(first) == {"ECO-001", "POL-001"}
    assert ids(second) == {"ECO-001", "POL-001", "POL-002"}
    assert json.loads(first["news_source_status"]) == {
        "economy": "recent_events", "politics": "recent_events"
    }
    message = result.new_messages[0]
    assert "PAXG/USDT" in message and "Asia/Ho_Chi_Minh" in message
    assert "17:15" in message and "%" in message
    assert "<https://example.invalid/economy/eco-001>" in message
    assert "<https://example.invalid/politics/pol-001>" in message


def test_no_events_with_healthy_sources_and_outage_never_sends_late(tmp_path):
    events = tmp_path / "events.csv"
    events.write_text((DATA / "news_events.csv").read_text(encoding="utf-8").splitlines()[0] + "\n",
                      encoding="utf-8")
    end = START + timedelta(minutes=5)
    with Storage(":memory:") as storage:
        healthy = run(storage, end=end, events=events)
    assert len(healthy.new_messages) == 1
    assert set(json.loads(healthy.forecasts[0]["news_source_status"]).values()) == {"no_new_events"}
    with Storage(":memory:") as storage:
        outage = run(storage, end=end, events=events, source_healthy=lambda group, now:
                     group != "politics" or now >= START + timedelta(minutes=15))
    assert outage.forecasts == outage.deliveries == []
    assert outage.attempts["waiting_news"] > 0
    assert outage.attempts["expired"] == 1
    with Storage(":memory:") as storage:
        recovered = run(storage, end=end, events=events, source_healthy=lambda group, now:
                        group != "politics" or now >= START + timedelta(minutes=3))
    assert recovered.attempts == {"waiting_news": 1, "created": 1}
    assert len(recovered.new_messages) == 1


def test_rest_excludes_kline_that_closes_during_request():
    base_ms = int(START.timestamp() * 1000)

    def row(opened_ms):
        return [opened_ms, "100", "102", "99", "101", "3", opened_ms + 299999]

    def handler(request):
        assert request.url.path == "/api/v3/klines"
        assert request.url.params["interval"] == "5m"
        return httpx.Response(200, json=[row(base_ms - 300000), row(base_ms)])

    ticks = iter((START + timedelta(minutes=4, seconds=59), START + timedelta(minutes=5)))
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        candles, latency = fetch_closed_spot(client, clock=lambda: next(ticks))
    assert [item.closed_at for item in candles] == [START]
    assert candles[0].observed_at == START + timedelta(minutes=5)
    assert latency == 1
