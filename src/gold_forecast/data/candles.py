import csv
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

import httpx

from gold_forecast.time_utils import as_utc, now_utc, utc_text

INTERVAL = timedelta(minutes=5)
_PRICE_FIELDS = ("open", "high", "low", "close", "volume")
_REQUIRED_FIELDS = {"opened_at", "closed_at", *_PRICE_FIELDS}


@dataclass(frozen=True)
class Candle:
    symbol: str
    opened_at: datetime
    closed_at: datetime
    observed_at: datetime | None
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
    source: str


@dataclass(frozen=True)
class CandleGap:
    first_missing_at: datetime
    last_missing_at: datetime
    count: int


@dataclass(frozen=True)
class CandleBatch:
    candles: tuple[Candle, ...]
    gaps: tuple[CandleGap, ...]
    duplicates: int


def read_candles(path: Path | str, symbol: str = "PAXGUSDT") -> CandleBatch:
    """Read a normalized OHLCV CSV and report gaps between known candles."""
    symbol = symbol.strip().upper()
    unique: dict[datetime, Candle] = {}
    duplicates = 0
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        missing = _REQUIRED_FIELDS - set(reader.fieldnames or ())
        if missing:
            raise ValueError(f"{path}: missing columns: {', '.join(sorted(missing))}")
        for row in reader:
            try:
                candle = _parse_candle(row, symbol)
                previous = unique.get(candle.closed_at)
                if previous is None:
                    unique[candle.closed_at] = candle
                else:
                    if any(getattr(previous, name) != getattr(candle, name) for name in _PRICE_FIELDS):
                        raise ValueError("duplicate timestamp has conflicting OHLCV")
                    observed = [v for v in (previous.observed_at, candle.observed_at) if v]
                    unique[candle.closed_at] = replace(
                        previous, observed_at=min(observed, default=None)
                    )
                    duplicates += 1
            except (TypeError, ValueError, InvalidOperation) as exc:
                raise ValueError(f"{path}:{reader.line_num}: {exc}") from exc

    candles = tuple(sorted(unique.values(), key=lambda candle: candle.closed_at))
    gaps = tuple(
        CandleGap(
            first_missing_at=before.closed_at + INTERVAL,
            last_missing_at=after.closed_at - INTERVAL,
            count=(after.closed_at - before.closed_at) // INTERVAL - 1,
        )
        for before, after in zip(candles, candles[1:])
        if after.closed_at - before.closed_at > INTERVAL
    )
    return CandleBatch(candles=candles, gaps=gaps, duplicates=duplicates)


def _parse_candle(row: dict, symbol: str) -> Candle:
    if "symbol" in row and (row["symbol"] or "").strip().upper() != symbol:
        raise ValueError(f"expected symbol {symbol}")
    opened = as_utc(row["opened_at"] or "")
    closed = as_utc(row["closed_at"] or "")
    if closed - opened != INTERVAL or opened.minute % 5 or opened.second or opened.microsecond:
        raise ValueError("candle must start on a UTC five-minute boundary and last five minutes")
    observed_text = (row.get("observed_at") or "").strip()
    observed = as_utc(observed_text) if observed_text else None
    if observed is not None and observed < closed:
        raise ValueError("observed_at precedes the close")

    prices = {key: Decimal(row[key] or "") for key in _PRICE_FIELDS}
    if not all(value.is_finite() for value in prices.values()):
        raise ValueError("OHLCV must contain finite numbers")
    low, high, opn, close, volume = (prices[key] for key in ("low", "high", "open", "close", "volume"))
    if not (0 < low <= min(opn, close) <= max(opn, close) <= high and volume >= 0):
        raise ValueError("inconsistent OHLC bounds or negative volume")
    return Candle(symbol, opened, closed, observed, opn, high, low, close, volume,
                  (row.get("source") or "csv").strip())


def binance_candle(row, symbol: str, unit: str, *, source: str, observed_at=None) -> Candle:
    tick = timedelta(microseconds=1 if unit == "us" else 1000)
    epoch = datetime(1970, 1, 1, tzinfo=UTC)
    opened = epoch + int(row[0]) * tick
    closed = epoch + (int(row[6]) + 1) * tick
    values = dict(zip(_PRICE_FIELDS, map(str, row[1:6]), strict=True))
    return _parse_candle(
        dict(values, opened_at=utc_text(opened), closed_at=utc_text(closed), source=source,
             observed_at=utc_text(observed_at) if observed_at else ""), symbol,
    )


def fetch_closed_spot(client: httpx.Client, symbol: str = "PAXGUSDT", *, clock=now_utc
                      ) -> tuple[tuple[Candle, ...], float]:
    started = as_utc(clock())
    response = client.get("https://data-api.binance.vision/api/v3/klines",
                          params={"symbol": symbol, "interval": "5m", "limit": 400})
    response.raise_for_status()
    received = as_utc(clock())
    rows = response.json()
    if not isinstance(rows, list) or any(not isinstance(r, list) or len(r) < 7 for r in rows):
        raise ValueError("invalid Binance kline response")
    boundary = int(started.timestamp() * 1000)
    candles = tuple(binance_candle(row, symbol, "ms", source="binance_spot_rest",
                                  observed_at=received)
                    for row in rows if int(row[6]) < boundary)
    return candles, (received - started).total_seconds()

