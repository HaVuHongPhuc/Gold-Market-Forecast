"""Download and normalize one UTC year of Binance Vision Spot klines."""
import calendar
import csv
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from io import BytesIO, TextIOWrapper
from pathlib import Path
from zipfile import ZipFile

import httpx

from gold_forecast.data.candles import INTERVAL, binance_candle
from gold_forecast.time_utils import utc_text

ROOT = "https://data.binance.vision/data/spot"
FIELDS = ("symbol", "opened_at", "closed_at", "observed_at", "open", "high", "low",
          "close", "volume", "source")


def download_year(output: Path, end: date, symbol: str = "PAXGUSDT") -> dict:
    if end > datetime.now(UTC).date():
        raise ValueError("the exclusive end must be a completed UTC date boundary")
    start = end - timedelta(days=365)
    first, last = (datetime.combine(day, datetime.min.time(), UTC) for day in (start, end))
    days = [start + timedelta(days=i) for i in range(365)]
    months = sorted({day.replace(day=1) for day in days})
    candles = {}
    counts = dict(monthly=0, daily=0, missing_archives=0, duplicates=0)

    def url(period, stamp):
        return f"{ROOT}/{period}/klines/{symbol}/5m/{symbol}-5m-{stamp}.zip"

    with httpx.Client(timeout=35, follow_redirects=True) as client, ThreadPoolExecutor(6) as pool:
        def get(path):
            response = client.get(path)
            if response.status_code == 404:
                return None
            response.raise_for_status()
            return response.content

        def acquire(month, data):
            if data is not None:
                return (("monthly", data),)
            month_days = calendar.monthrange(month.year, month.month)[1]
            limit = min(month + timedelta(days=month_days), end)
            dates = (max(month, start) + timedelta(days=i)
                     for i in range((limit - max(month, start)).days))
            return (("daily", value) for value in pool.map(
                get, (url("daily", day.isoformat()) for day in dates)
            ))

        urls = (url("monthly", month.strftime("%Y-%m")) for month in months)
        for month, archive in zip(months, pool.map(get, urls), strict=True):
            for period, data in acquire(month, archive):
                if data is None:
                    counts["missing_archives"] += 1
                    continue
                counts[period] += 1
                with ZipFile(BytesIO(data)) as files:
                    entries = files.namelist()
                    if len(entries) != 1 or not entries[0].endswith(".csv"):
                        raise ValueError("unexpected Binance Vision archive members")
                    with files.open(entries[0]) as file:
                        for row in csv.reader(TextIOWrapper(file, encoding="utf-8-sig")):
                            if not row or row[0] == "open_time":
                                continue
                            unit = "us" if int(row[0]) >= 10**15 else "ms"
                            item = binance_candle(row, symbol, unit, source="binance_vision_spot")
                            if first <= item.opened_at < last:
                                previous = candles.setdefault(item.opened_at, item)
                                if previous is not item:
                                    counts["duplicates"] += 1
                                    if previous != item:
                                        raise ValueError(f"conflicting Binance rows at {item.opened_at}")
    if not candles:
        raise ValueError("no price data in the requested archive window")
    missing = [first + INTERVAL * i for i in range(365 * 288)
               if first + INTERVAL * i not in candles]
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(FIELDS)
        for item in sorted(candles.values(), key=lambda candle: candle.opened_at):
            writer.writerow((symbol, utc_text(item.opened_at), utc_text(item.closed_at), "",
                             item.open, item.high, item.low, item.close, item.volume, item.source))
    temporary.replace(output)
    return {"start": start.isoformat(), "end_exclusive": end.isoformat(), "rows": len(candles),
            "missing": len(missing), "first_missing": [utc_text(item) for item in missing[:10]],
            **counts}
