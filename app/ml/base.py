"""
The only contract a churn model has to satisfy. add a new model = one class + one registry entry.

    class MyEstimator:
        name = "my_model"
        def fit(self, data: TrainingData) -> "MyEstimator": ...
        def predict_proba(self, X: pd.DataFrame) -> np.ndarray: ...     # P(churn within horizon)
        def explain(self, X, k) -> list[list[dict]]: ...                # optional, [] is fine
"""

from dataclasses import dataclass, field
from typing import Optional, Protocol

import numpy as np
import pandas as pd


@dataclass
class TrainingData:
    X: pd.DataFrame                                  # feature frame (config ml.features)
    y: pd.Series                                     # 1 = lost all mrr within horizon
    dates: pd.Series                                 # snapshot date of each row
    horizon_days: int
    lifetimes: Optional[pd.DataFrame] = None         # customer lifetimes: duration_days, event (for survival models)
    meta: dict = field(default_factory=dict)


class ChurnEstimator(Protocol):
    name: str

    def fit(self, data: TrainingData) -> "ChurnEstimator": ...

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray: ...

    def explain(self, X: pd.DataFrame, k: int) -> list[list[dict]]: ...
