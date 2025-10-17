"""Concrete estimators + the registry that maps config names to classes."""

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from app.ml.base import TrainingData
from app.ml.survival import churn_probability, kaplan_meier


class LogisticEstimator:
    """transparent baseline: standardized features -> logistic regression. explains itself."""

    name = "logistic"

    def __init__(self, C: float = 1.0, max_iter: int = 1000, random_state: int = 42):
        self.pipe = Pipeline([
            ("impute", SimpleImputer(strategy="median", keep_empty_features=True)),
            ("scale", StandardScaler()),
            ("clf", LogisticRegression(C=C, max_iter=max_iter, random_state=random_state)),
        ])
        self.feature_names: list[str] = []

    def fit(self, data: TrainingData) -> "LogisticEstimator":
        self.feature_names = list(data.X.columns)
        self.pipe.fit(data.X, data.y)
        return self

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        return self.pipe.predict_proba(X[self.feature_names])[:, 1]

    def explain(self, X: pd.DataFrame, k: int = 3) -> list[list[dict]]:
        """per row: the k features pushing risk UP the most (coefficient x standardized value)."""
        X = X[self.feature_names]
        z = self.pipe.named_steps["scale"].transform(self.pipe.named_steps["impute"].transform(X))
        contrib = z * self.pipe.named_steps["clf"].coef_[0]
        out = []
        for i in range(len(X)):
            order = np.argsort(contrib[i])[::-1][:k]
            out.append([
                {"feature": self.feature_names[j], "impact": round(float(contrib[i, j]), 3),
                 "value": None if pd.isna(X.iloc[i, j]) else round(float(X.iloc[i, j]), 3)}
                for j in order if contrib[i, j] > 0
            ])
        return out


class HGBEstimator:
    """gradient boosted trees (same family as xgboost, no extra dependency; handles NaN natively)."""

    name = "hgb"

    def __init__(self, max_depth: int = 4, learning_rate: float = 0.06, max_iter: int = 200,
                 l2_regularization: float = 1.0, random_state: int = 42):
        self.clf = HistGradientBoostingClassifier(
            max_depth=max_depth, learning_rate=learning_rate, max_iter=max_iter,
            l2_regularization=l2_regularization, random_state=random_state,
        )
        self.feature_names: list[str] = []

    def fit(self, data: TrainingData) -> "HGBEstimator":
        self.feature_names = list(data.X.columns)
        self.clf.fit(data.X, data.y)
        return self

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        return self.clf.predict_proba(X[self.feature_names])[:, 1]

    def explain(self, X: pd.DataFrame, k: int = 3) -> list[list[dict]]:
        return [[] for _ in range(len(X))]


class SurvivalKMEstimator:
    """tenure only benchmark: kaplan-meier on past customer lifetimes. needs data.lifetimes."""

    name = "survival_km"

    def __init__(self, horizon_days: int = 30):
        self.horizon_days = horizon_days
        self.times = np.array([])
        self.surv = np.array([])
        self.feature_names = ["subscription_tenure_days"]

    def fit(self, data: TrainingData) -> "SurvivalKMEstimator":
        if data.lifetimes is None or data.lifetimes.empty:
            raise ValueError("survival_km needs TrainingData.lifetimes")
        self.horizon_days = data.horizon_days
        self.times, self.surv = kaplan_meier(data.lifetimes["duration_days"], data.lifetimes["event"])
        return self

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        return churn_probability(self.times, self.surv, X["subscription_tenure_days"].to_numpy(), self.horizon_days)

    def explain(self, X: pd.DataFrame, k: int = 3) -> list[list[dict]]:
        return [[] for _ in range(len(X))]


def build_estimator(name: str, ml_cfg: dict):
    rs = ml_cfg.get("random_state", 42)
    if name == "logistic":
        return LogisticEstimator(random_state=rs, **ml_cfg.get("logistic", {}))
    if name == "hgb":
        return HGBEstimator(random_state=rs, **ml_cfg.get("hgb", {}))
    if name == "survival_km":
        return SurvivalKMEstimator(ml_cfg.get("horizon_days", 30))
    raise KeyError(f"unknown estimator '{name}' (register it in ml/estimators.py)")
