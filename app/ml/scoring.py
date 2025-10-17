"""
Applying the current model to a snapshot (inside the daily pipeline).

shadow  -> probability / drivers are stored for monitoring, scores are NOT changed
active  -> blended score = w * ml_risk_score + (1 - w) * rule score
no model -> nothing happens, rules keep working (the pipeline never depends on a model)
"""

from typing import Any, Optional
from uuid import UUID

import numpy as np
import pandas as pd
from sqlalchemy import Connection

from app.core.logging import get_logger
from app.metrics.common import classify
from app.ml.features import featurize, wide_from_snapshots
from app.ml.registry import ModelIntegrityError, load_current

logger = get_logger("ml.scoring")


class Scorer:

    def __init__(self, meta: dict, estimator: Any, cfg: dict):
        self.meta, self.estimator, self.cfg = meta, estimator, cfg
        self.ml = cfg["ml"]

    def describe(self) -> dict:
        return {"version": self.meta["version"], "estimator": self.meta["estimator"], "mode": self.meta["mode"]}

    def _to_risk_score(self, prob: np.ndarray) -> np.ndarray:
        """percentile of the probability inside the training distribution -> comparable 0-100 scale."""
        q = np.asarray(getattr(self.estimator, "reference_quantiles", []), dtype=float)
        if len(q) < 2:
            return np.clip(prob * 100, 0, 100)
        return np.interp(prob, q, np.linspace(0, 100, len(q)))

    def apply(self, snaps) -> None:
        churn = snaps.churn
        eligible = churn["churn_risk_classification"].ne("inactive")
        if self.ml.get("exclude_pending_cancellation", True):
            eligible &= ~churn["has_cancellation_pending"].fillna(False).astype(bool)

        if not eligible.any():
            return

        wide = wide_from_snapshots(snaps.revenue, snaps.payment, churn).loc[eligible]
        X = featurize(wide, list(self.meta["feature_names"]))
        prob = self.estimator.predict_proba(X)
        risk = self._to_risk_score(prob)

        churn.loc[eligible, "ml_churn_probability"] = np.round(prob, 6)
        churn.loc[eligible, "ml_risk_score"] = np.round(risk, 2)
        churn.loc[eligible, "ml_model_version"] = self.meta["version"]
        churn.loc[eligible, "ml_model_mode"] = self.meta["mode"]

        drivers = self.estimator.explain(X, self.ml.get("top_drivers", 3))
        churn["ml_top_drivers"] = churn["ml_top_drivers"].astype(object)
        for cid, d in zip(X.index, drivers):
            churn.at[cid, "ml_top_drivers"] = d or None

        if self.meta["mode"] == "active":
            w = self.ml["blend_weight"]
            blended = w * churn.loc[eligible, "ml_risk_score"] + (1 - w) * churn.loc[eligible, "churn_risk_score"]
            churn.loc[eligible, "blended_churn_score"] = blended.round(2)
            churn["blended_classification"] = classify(churn["blended_churn_score"], self.cfg["risk"]["classes"])
            churn.loc[churn["churn_risk_classification"] == "inactive", "blended_classification"] = "inactive"


def load_scorer(conn: Connection, tenant_id: UUID, cfg: dict) -> Optional[Scorer]:
    try:
        loaded = load_current(conn, tenant_id, cfg["ml"]["model_name"])
    except ModelIntegrityError:
        logger.error("model_signature_invalid")           # never score with a model we cannot trust
        return None
    if not loaded:
        return None
    meta, estimator = loaded
    return Scorer(meta, estimator, cfg)
