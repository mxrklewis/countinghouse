"""
Kaplan-Meier survival (numpy only). answers: "given a customer has been around for t days, how
likely is it to be gone within h more days?" from how long past customers lasted.

used as a benchmark model + a tenure prior. lifelines can replace/extend it behind the same
ChurnEstimator interface (e.g. a CoxPHFitter with covariates) without touching anything else.
"""

import numpy as np
import pandas as pd


def kaplan_meier(durations: np.ndarray, events: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """returns (event_times, survival_probability_after_each_time)."""
    durations = np.asarray(durations, dtype=float)
    events = np.asarray(events, dtype=int)
    if len(durations) == 0:
        return np.array([]), np.array([])

    times = np.unique(durations[events == 1])
    surv, s = [], 1.0
    for t in times:
        at_risk = (durations >= t).sum()
        died = ((durations == t) & (events == 1)).sum()
        s *= 1.0 - died / at_risk
        surv.append(s)
    return times, np.array(surv)


def survival_at(times: np.ndarray, surv: np.ndarray, t: np.ndarray) -> np.ndarray:
    """step function lookup S(t); S = 1 before the first event."""
    t = np.asarray(t, dtype=float)
    if len(times) == 0:
        return np.ones_like(t)
    idx = np.searchsorted(times, t, side="right") - 1
    out = np.where(idx >= 0, surv[np.clip(idx, 0, len(surv) - 1)], 1.0)
    return out


def churn_probability(times, surv, tenure_days, horizon_days: int) -> np.ndarray:
    s_now = survival_at(times, surv, tenure_days)
    s_later = survival_at(times, surv, np.asarray(tenure_days) + horizon_days)
    with np.errstate(divide="ignore", invalid="ignore"):
        p = 1.0 - np.where(s_now > 0, s_later / s_now, 0.0)
    return np.clip(np.nan_to_num(p, nan=1.0), 0.0, 1.0)
