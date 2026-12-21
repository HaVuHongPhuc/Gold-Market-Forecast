"""Train chronological baselines and compare them on identical evaluation rows."""
import json
import pickle
from collections import defaultdict
from datetime import timedelta
from hashlib import sha256
from pathlib import Path

import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score, brier_score_loss
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from gold_forecast.data.candles import read_candles
from gold_forecast.data.features import (FEATURE_VERSION, GROUPS, NEWS_COLUMNS, PRICE_5M,
                                        PRICE_ALL, WINDOWS, market_frame, price_at)
from gold_forecast.data.news_history import read_events
from gold_forecast.forecasting.predict import Model
from gold_forecast.storage import HORIZON
from gold_forecast.time_utils import as_utc, utc_text


def _news_features(index, cutoffs, events):
    values = {name: np.zeros(len(index), dtype=int) for name in NEWS_COLUMNS if "_count_" in name}
    ages = {group: np.full(len(index), np.inf) for group in GROUPS}
    versions = defaultdict(list)
    for event in events:
        versions[(event.item.source_id, event.item.item_id)].append(event)
    for revisions in versions.values():
        # Within each interval, choose by receipt time just as SQLite does.
        selected = None
        active = []
        for event in sorted(revisions, key=lambda r: (r.processed_at, r.item.received_at)):
            if selected is None or event.item.received_at >= selected.item.received_at:
                active.append(event)
                selected = event
        for offset, event in enumerate(active):
            if not event.relevant:
                continue
            item = event.item
            start_at = max(item.published_at, event.processed_at)
            start = cutoffs.searchsorted(start_at, side="right")
            stop = (cutoffs.searchsorted(active[offset + 1].processed_at, side="right")
                    if offset + 1 < len(active) else len(cutoffs))
            age = (cutoffs[start:stop] - item.published_at).total_seconds().to_numpy() / 60
            for window in WINDOWS:
                values[f"{item.source_group}_count_{window}m"][start:stop] += age <= window
            recent = np.where(age <= max(WINDOWS), age, np.inf)
            area = ages[item.source_group][start:stop]
            np.minimum(area, recent, out=area)
    for group, area in ages.items():
        values[f"{group}_age_minutes"] = np.where(np.isfinite(area), area, np.nan)
    return pd.DataFrame(values, index=index)


def dataset(candles_path: Path, news_path: Path | None, coverage_path: Path | None,
            *, price_delay_seconds: int = 60,
            news_timing: str = "all") -> pd.DataFrame:
    if news_timing not in {"all", "observed", "simulated"}:
        raise ValueError("news_timing must be all, observed, or simulated")
    if news_path is None and news_timing != "all":
        raise ValueError("news_timing filters require a news events file")
    if not 0 < price_delay_seconds < HORIZON.total_seconds():
        raise ValueError("price delay must fit the forecast horizon")
    candles = read_candles(candles_path).candles
    frame = market_frame(candles)
    delay = timedelta(seconds=price_delay_seconds)
    # Correct rows whose 8-hour lookback contains a candle observed after their cutoff.
    affected = set()
    for candle in candles:
        if candle.observed_at and candle.observed_at > candle.closed_at + delay:
            end = min(candle.closed_at + timedelta(hours=8), candle.observed_at - delay)
            left = frame.index.searchsorted(candle.closed_at)
            right = frame.index.searchsorted(end, side="right")
            affected.update(frame.index[left:right])
    for base in sorted(affected):
        left = frame.index.searchsorted(base - timedelta(hours=8))
        right = frame.index.searchsorted(base, side="right")
        point = price_at(candles[left:right], base, base + delay)
        frame.loc[base, list(PRICE_ALL)] = ([point[name] for name in PRICE_ALL] if point
                                           else [np.nan] * len(PRICE_ALL))
    targets = frame["close"].reindex(frame.index + HORIZON).to_numpy()
    frame["label"] = np.where(np.isnan(targets), np.nan, targets > frame["close"])
    frame["target_at"] = frame.index + HORIZON
    frame = frame.dropna(subset=["label", "volatility_5m"]).copy()
    frame["label"] = frame["label"].astype(int)
    if news_path is not None:
        if coverage_path is None:
            raise ValueError("combined training requires explicit news coverage")
        coverage = json.loads(coverage_path.read_text(encoding="utf-8"))
        if tuple(sorted(coverage["groups"])) != GROUPS:
            raise ValueError("coverage must cover both economic and political event catalogs")
        events = read_events(news_path)
        if any(event.timing == "fixture" for event in events):
            raise ValueError("synthetic replay events cannot be used for historical evaluation")
        if news_timing != "all":
            events = [event for event in events if event.timing == news_timing]
        if news_timing == "observed" and not events:
            raise ValueError("no prospectively observed news exists in this dataset")
        cutoffs = frame.index + delay
        start, end = (as_utc(coverage[name]) for name in ("start", "end_exclusive"))
        if start + timedelta(days=1) >= end:
            raise ValueError("news coverage must allow a complete 24-hour lookback")
        keep = (cutoffs >= start + timedelta(days=1)) & (cutoffs < end)
        frame = frame.loc[keep].join(_news_features(frame.index[keep], cutoffs[keep], events))
    return frame


