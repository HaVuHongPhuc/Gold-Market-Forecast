"""Coordinate one forecast and its outbox record."""
from datetime import datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from gold_forecast.data.features import FEATURE_VERSION, live_news, price_at
from gold_forecast.delivery.publisher import format_forecast
from gold_forecast.forecasting.predict import Predictor
from gold_forecast.storage import HORIZON, Delivery, Forecast, Storage
from gold_forecast.time_utils import as_utc, now_utc, utc_text

ForecastStatus = Literal["created", "duplicate", "waiting_price", "waiting_news", "expired"]


class ForecastAgent:
    def __init__(self, storage: Storage, predictor: Predictor, symbol: str, timezone: ZoneInfo,
                 destination: str, *, clock=now_utc, news_freshness=timedelta(minutes=15),
                 prefix: str = ""):
        self.storage = storage
        self.predictor = predictor
        self.symbol = symbol
        self.timezone = timezone
        self.destination = destination
        self.clock = clock
        self.news_freshness = news_freshness
        self.prefix = prefix

    def forecast(self, base_at: datetime, candles) -> ForecastStatus:
        base_at = as_utc(base_at)
        target = base_at + HORIZON
        cutoff = as_utc(self.clock())
        if cutoff >= target:
            return "expired"
        forecast_id = f"{self.symbol}/{utc_text(base_at)}"
        if self.storage.has_forecast(self.symbol, base_at):
            return "duplicate"
        if cutoff < base_at:
            return "waiting_price"
        prices = price_at(candles, base_at, cutoff)
        if prices is None:
            return "waiting_price"
        news = live_news(self.storage, cutoff, self.news_freshness)
        if not news.ready:
            return "waiting_news"
        base_price = next(c.close for c in candles if c.closed_at == base_at)
        probability = self.predictor.probability({**prices, **news.values})
        generated = as_utc(self.clock())
        if generated >= target:
            return "expired"
        record = Forecast(forecast_id, self.symbol, base_at, target, generated, base_price,
                          probability, self.predictor.version, FEATURE_VERSION)
        message = format_forecast(record, news, self.timezone, prefix=self.prefix)
        written = self.storage.save_forecast(
            record, Delivery(self.destination, message), news_cutoff_at=cutoff,
            news_event_ids=([r["source_id"], r["item_id"], r["version"]] for r in news.events),
            news_source_status=news.statuses,
        )
        return "created" if written else "duplicate"
