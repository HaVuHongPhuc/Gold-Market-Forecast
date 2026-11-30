import csv
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from gold_forecast.storage import Forecast, Outcome, Storage
from gold_forecast.time_utils import as_utc, now_utc

_FIELDS = {
    "forecast_id", "symbol", "base_at", "target_at", "generated_at",
    "base_close", "prob_up", "model_version", "feature_version",
}


def read_forecasts(path: Path | str, symbol: str = "PAXGUSDT") -> tuple[Forecast, ...]:
    forecasts = []
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        missing = _FIELDS - set(reader.fieldnames or ())
        if missing:
            raise ValueError(f"{path}: missing columns: {', '.join(sorted(missing))}")
        for row in reader:
            try:
                if (row["symbol"] or "").strip().upper() != symbol:
                    raise ValueError(f"expected symbol {symbol}")
                if not all((row[field] or "").strip() for field in _FIELDS):
                    raise ValueError("forecast fields cannot be empty")
                forecasts.append(Forecast(
                    forecast_id=row["forecast_id"].strip(),
                    symbol=symbol,
                    base_at=as_utc(row["base_at"]),
                    target_at=as_utc(row["target_at"]),
                    generated_at=as_utc(row["generated_at"]),
                    base_close=Decimal(row["base_close"]),
                    prob_up=float(row["prob_up"]),
                    model_version=row["model_version"].strip(),
                    feature_version=row["feature_version"].strip(),
                ))
            except (ValueError, InvalidOperation) as exc:
                raise ValueError(f"{path}:{reader.line_num}: {exc}") from exc
    return tuple(forecasts)


def reconcile_forecasts(storage: Storage, as_of: datetime | None = None) -> int:
    """Score any forecast whose exact target price is known at the cutoff."""
    cutoff = as_utc(as_of) if as_of is not None else now_utc()
    outcomes = []
    for match in storage.unscored_matches(cutoff):
        base_close = Decimal(match["base_close"])
        target_close = Decimal(match["target_close"])
        outcomes.append(Outcome(
            forecast_id=match["forecast_id"],
            target_close=target_close,
            label=int(target_close > base_close),
            scored_at=cutoff,
        ))
    return storage.save_outcomes(outcomes) if outcomes else 0

