"""Run the forecast and delivery path against a simulated clock and CSV files."""
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from gold_forecast.agents.forecast_agent import ForecastAgent
from gold_forecast.config import Settings
from gold_forecast.data.candles import INTERVAL, read_candles
from gold_forecast.data.features import GROUPS
from gold_forecast.data.news_history import import_events, read_events
from gold_forecast.delivery.publisher import MemorySender, publish_ready
from gold_forecast.forecasting.evaluate import reconcile_forecasts
from gold_forecast.forecasting.predict import Predictor
from gold_forecast.storage import HORIZON, Storage
from gold_forecast.time_utils import as_utc

DESTINATION = "replay"


@dataclass
class ReplayClock:
    now: datetime

    def __call__(self) -> datetime:
        return self.now


class DemoPredictor:
    version = "replay-demo-v1"

    def probability(self, features: dict[str, float]) -> float:
        return min(0.95, max(0.05, 0.5 + 20 * features["return_5m"]
                             + 0.01 * (features["economy_count_60m"]
                                       - features["politics_count_60m"])))


@dataclass(frozen=True)
class ReplayResult:
    attempts: dict[str, int]
    new_messages: tuple[str, ...]
    deliveries: list[dict]
    forecasts: list[dict]
    missing_intervals: int
    duplicate_prices: int


def run_replay(storage: Storage, settings: Settings, candles_path: Path, events_path: Path,
               start: datetime, end: datetime, *, predictor: Predictor | None = None,
               source_healthy=None, as_of=None) -> ReplayResult:
    start, end = as_utc(start), as_utc(end)
    if end <= start or any(t.minute % 5 or t.second or t.microsecond for t in (start, end)):
        raise ValueError("replay start and exclusive end must be five-minute UTC boundaries")
    cutoff_end = as_utc(as_of) if as_of is not None else end + HORIZON
    if cutoff_end < end + HORIZON - INTERVAL + timedelta(
        seconds=settings.price_retry_delay_seconds
    ):
        raise ValueError("final scoring cutoff cannot precede the replay clock")
    batch = read_candles(candles_path, settings.symbol)
    prices = tuple(row for row in batch.candles
                   if start - timedelta(hours=8) <= row.closed_at <= cutoff_end)
    events = read_events(events_path)
    storage.save_candles(prices)
    import_events(storage, events)
    storage.recover_interrupted_deliveries(destination=DESTINATION)
    clock = ReplayClock(start)
    sender = MemorySender()
    agent = ForecastAgent(storage, predictor or DemoPredictor(), settings.symbol,
                          settings.timezone, DESTINATION, clock=clock, prefix="Phát lại · ",
                          news_freshness=timedelta(seconds=settings.news_freshness_seconds))
    sources = {group: {r.item.source_id for r in events if r.item.source_group == group}
               or {f"replay-{group}"} for group in GROUPS}
    attempts: Counter = Counter()
    delays = tuple(timedelta(seconds=seconds) for seconds in
                   (settings.price_poll_delay_seconds, settings.price_retry_delay_seconds))
    pending = {}
    start_slot = start
    source_healthy = source_healthy or (lambda group, at: True)

    def advance(cutoff):
        clock.now = cutoff
        for group, source_ids in sources.items():
            healthy = source_healthy(group, cutoff)
            for source_id in source_ids:
                storage.record_news_poll(source_id, group, cutoff,
                                             error=None if healthy else "simulated source outage",
                                             timing="simulated")
        reconcile_forecasts(storage, cutoff)

    while start_slot < end + HORIZON:
        if start_slot < end:
            pending[start_slot] = start_slot + HORIZON
        for delay in delays:
            cutoff = start_slot + delay
            advance(cutoff)
            for base, deadline in list(pending.items()):
                if cutoff >= deadline:
                    attempts["expired"] += 1
                    del pending[base]
                    continue
                status = agent.forecast(base, prices)
                attempts[status] += 1
                if status in ("created", "duplicate", "expired"):
                    del pending[base]
            publish_ready(storage, sender, DESTINATION, clock=clock)
        start_slot += INTERVAL
    reconcile_forecasts(storage, cutoff_end)
    results = [dict(row) for row in storage.forecast_results(settings.symbol, as_of=cutoff_end)
               if start <= as_utc(row["base_at"]) < end]
    ids = {row["forecast_id"] for row in results}
    deliveries = [dict(row) for row in storage.delivery_results(DESTINATION)
                  if row["content_id"] in ids]
    return ReplayResult(dict(attempts), tuple(sender.messages), deliveries, results,
                        sum(gap.count for gap in batch.gaps), batch.duplicates)
