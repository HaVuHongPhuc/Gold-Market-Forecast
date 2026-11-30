from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest

from gold_forecast.data.candles import read_candles
from gold_forecast.forecasting.evaluate import read_forecasts, reconcile_forecasts
from gold_forecast.storage import Storage
from gold_forecast.time_utils import as_utc, utc_text

_SAMPLE = Path(__file__).resolve().parents[1] / "data" / "sample"
_CUTOFF = as_utc("2026-11-28T12:16:00Z")


@pytest.fixture
def example(tmp_path):
    candles = read_candles(_SAMPLE / "candles.csv").candles
    forecasts = read_forecasts(_SAMPLE / "predictions.csv")
    with Storage(tmp_path / "example.sqlite3") as storage:
        storage.save_candles(candles)
        for forecast in forecasts:
            storage.save_forecast(forecast)
        yield storage, candles, forecasts


def test_fixtures_match_all_manual_labels(example):
    storage, _, _ = example
    assert reconcile_forecasts(storage, _CUTOFF) == 12
    results = storage.forecast_results("PAXGUSDT")
    assert [row["label"] for row in results] == [1, 0, 0, 1, 1, 0, 1, 1, 1, 0, 0, 1, None]
    assert [row["target_close"] for row in results] == [
        "2705", "2699", "2701", "2710", "2704", "2697",
        "2712", "2708", "2704", "2706", "2701", "2709", None,
    ]
    assert all(row["scored_at"] == utc_text(_CUTOFF) for row in results[:-1])
    assert results[-1]["scored_at"] is None


def test_pending_does_not_use_a_nearby_close(example):
    storage, candles, forecasts = example
    missing_target = forecasts[-1].target_at
    nearby = replace(
        candles[-1], opened_at=missing_target,
        closed_at=missing_target + timedelta(minutes=5), observed_at=None,
    )
    storage.save_candles([nearby])
    assert reconcile_forecasts(storage, missing_target + timedelta(minutes=10)) == 12
    assert storage.forecast_results("PAXGUSDT")[-1]["label"] is None


def test_known_future_prices_are_not_scored_early(example):
    storage, _, forecasts = example
    target = forecasts[0].target_at
    assert reconcile_forecasts(storage, target) == 0
    assert reconcile_forecasts(storage, target + timedelta(seconds=20)) == 1


def test_reimport_keeps_original_forecast_and_outcome(example):
    storage, candles, forecasts = example
    first = forecasts[0]
    assert reconcile_forecasts(storage, _CUTOFF) == 12
    assert storage.save_candles(candles) == 0
    assert not storage.save_forecast(replace(first, forecast_id="another-id", prob_up=0.12))
    assert reconcile_forecasts(storage, _CUTOFF + timedelta(minutes=5)) == 0
    records = storage.forecast_results("PAXGUSDT")
    assert len(records) == 13
    assert records[0]["forecast_id"] == first.forecast_id
    assert records[0]["prob_up"] == first.prob_up
    assert records[0]["scored_at"] == utc_text(_CUTOFF)

