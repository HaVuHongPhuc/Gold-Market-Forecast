"""Independent price/delivery and news schedules for an explicit live run."""
import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import timedelta
from pathlib import Path
from threading import Event, Thread

import httpx

from gold_forecast.agents.forecast_agent import ForecastAgent
from gold_forecast.agents.llm_client import create_llm
from gold_forecast.agents.news_agent import DigestResult, NewsAgent
from gold_forecast.data.candles import INTERVAL, fetch_closed_spot
from gold_forecast.data.features import NEWS_COLUMNS
from gold_forecast.data.news_sources import poll_news
from gold_forecast.delivery.discord import DiscordSender
from gold_forecast.delivery.publisher import MemorySender, publish_ready
from gold_forecast.forecasting.evaluate import reconcile_forecasts
from gold_forecast.forecasting.predict import load_model
from gold_forecast.storage import HORIZON, Storage
from gold_forecast.time_utils import as_utc, now_utc

DIGEST_GRACE = timedelta(minutes=15)


def price_cycle(storage, settings, agent, client, bases, *, clock=now_utc):
    prices, latency = fetch_closed_spot(client, settings.symbol, clock=clock)
    storage.save_candles(prices)
    scored = reconcile_forecasts(storage, clock())
    warmup = min(bases) - timedelta(hours=8)
    prices = storage.candles_since(settings.symbol, warmup)
    states = {base: agent.forecast(base, prices) for base in bases}
    return latency, scored, states


@contextmanager
def _single_runner(db_path: Path):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = db_path.with_name(db_path.name + ".runner")
    # An OS-held SQLite lock is released even if the process stops in the webhook call.
    with closing(sqlite3.connect(lock_path, timeout=0, autocommit=True)) as lock:
        try:
            lock.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError as exc:
            raise ValueError("another live runner is using this database") from exc
        yield


def digest_cycle(agent: NewsAgent, timezone, destination, *, clock=now_utc,
                 grace=DIGEST_GRACE, prefix="") -> DigestResult | None:
    """Build the digest of the current hour once, while still close to its cutoff."""
    now = as_utc(clock())
    hour = now.replace(minute=0, second=0, microsecond=0)
    if now - hour > grace:
        return None
    return agent.build_digest(hour, timezone, destination, prefix=prefix)


def _news_loop(db_path, settings, stopping, once, destination, prefix):
    grace = max(DIGEST_GRACE, timedelta(seconds=2 * settings.news_poll_seconds))
    with (Storage(db_path) as storage,
          httpx.Client(timeout=settings.http_timeout_seconds, follow_redirects=True) as feeds,
          httpx.Client(timeout=settings.http_timeout_seconds) as llm):
        model = (create_llm(llm, settings.llm_provider, settings.llm_api_key, settings.llm_model)
                 if settings.llm_enabled else None)
        agent = NewsAgent(storage, model)
        while not stopping.is_set():
            try:
                polls = poll_news(storage, feeds)
                print("news", " ".join(f"{result.source_id}={result.status}" for result in polls))
                if model is not None:
                    count = agent.classify_pending(10)
                    print(f"classified={count.classified} pending_errors={len(count.failures)}")
                digest = digest_cycle(agent, settings.timezone, destination,
                                      grace=grace, prefix=prefix)
                if digest is not None and digest.status != "duplicate":
                    print(f"digest={digest.status} articles={digest.articles} "
                          f"agent={digest.agent_used}")
            except (sqlite3.Error, ValueError) as exc:
                print(f"news cycle failed: {type(exc).__name__}")
            if once or stopping.wait(settings.news_poll_seconds):
                return


