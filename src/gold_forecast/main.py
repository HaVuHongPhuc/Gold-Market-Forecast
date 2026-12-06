import argparse
import json
import sqlite3
from datetime import date
from pathlib import Path

import httpx

from gold_forecast.agents.llm_client import create_llm
from gold_forecast.agents.news_agent import NewsAgent
from gold_forecast.config import Settings
from gold_forecast.data.binance_archive import download_year
from gold_forecast.data.candles import read_candles
from gold_forecast.data.news_sources import poll_news
from gold_forecast.delivery.publisher import MemorySender, publish_ready
from gold_forecast.forecasting.evaluate import read_forecasts, reconcile_forecasts
from gold_forecast.forecasting.predict import load_model
from gold_forecast.live import approve_model, live
from gold_forecast.replay import run_replay
from gold_forecast.storage import Storage
from gold_forecast.time_utils import as_utc, now_utc

_SAMPLE = Path(__file__).resolve().parents[2] / "data" / "sample"
_PROCESSED = _SAMPLE.parent / "processed"
_MODELS = _SAMPLE.parent.parent / "models"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="gold_forecast")
    commands = parser.add_subparsers(dest="command", required=True)
    replay = commands.add_parser("replay", help="score recorded forecasts or simulate new ones")
    replay.add_argument("--candles", type=Path, default=_SAMPLE / "candles.csv")
    replay.add_argument("--predictions", type=Path, default=_SAMPLE / "predictions.csv")
    replay.add_argument("--as-of", help="UTC cutoff, for example 2026-11-28T12:16:00Z")
    replay.add_argument("--db", help="SQLite path (or :memory:)")
    replay.add_argument("--simulate", action="store_true")
    replay.add_argument("--events", type=Path, default=_SAMPLE / "news_events.csv")
    replay.add_argument("--start", default="2026-11-28T10:00:00Z")
    replay.add_argument("--end", default="2026-11-28T11:00:00Z", help="exclusive UTC base time")
    replay.add_argument("--model", type=Path, help="locally trained artifact for --simulate")
    news = commands.add_parser("collect-news", help="poll configured RSS feeds once")
    news.add_argument("--classify", action="store_true", help="classify pending articles through the LLM")
    news.add_argument("--limit", type=int, default=50, help="maximum articles to classify")
    news.add_argument("--db", help="SQLite path (or :memory:)")
    digest = commands.add_parser("digest", help="build one hourly news digest from stored articles")
    digest.add_argument("--hour", help="UTC hour, for example 2026-11-28T10:00:00Z (default: current hour)")
    digest.add_argument("--summarize", action="store_true", help="write the points through the LLM")
    digest.add_argument("--db", help="SQLite path (or :memory:)")
    archive = commands.add_parser("download-prices", help="download one UTC year of Binance Spot")
    archive.add_argument("--end", type=date.fromisoformat, required=True, help="exclusive UTC date")
    archive.add_argument("--output", type=Path, default=_PROCESSED / "paxgusdt_5m_1y.csv")
    train = commands.add_parser("train", help="train chronological baselines and candidate models")
    train.add_argument("--candles", type=Path, default=_PROCESSED / "paxgusdt_5m_1y.csv")
    train.add_argument("--events", type=Path)
    train.add_argument("--coverage", type=Path)
    train.add_argument("--output", type=Path, default=_MODELS)
    runner = commands.add_parser("live", help="start scheduled forecasting")
    runner.add_argument("--channel", choices=("local", "test", "common"), default="local")
    runner.add_argument("--model", type=Path)
    runner.add_argument("--db", type=Path)
    runner.add_argument("--once", action="store_true")
    approval = commands.add_parser("approve-model", help="activate a reviewed combined model")
    approval.add_argument("--report", type=Path, required=True)
    approval.add_argument("--db", type=Path)

    args = parser.parse_args(argv)
    try:
        if args.command == "replay":
            settings = Settings.from_env("replay")
            if args.simulate:
                return _simulate(args, settings)
            return _replay(args, settings)
        if args.command == "download-prices":
            print(json.dumps(download_year(args.output, args.end), indent=2))
            return 0
        if args.command == "train":
            from gold_forecast.forecasting.train import train_models

            report = train_models(args.candles, args.output, args.events, args.coverage,
                                  price_delay_seconds=Settings.from_env().price_poll_delay_seconds)
            print(json.dumps(report["metrics"], indent=2))
            return 0
        if args.command == "live":
            settings = Settings.from_env("live", delivery_channel=args.channel)
            db_path = args.db or _channel_db(settings, args.channel)
            live(settings, db_path, args.channel, args.model, once=args.once)
            return 0
        if args.command == "approve-model":
            settings = Settings.from_env()
            print(approve_model(args.report, args.db or _channel_db(settings, "common")))
            return 0
        if args.command == "digest":
            return _digest(args, Settings.from_env("live", delivery_channel="local"))
        return _collect_news(args, Settings.from_env("live", delivery_channel="local"))
    except KeyboardInterrupt:
        return 130
    except httpx.HTTPError as exc:
        parser.exit(1, f"HTTP error: {type(exc).__name__}\n")
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.exit(1, f"Error: {exc}\n")


