import sqlite3
from pathlib import Path

import pytest

from gold_forecast.config import Settings
from gold_forecast.data.candles import read_candles
from gold_forecast.forecasting.evaluate import read_forecasts
from gold_forecast.forecasting.train import dataset
from gold_forecast.main import main
from gold_forecast.storage import Delivery, Storage
from gold_forecast.time_utils import as_utc

_SAMPLE = Path(__file__).resolve().parents[1] / "data" / "sample"
_REPLAY_CUTOFF = "2026-11-28T12:16:00Z"
_HEADER = "symbol,opened_at,closed_at,observed_at,open,high,low,close,volume"


def test_replay_uses_local_settings_even_with_live_flags(tmp_path):
    settings = Settings.from_env("replay", {
        "GOLD_DB_PATH": str(tmp_path / "demo.sqlite3"),
        "GOLD_ENABLE_RSS": "1",
        "GOLD_ENABLE_LLM": "1",
        "GOLD_ENABLE_DISCORD": "1",
        "GOLD_SYMBOL": "paxgusdt",
    })
    assert settings.db_path == tmp_path / "demo.sqlite3"
    assert settings.symbol == "PAXGUSDT"
    assert settings.timezone.key == "Asia/Ho_Chi_Minh"
    assert not any((settings.rss_enabled, settings.llm_enabled, settings.discord_enabled))
    assert settings.llm_api_key is None


def test_live_credentials_required_only_for_enabled_integrations():
    assert Settings.from_env("live", {"GOLD_ENABLE_RSS": "1"}).rss_enabled
    with pytest.raises(ValueError, match="GROQ_API_KEY"):
        Settings.from_env("live", {"GOLD_ENABLE_LLM": "1"})
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        Settings.from_env("live", {"GOLD_ENABLE_LLM": "1", "LLM_PROVIDER": "openai"})
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        Settings.from_env("live", {"GOLD_ENABLE_LLM": "1", "LLM_PROVIDER": "gemini"})
    with pytest.raises(ValueError, match="LLM_PROVIDER"):
        Settings.from_env("live", {"LLM_PROVIDER": "unknown"})
    with pytest.raises(ValueError, match="GOLD_DISCORD_WEBHOOK_URL"):
        Settings.from_env("live", {"GOLD_ENABLE_DISCORD": "1"})
    settings = Settings.from_env("live", {
        "GOLD_ENABLE_LLM": "1", "GROQ_API_KEY": "fake-key-for-testing",
    })
    assert settings.llm_provider == "groq" and settings.llm_model == "openai/gpt-oss-20b"
    assert settings.llm_api_key == "fake-key-for-testing"
    assert "fake-key-for-testing" not in repr(settings)
    settings = Settings.from_env("live", {
        "GOLD_ENABLE_LLM": "1", "LLM_PROVIDER": "openai", "OPENAI_API_KEY": "fake-key-for-testing",
        "LLM_MODEL": "test-model",
    })
    assert settings.llm_enabled and settings.llm_model == "test-model"
    settings = Settings.from_env("live", {
        "GOLD_ENABLE_LLM": "1", "LLM_PROVIDER": "gemini", "GEMINI_API_KEY": "fake-key-for-testing",
    })
    assert settings.llm_provider == "gemini"
    assert settings.llm_model == "gemini-helium"
    assert settings.llm_key_name == "GEMINI_API_KEY"


def test_csv_normalizes_offsets_sorts_deduplicates_and_reports_gap(tmp_path):
    sample = tmp_path / "candles.csv"
    sample.write_text("\n".join([
        _HEADER,
        "PAXGUSDT,2026-11-28T10:05:00Z,2026-11-28T10:10:00Z,,4,5,3,4,12",
        "PAXGUSDT,2026-11-28T16:55:00+07:00,2026-11-28T17:00:00+07:00,,4,5,3,4,12",
        "PAXGUSDT,2026-11-28T09:55:00Z,2026-11-28T10:00:00Z,2026-11-28T10:00:01Z,4,5,3,4,12",
    ]), encoding="utf-8")
    batch = read_candles(sample)
    assert batch.duplicates == 1
    assert batch.candles[0].closed_at == as_utc("2026-11-28T10:00:00Z")
    assert batch.candles[0].observed_at == as_utc("2026-11-28T10:00:01Z")
    assert len(batch.gaps) == 1
    assert batch.gaps[0].count == 1
    assert batch.gaps[0].first_missing_at == as_utc("2026-11-28T10:05:00Z")


def test_invalid_ohlcv_reports_row(tmp_path):
    path = tmp_path / "invalid.csv"
    path.write_text(
        _HEADER + "\nPAXGUSDT,2026-11-28T10:00:00Z,2026-11-28T10:05:00Z,,4,3,2,4,12\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match=r"invalid\.csv:2: inconsistent OHLC"):
        read_candles(path)


def test_forecast_and_outbox_are_atomic_and_retry_does_not_duplicate(tmp_path):
    example = read_forecasts(_SAMPLE / "predictions.csv")[0]
    with Storage(tmp_path / "atomic.sqlite3") as storage:
        with pytest.raises(sqlite3.IntegrityError):
            storage.save_forecast(example, Delivery(" ", "invalid channel"))
        assert storage.forecast_results("PAXGUSDT") == []
        assert storage.save_forecast(example, Delivery("public-test", "forecast"))
        assert not storage.save_forecast(example, Delivery("public-test", "different payload"))
        message = storage.claim_delivery(example.generated_at)
        assert message is not None and message["payload"] == "forecast"
        assert storage.claim_delivery(example.generated_at) is None
        assert storage.finish_delivery(message["id"], "sent", message_id="message-1")
        assert storage.claim_delivery(example.generated_at) is None


def test_replay_cli_prints_synthetic_results_and_is_idempotent(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("GOLD_SYMBOL", "PAXGUSDT")
    args = ["replay", "--db", str(tmp_path / "demo.sqlite3"), "--as-of", _REPLAY_CUTOFF]
    assert main(args) == 0
    first = capsys.readouterr().out
    assert "scored=12 pending=1 newly_scored=12" in first
    assert "DEMO-013  2711 -> -  label=pending" in first
    assert "missing=9 " in first
    assert main(args) == 0
    assert "scored=12 pending=1 newly_scored=0" in capsys.readouterr().out


def test_news_timing_scope_requires_news_data_and_rejects_unknown_scope():
    with pytest.raises(ValueError, match="news_timing filters require"):
        dataset(Path("missing-candles.csv"), None, None, news_timing="observed")
    with pytest.raises(ValueError, match="news_timing must be"):
        dataset(Path("missing-candles.csv"), None, None, news_timing="fictional")

