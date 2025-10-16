"""
One evaluation function for EVERYTHING that produces a churn score: rules, models, benchmarks.
"does a 'high risk' customer actually churn?" is answered here.
"""

from typing import Optional

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score


def evaluate_scores(y: pd.Series, score: pd.Series, prob: Optional[pd.Series] = None, top_frac: float = 0.1) -> dict:
    y = pd.Series(y).astype(int).reset_index(drop=True)
    score = pd.Series(score).astype(float).reset_index(drop=True)
    n, pos = len(y), int(y.sum())

    out: dict = {"n": n, "positives": pos, "base_rate": round(pos / n, 4) if n else None,
                 "roc_auc": None, "average_precision": None, "brier": None,
                 "top_decile_precision": None, "top_decile_recall": None, "top_decile_lift": None}
    if n == 0 or pos == 0 or pos == n:
        return out

    out["roc_auc"] = round(float(roc_auc_score(y, score)), 4)
    out["average_precision"] = round(float(average_precision_score(y, score)), 4)

    k = max(1, int(np.ceil(top_frac * n)))
    top = y.iloc[np.argsort(-score.to_numpy(), kind="stable")[:k]]
    precision = float(top.mean())
    out["top_decile_precision"] = round(precision, 4)
    out["top_decile_recall"] = round(float(top.sum() / pos), 4)
    out["top_decile_lift"] = round(precision / (pos / n), 3)

    if prob is not None:
        out["brier"] = round(float(brier_score_loss(y, np.clip(pd.Series(prob).astype(float), 0, 1))), 5)
    return out


def calibration_table(y: pd.Series, prob: pd.Series, bins: int = 5) -> list[dict]:
    """predicted vs observed churn rate per probability band (is '20%' really 20%?)."""
    df = pd.DataFrame({"y": pd.Series(y).astype(int).to_numpy(), "p": pd.Series(prob).astype(float).to_numpy()})
    if df.empty:
        return []
    df["band"] = pd.qcut(df["p"].rank(method="first"), q=min(bins, len(df)), labels=False)
    g = df.groupby("band").agg(n=("y", "size"), predicted=("p", "mean"), observed=("y", "mean")).reset_index(drop=True)
    return [{"n": int(r.n), "predicted": round(float(r.predicted), 4), "observed": round(float(r.observed), 4)}
            for r in g.itertuples()]


def by_class_table(y: pd.Series, classes: pd.Series) -> list[dict]:
    df = pd.DataFrame({"y": pd.Series(y).astype(int).to_numpy(), "c": pd.Series(classes).to_numpy()})
    g = df.groupby("c").agg(n=("y", "size"), churned=("y", "sum")).reset_index()
    g["churn_rate"] = (g["churned"] / g["n"]).round(4)
    return g.to_dict("records")