def _metrics(labels, probabilities):
    n = len(labels)
    return {
        "n": n, "n_up": int(labels.sum()),
        "brier": float(brier_score_loss(labels, probabilities)) if n else None,
        "balanced_accuracy": (float(balanced_accuracy_score(labels, probabilities >= 0.5))
                              if labels.nunique() == 2 else None),
    }


def train_models(candles_path: Path, output_dir: Path, news_path: Path | None = None,
                 coverage_path: Path | None = None, *, price_delay_seconds: int = 60,
                 news_timing: str = "all") -> dict:
    data = dataset(candles_path, news_path, coverage_path, price_delay_seconds=price_delay_seconds,
                   news_timing=news_timing)
    if len(data) < 100:
        raise ValueError("at least 100 valid labeled rows are needed for chronological evaluation")
    combined = news_path is not None
    if combined:
        event_columns = [f"{group}_count_1440m" for group in GROUPS]
        news_scope = json.loads(coverage_path.read_text(encoding="utf-8"))
    else:
        event_columns = []
        news_scope = None
    variants = [
        ("logistic-5m", PRICE_5M, lambda: make_pipeline(
            SimpleImputer(strategy="median"), StandardScaler(), LogisticRegression(max_iter=500)
        )),
        ("lightgbm-5m", PRICE_5M, lambda: _lightgbm()),
        ("lightgbm-price", PRICE_ALL, lambda: _lightgbm()),
    ]
    if combined:
        variants.append(("lightgbm-combined", (*PRICE_ALL, *NEWS_COLUMNS), lambda: _lightgbm()))
    populations = {"all": pd.Series(True, index=data.index)}
    if combined:
        populations.update({group: data[f"{group}_count_1440m"] > 0 for group in GROUPS})
        populations["with_event"] = data[event_columns].gt(0).any(axis=1)
        populations["without_event"] = ~populations["with_event"]

    # Expanding chronological folds, with a purge at each validation boundary.
    boundaries = [len(data) * p // 10 for p in (6, 7, 8, 9)] + [len(data)]
    reports, oof, models = [], defaultdict(list), {}
    for first, end in zip(boundaries, boundaries[1:]):
        validation = data.iloc[first:end]
        train = data.loc[data["target_at"] < validation.index[0]]
        if train["label"].nunique() != 2 or validation["label"].nunique() != 2:
            raise ValueError("chronological training and evaluation both require two labels")
        if combined and any(not train[column].gt(0).any() for column in event_columns):
            raise ValueError("training coverage requires economic and political events")
        base_rate = float(train["label"].mean())
        predictions = {"up-rate": np.full(len(validation), base_rate)}
        for name, columns, build in variants:
            estimator = build().fit(train[list(columns)], train["label"])
            predictions[name] = estimator.predict_proba(validation[list(columns)])[:, 1]
            models[name] = (columns, estimator)
        reports.append({"train_start": utc_text(train.index[0]), "train_end": utc_text(train.index[-1]),
                        "train_target_end": utc_text(train["target_at"].iloc[-1]),
                        "train_n": len(train), "train_up_rate": base_rate,
                        "eval_start": utc_text(validation.index[0]), "eval_end": utc_text(validation.index[-1]),
                        "eval_n": len(validation),
                        "metrics": {name: _metrics(validation["label"], probs)
                                    for name, probs in predictions.items()}})
        for name, probs in predictions.items():
            oof[name].append(pd.Series(probs, index=validation.index))

    metrics = {}
    for name, pieces in oof.items():
        vector = pd.concat(pieces)
        metrics[name] = {}
        for group, mask in populations.items():
            selected = vector.loc[mask.reindex(vector.index)]
            metrics[name][group] = _metrics(data.loc[selected.index, "label"], selected.to_numpy())
    digest = sha256()
    for path in (candles_path, news_path, coverage_path):
        if path:
            digest.update(sha256(path.read_bytes()).digest())
    digest.update(Path(__file__).read_bytes())
    digest.update(str(price_delay_seconds).encode("ascii"))
    digest.update(news_timing.encode("ascii"))
    version = FEATURE_VERSION + "-" + digest.hexdigest()[:12]
    output_dir.mkdir(parents=True, exist_ok=True)
    report = {"version": version, "feature_version": FEATURE_VERSION, "candidate_only": True,
              "price_delay_seconds": price_delay_seconds, "eligible_n": len(data),
              "coverage": news_scope, "news_timing_scope": news_timing,
              "folds": reports, "metrics": metrics, "artifacts": {}}
    for name, (columns, estimator) in models.items():
        model = Model(f"{name}-{version}", columns, estimator)
        artifact = output_dir / f"{model.version}.pkl"
        with artifact.with_suffix(".tmp").open("wb") as file:
            pickle.dump(model, file, protocol=pickle.HIGHEST_PROTOCOL)
        artifact.with_suffix(".tmp").replace(artifact)
        report["artifacts"][name] = artifact.name
    report_path = output_dir / f"{version}.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
                           encoding="utf-8")
    return report


def _lightgbm():
    return LGBMClassifier(n_estimators=120, num_leaves=15, min_child_samples=100,
                          learning_rate=0.05, random_state=17, n_jobs=2, verbosity=-1)
