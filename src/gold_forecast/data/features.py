"""Point-in-time trading and news features shared by replay, live, and training."""
from dataclasses import dataclass
from datetime import datetime, timedelta

import pandas as pd

from gold_forecast.data.candles import Candle
from gold_forecast.storage import Storage
from gold_forecast.time_utils import as_utc

FEATURE_VERSION = "market-news-v1"
GROUPS = ("economy", "politics")
WINDOWS = (60, 1440)
MARKET_COLUMNS = ("return", "range", "volatility", "volume")
PRICE_5M = tuple(f"{name}_5m" for name in MARKET_COLUMNS)
PRICE_ALL = tuple(f"{name}_{frame}" for frame in ("5m", "15m", "1h") for name in MARKET_COLUMNS)
NEWS_COLUMNS = tuple(f"{group}_{name}" for group in GROUPS
                     for name in ("count_60m", "count_1440m", "age_minutes"))


def market_frame(candles: list[Candle] | tuple[Candle, ...]) -> pd.DataFrame:
    index = pd.DatetimeIndex([row.closed_at for row in candles], tz="UTC", name="base_at")
    prices = pd.DataFrame(
        [(float(c.close), float(c.high), float(c.low), float(c.volume)) for c in candles],
        columns=("close", "high", "low", "volume"), index=index,
    ).sort_index()
    if prices.empty:
        return pd.DataFrame(columns=("close", *PRICE_ALL), index=index)
    grid = prices.asfreq("5min")

    def indicators(bars, suffix, window):
        change = bars["close"].pct_change(fill_method=None)
        return pd.DataFrame({
            f"return_{suffix}": change,
            f"range_{suffix}": (bars["high"] - bars["low"]) / bars["close"],
            f"volatility_{suffix}": change.rolling(window).std(ddof=0),
            f"volume_{suffix}": bars["volume"],
        })

    result = prices[["close"]].join(indicators(grid, "5m", 12))
    for interval, suffix, slots in (("15min", "15m", 3), ("1h", "1h", 12)):
        blocks = grid.resample(interval, closed="right", label="right")
        aggregated = blocks.agg({"close": "last", "high": "max", "low": "min", "volume": "sum"})
        aggregated = aggregated.where(blocks["close"].count() == slots, axis=0)
        higher = indicators(aggregated, suffix, 6)
        # Match the latest scheduled boundary, preserving missing/incomplete blocks.
        result = result.join(higher.reindex(result.index, method="ffill"))
    return result


def price_at(candles, base: datetime, cutoff: datetime) -> dict[str, float] | None:
    recent = [c for c in candles if base - timedelta(hours=8) <= c.closed_at <= base
              and (c.observed_at or c.closed_at) <= cutoff]
    frame = market_frame(recent)
    if base not in frame.index:
        return None
    row = frame.loc[base, list(PRICE_ALL)]
    if pd.isna(row["volatility_5m"]):
        return None
    return row.to_dict()


@dataclass(frozen=True)
class NewsContext:
    values: dict[str, float]
    statuses: dict[str, str]
    events: tuple
    latest_saved_events: tuple = ()

    @property
    def ready(self) -> bool:
        return all(status != "unavailable" for status in self.statuses.values())


def live_news(storage: Storage, cutoff: datetime, freshness: timedelta,
              elapsed: timedelta = timedelta(minutes=60)) -> NewsContext:
    latest = storage.latest_news_checks(cutoff)
    available = {r["source_id"] for r in latest
                 if r["status"] == "ok" and cutoff - as_utc(r["checked_at"]) <= freshness
                 and not storage.source_classification_pending(r["source_id"], cutoff)}
    recent = tuple(r for r in storage.eligible_news(cutoff, since=cutoff - timedelta(days=1))
                   if as_utc(r["published_at"]) >= cutoff - timedelta(days=1))
    statuses = {}
    values = {}
    for group in GROUPS:
        ages = [(cutoff - as_utc(r["published_at"])).total_seconds() / 60
                for r in recent if r["category"] == group]
        healthy = any(r["source_group"] == group and r["source_id"] in available for r in latest)
        statuses[group] = ("unavailable" if not healthy else
                           "recent_events" if any(age <= elapsed.total_seconds() / 60 for age in ages)
                           else "no_new_events")
        for window in WINDOWS:
            values[f"{group}_count_{window}m"] = sum(age <= window for age in ages)
        values[f"{group}_age_minutes"] = min(ages, default=float("nan"))
    # Older saved stories are display-only fallback. Keep them separate from `recent`,
    # which alone is used to construct forecast features.
    latest_saved = storage.latest_saved_articles(cutoff)
    return NewsContext(values, statuses, recent, latest_saved)