def live(settings, db_path: Path, channel: str, artifact: Path | None, *, once=False) -> None:
    webhook = {"local": None, "test": settings.discord_test_webhook_url,
               "common": settings.discord_webhook_url}[channel]
    if channel != "local" and (not settings.discord_enabled or webhook is None):
        raise ValueError("enable Discord and configure the selected channel webhook")
    if channel != "local" and not (settings.rss_enabled and settings.llm_enabled):
        raise ValueError("Discord forecasts require RSS and news classification")
    with (_single_runner(db_path), Storage(db_path) as storage,
          httpx.Client(timeout=settings.http_timeout_seconds) as client):
        if channel == "common":
            active = storage.active_model()
            if active is None or not json.loads(active["metrics"]).get("customer_approved"):
                raise ValueError("the common channel requires a model approved by the team")
            if artifact is not None:
                raise ValueError("the common channel uses its active approved model")
            artifact = Path(active["artifact_path"])
        if artifact is None:
            raise ValueError("select a locally trained combined model with --model")
        model = load_model(artifact)
        if not set(NEWS_COLUMNS).issubset(model.columns):
            raise ValueError("live forecasts require economic and political features")
        destination = f"live-{channel}"
        sender = DiscordSender(client, webhook) if webhook else MemorySender()
        storage.recover_interrupted_deliveries(destination=destination)
        prefix = "Test · " if channel == "test" else ""
        agent = ForecastAgent(storage, model, settings.symbol, settings.timezone, destination,
                              news_freshness=timedelta(seconds=settings.news_freshness_seconds),
                              prefix=prefix)
        stopping = Event()
        worker = None
        if settings.rss_enabled:
            worker = Thread(target=_news_loop,
                            args=(db_path, settings, stopping, once, destination, prefix),
                            daemon=True)
            worker.start()
        try:
            current = now_utc()
            base = current.replace(minute=current.minute // 5 * 5, second=0, microsecond=0)
            delays = tuple(timedelta(seconds=delay) for delay in (
                settings.price_poll_delay_seconds, settings.price_retry_delay_seconds
            ))
            schedule = ((base, current),) if once else _schedule(base, delays)
            pending = set()
            for slot, due in schedule:
                while now_utc() < due:
                    _publish(storage, sender, destination)
                    stopping.wait(min(1, max(0, (due - now_utc()).total_seconds())))
                if due < now_utc() - INTERVAL:
                    continue
                pending.add(slot)
                pending = {base_at for base_at in pending if now_utc() < base_at + HORIZON}
                if not pending:
                    continue
                try:
                    latency, scored, states = price_cycle(storage, settings, agent, client, pending)
                    print(f"binance_latency={latency:.3f}s scored={scored} "
                          f"forecasts={list(states.values())}")
                    pending.difference_update(base_at for base_at, state in states.items()
                                              if state in ("created", "duplicate", "expired"))
                except (httpx.HTTPError, ValueError) as exc:
                    print(f"price cycle failed: {type(exc).__name__}")
                _publish(storage, sender, destination)
                if once and worker:
                    worker.join(timeout=settings.http_timeout_seconds)
                    if worker.is_alive():
                        print("news cycle is still in progress; a later cycle can use its results")
        finally:
            stopping.set()


def _schedule(base, delays):
    while True:
        for delay in delays:
            yield base, base + delay
        base += INTERVAL


def _publish(storage, sender, destination):
    states = publish_ready(storage, sender, destination)
    if states:
        print(f"delivery={states}")
    if isinstance(sender, MemorySender):
        for message in sender.messages:
            print(message)
        sender.messages.clear()


def approve_model(report_path: Path, db_path: Path) -> str:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    coverage = report.get("coverage") or {}
    if (coverage.get("review_status") != "validated-live"
            or not report.get("metrics", {}).get("lightgbm-combined", {}).get("with_event", {}).get("n")):
        raise ValueError("customer approval requires a combined report with reviewed live coverage")
    root = report_path.resolve().parent
    artifact = (root / report["artifacts"]["lightgbm-combined"]).resolve()
    if artifact.parent != root:
        raise ValueError("the model artifact must be beside its training report")
    model = load_model(artifact)
    if not set(NEWS_COLUMNS).issubset(model.columns):
        raise ValueError("the report must identify a combined model")
    fold = report["folds"][-1]
    with _single_runner(db_path), Storage(db_path) as storage:
        storage.register_model(
            model.version, artifact, model.feature_version, as_utc(fold["train_start"]),
            as_utc(fold["train_end"]), {"customer_approved": True, "report": str(report_path.resolve())},
        )
        storage.set_active_model(model.version)
    return model.version
