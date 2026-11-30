"""Load a locally produced model and extract the probability of class 1."""
import pickle
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import pandas as pd

from gold_forecast.data.features import FEATURE_VERSION


class Predictor(Protocol):
    version: str

    def probability(self, features: dict[str, float]) -> float: ...


@dataclass(frozen=True)
class Model:
    version: str
    columns: tuple[str, ...]
    estimator: object
    feature_version: str = FEATURE_VERSION

    def probability(self, features: dict[str, float]) -> float:
        frame = pd.DataFrame([{name: features[name] for name in self.columns}])
        return float(self.estimator.predict_proba(frame)[0, 1])


def load_model(path: Path) -> Model:
    """Load an artifact generated and controlled by the project team."""
    with path.open("rb") as file:
        model = pickle.load(file)
    if not isinstance(model, Model) or model.feature_version != FEATURE_VERSION:
        raise ValueError("model artifact does not match the current feature schema")
    return model
