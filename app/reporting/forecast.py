"""
MRR forecast: damped additive trend (Holt), numpy only, with a widening prediction interval.
deliberately simple + honest: it refuses to forecast from too little history.
"""

import itertools
from datetime import timedelta

import numpy as np
import pandas as pd

MIN_WEEKS = 8


def _holt(y: np.ndarray, alpha: float, beta: float, phi: float):
    level, trend = y[0], (y[1] - y[0]) if len(y) > 1 else 0.0
    sse, resid = 0.0, []
    for t in range(1, len(y)):
        pred = level + phi * trend
        err = y[t] - pred
        resid.append(err)
        sse += err * err
        new_level = pred + alpha * err
        trend = phi * trend + alpha * beta * err
        level = new_level
    return level, trend, sse, np.array(resid)


def forecast_mrr(series: pd.Series, horizon_days: int = 90) -> dict:
    """series: index = dates, values = mrr. returns weekly points with 95% interval."""
    s = series.dropna()
    if s.empty:
        return {"status": "insufficient_history", "weeks_of_history": 0, "points": []}

    s.index = pd.to_datetime(s.index)
    weekly = s.resample("7D").last().dropna()
    if len(weekly) < MIN_WEEKS:
        return {"status": "insufficient_history", "weeks_of_history": len(weekly), "min_weeks": MIN_WEEKS, "points": []}

    y = weekly.to_numpy(dtype=float)
    best = min(
        ((a, b, p) for a, b, p in itertools.product([0.2, 0.4, 0.6, 0.8], [0.05, 0.15, 0.3], [0.9, 0.95, 0.98])),
        key=lambda prm: _holt(y, *prm)[2],
    )
    level, trend, _, resid = _holt(y, *best)
    sigma = float(resid.std(ddof=1)) if len(resid) > 2 else 0.0
    alpha, beta, phi = best

    points = []
    last = weekly.index[-1].date()
    for h in range(1, int(np.ceil(horizon_days / 7)) + 1):
        damp = sum(phi ** i for i in range(1, h + 1))
        value = level + damp * trend
        width = 1.96 * sigma * np.sqrt(h)
        points.append({
            "date": (last + timedelta(days=7 * h)).isoformat(), "mrr_usd": round(float(value), 2),
            "lower_usd": round(float(max(0.0, value - width)), 2), "upper_usd": round(float(value + width), 2),
        })

    return {"status": "ok", "method": "holt_damped", "weeks_of_history": len(weekly),
            "params": {"alpha": alpha, "beta": beta, "phi": phi}, "last_observed_usd": round(float(y[-1]), 2),
            "points": points}