def _channel_db(settings: Settings, channel: str) -> Path:
    if settings.db_path.name in ("live.sqlite3", "replay.sqlite3"):
        return settings.db_path.with_name(f"live-{channel}.sqlite3")
    return settings.db_path


def _simulate(args: argparse.Namespace, settings: Settings) -> int:
    db_path = args.db or settings.db_path.with_name("phase3-replay.sqlite3")
    with Storage(db_path) as storage:
        result = run_replay(
            storage, settings, args.candles, args.events, as_utc(args.start), as_utc(args.end),
            predictor=load_model(args.model) if args.model else None,
            as_of=args.as_of,
        )
    scored = sum(row["label"] is not None for row in result.forecasts)
    for message in result.new_messages:
        print(message, end="\n\n")
    print(f"SQLite: {db_path}")
    print(f"new_messages={len(result.new_messages)} scored={scored} "
          f"pending={len(result.forecasts)-scored} attempts={result.attempts}")
    return 0


def _replay(args: argparse.Namespace, settings: Settings) -> int:
    cutoff = as_utc(args.as_of) if args.as_of else now_utc()
    price_batch = read_candles(args.candles, settings.symbol)
    forecasts = read_forecasts(args.predictions, settings.symbol)
    db_path = args.db or settings.db_path
    with Storage(db_path) as storage:
        storage.save_candles(price_batch.candles)
        for forecast in forecasts:
            if forecast.generated_at <= cutoff:
                storage.save_forecast(forecast)
        new_results = reconcile_forecasts(storage, cutoff)
        results = storage.forecast_results(settings.symbol, as_of=cutoff)

    for row in results:
        label = "pending" if row["label"] is None else str(row["label"])
        target = row["target_close"] or "-"
        print(f"{row['forecast_id']}  {row['base_close']} -> {target}  label={label}")
    scored = sum(row["label"] is not None for row in results)
    print(f"SQLite: {db_path}")
    print(f"scored={scored} pending={len(results) - scored} newly_scored={new_results}")
    for gap in price_batch.gaps:
        print(f"missing={gap.count} from {gap.first_missing_at.isoformat()} "
              f"through {gap.last_missing_at.isoformat()}")
    return 0


def _collect_news(args: argparse.Namespace, settings: Settings) -> int:
    if not settings.rss_enabled:
        raise ValueError("set GOLD_ENABLE_RSS=1 to collect news")
    if args.classify and (not settings.llm_enabled or settings.llm_api_key is None):
        raise ValueError(f"classification requires GOLD_ENABLE_LLM=1 and {settings.llm_key_name}")
    if args.limit <= 0:
        raise ValueError("the classification limit must be positive")
    failures = 0
    with Storage(args.db or settings.db_path) as storage:
        with httpx.Client(timeout=settings.http_timeout_seconds, follow_redirects=True) as client:
            results = poll_news(storage, client)
        for result in results:
            failures += result.status == "error"
            detail = f" error={result.error}" if result.error else ""
            print(f"{result.source_id}: {result.status} inserted={result.inserted} "
                  f"skipped={result.skipped}{detail}")
        if args.classify:
            with httpx.Client(timeout=settings.http_timeout_seconds) as client:
                llm = create_llm(client, settings.llm_provider, settings.llm_api_key,
                                 settings.llm_model)
                outcome = NewsAgent(storage, llm).classify_pending(args.limit)
            failures += len(outcome.failures)
            print(f"classified={outcome.classified} failed={len(outcome.failures)}")
            for failure in outcome.failures:
                print(failure)
    return int(failures > 0)


def _digest(args: argparse.Namespace, settings: Settings) -> int:
    if args.summarize and (not settings.llm_enabled or settings.llm_api_key is None):
        raise ValueError(f"summaries require GOLD_ENABLE_LLM=1 and {settings.llm_key_name}")
    hour = (as_utc(args.hour) if args.hour
            else now_utc().replace(minute=0, second=0, microsecond=0))
    destination = "local-digest"
    sender = MemorySender()
    with (Storage(args.db or settings.db_path) as storage,
          httpx.Client(timeout=settings.http_timeout_seconds) as client):
        llm = (create_llm(client, settings.llm_provider, settings.llm_api_key, settings.llm_model)
               if args.summarize else None)
        result = NewsAgent(storage, llm).build_digest(hour, settings.timezone, destination)
        publish_ready(storage, sender, destination)
    for message in sender.messages:
        print(message, end="\n\n")
    print(f"digest={result.status} articles={result.articles} agent={result.agent_used}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

