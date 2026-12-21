import argparse
import getpass
import json
import os
import subprocess
import sqlite3
from datetime import date
from pathlib import Path

import httpx

from gold_forecast.agents.llm_client import create_llm
from gold_forecast.agents.news_agent import NewsAgent
from gold_forecast.config import LLM_PROVIDERS, Settings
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
    train.add_argument("--news-timing", choices=("all", "simulated", "observed"), default="all",
                       help="separate prospective observed news from simulated archives")
    train.add_argument("--output", type=Path, default=_MODELS)
    runner = commands.add_parser("live", help="start scheduled forecasting")
    runner.add_argument("--channel", choices=("local", "test", "common", "customer"), default="local")
    runner.add_argument("--model", type=Path)
    runner.add_argument("--db", type=Path)
    runner.add_argument("--once", action="store_true")
    customer = commands.add_parser(
        "customer", help="configure a customer-owned Discord webhook and run forecasts"
    )
    customer.add_argument("--model", type=Path,
                          help="combined model artifact (uses project default if omitted)")
    customer.add_argument("--db", type=Path,
                          help="SQLite path (uses customer-local default if omitted)")
    customer.add_argument("--once", action="store_true", help="send one forecast cycle, then exit")
    approval = commands.add_parser("approve-model", help="activate a reviewed combined model")
    approval.add_argument("--report", type=Path, required=True)
    approval.add_argument("--db", type=Path)
    api = commands.add_parser("serve-api", help="serve the read-only local demo API")
    api.add_argument("--host", default="127.0.0.1")
    api.add_argument("--port", type=int, default=8765)
    api.add_argument("--db", type=Path)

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
                                  price_delay_seconds=Settings.from_env().price_poll_delay_seconds,
                                  news_timing=args.news_timing)
            print(json.dumps(report["metrics"], indent=2))
            return 0
        if args.command == "live":
            settings = Settings.from_env("live", delivery_channel=args.channel)
            db_path = args.db or _channel_db(settings, args.channel)
            live(settings, db_path, args.channel, args.model, once=args.once)
            return 0
        if args.command == "customer":
            return _customer_setup(args)
        if args.command == "approve-model":
            settings = Settings.from_env()
            print(approve_model(args.report, args.db or _channel_db(settings, "common")))
            return 0
        if args.command == "serve-api":
            from wsgiref.simple_server import make_server
            from gold_forecast.api.app import create_app

            if not 1 <= args.port <= 65535:
                raise ValueError("port must be between 1 and 65535")
            if args.host not in {"127.0.0.1", "localhost", "::1"}:
                raise ValueError("demo API binds to localhost; review deployment before exposure")
            settings = Settings.from_env()
            with Storage(args.db or settings.db_path) as storage:
                with make_server(args.host, args.port,
                                 create_app(storage, freshness_seconds=settings.news_freshness_seconds)) as server:
                    print(f"Read-only API listening at http://{args.host}:{args.port}")
                    server.serve_forever()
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


def _customer_setup(args: argparse.Namespace) -> int:
    """Prompt for provider credentials without writing secrets to disk or shell history."""
    providers = ("groq", "gemini", "openai")
    print("AI provider được tích hợp sẵn:")
    for index, provider in enumerate(providers, 1):
        print(f"  {index}. {provider}")
    while True:
        choice = input("Chọn provider [1-3]: ").strip()
        if choice in {str(index) for index in range(1, len(providers) + 1)}:
            provider = providers[int(choice) - 1]
            break
        print("Hãy nhập 1, 2 hoặc 3.")

    api_key = _read_secret(f"Dán API key {provider} (nội dung được che) ").strip()
    webhook = _read_secret("Dán Discord webhook của kênh bạn sở hữu (nội dung được che) ").strip()
    if not api_key or not webhook:
        raise ValueError("API key và Discord webhook không được để trống")
    default_llm_model = LLM_PROVIDERS[provider][1]
    llm_model = input(f"Tên model LLM [{default_llm_model}]: ").strip() or default_llm_model

    default_model = _MODELS / "lightgbm-combined-market-news-v1-bf07d2b844f5.pkl"
    artifact = args.model or default_model
    if not artifact.is_file():
        entered = input(f"Đường dẫn model kết hợp [{artifact}]: ").strip()
        if entered:
            artifact = Path(entered).expanduser()
    if not artifact.is_file():
        raise ValueError(f"không tìm thấy model kết hợp: {artifact}")

    once = args.once or input("Chạy liên tục đến khi muốn dừng? [Y/n]: ").strip().lower() in {"n", "no"}
    env = dict(os.environ)
    env.update({
        "LLM_PROVIDER": provider,
        "LLM_MODEL": llm_model,
        "GOLD_ENABLE_RSS": "1",
        "GOLD_ENABLE_LLM": "1",
        "GOLD_ENABLE_DISCORD": "1",
        "GOLD_DISCORD_CUSTOMER_WEBHOOK_URL": webhook,
    })
    env[LLM_PROVIDERS[provider][0]] = api_key
    env.setdefault("GOLD_HTTP_TIMEOUT_SECONDS", "60")
    settings = Settings.from_env("live", env, delivery_channel="customer")
    db_path = args.db or _channel_db(settings, "customer")
    print("Bắt đầu nhận giá/tin thật và gửi dự báo tới webhook đã nhập.")
    live(settings, db_path, "customer", artifact, once=once)
    return 0


def _read_secret(prompt: str) -> str:
    """Read a pasted secret without echoing it; use native secure Windows input."""
    if os.name != "nt":
        return getpass.getpass(prompt)
    escaped_prompt = prompt.replace("'", "''")
    script = (
        f"$secret = Read-Host -Prompt '{escaped_prompt}' -AsSecureString; "
        "$ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secret); "
        "try { [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) } "
        "finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }"
    )
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoLogo", "-NoProfile", "-Command", script],
            check=True, capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ValueError("secure secret input failed; run this command in Windows PowerShell") from exc
    return result.stdout.rstrip("\r\n")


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
        result = NewsAgent(storage, llm, freshness_seconds=settings.news_freshness_seconds).build_digest(
            hour, settings.timezone, destination,
        )
        publish_ready(storage, sender, destination)
    for message in sender.messages:
        print(message, end="\n\n")
    print(f"digest={result.status} articles={result.articles} agent={result.agent_used}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

