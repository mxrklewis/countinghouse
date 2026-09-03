"""
MRR forecast: damped additive trend (Holt), numpy only, with a widening prediction interval.
deliberately simple + honest: it refuses to forecast from too little history.
"""

import math
from datetime import timedelta
from itertools import product
from typing import NamedTuple

import numpy as np
import pandas as pd

MIN_WEEKS = 8
Z_95 = 1.96                       # multiplier for a 95% interval

# Smoothing settings to try. The best combination is picked automatically.
ALPHAS = [0.2, 0.4, 0.6, 0.8]     # how fast the level reacts to new data
BETAS = [0.05, 0.15, 0.3]         # how fast the trend reacts to new data
PHIS = [0.9, 0.95, 0.98]          # how quickly the trend fades out (lower = faster)


class Fit(NamedTuple):
    """The result of running the model over the history with one set of settings."""
    level: float                  # where the series is "now"
    trend: float                  # how much it is currently moving per week
    sse: float                    # total squared error of the one-step-ahead guesses
    errors: np.ndarray            # each one-step-ahead error (actual - guess)


def _fit(
    y: np.ndarray, 
    alpha: float, 
    beta: float, 
    phi: float

) -> Fit:
    
    """
    Run the model over the weekly history with one set of settings.

    Walks through the history one week at a time, guessing each week from the
    previous ones, and learning from how wrong each guess was. A small total
    error (`sse`) means these settings describe the past well.
    """
    level = y[0]
    trend = y[1] - y[0] if len(y) > 1 else 0.0
    sse, errors = 0.0, []
    
    for actual in y[1:]:
        guess = level + phi * trend
        error = actual - guess
        errors.append(error)
        sse += error * error
        
        level = guess + alpha * error
        trend = phi * trend + alpha * beta * error
    
    return Fit(level, trend, sse, np.array(errors))


def _fit_best(y: np.ndarray) -> tuple[Fit, tuple[float, float, float]]:
    """
    Try every (alpha, beta, phi) combination and keep the one with the smallest error.

    Returns the winning fit and its settings. On a tie, the first combination
    tried wins.
    """
    best_fit, best_params = None, None
    for params in product(ALPHAS, BETAS, PHIS):
        fit = _fit(y, *params)
        if best_fit is None or fit.sse < best_fit.sse:
            best_fit, best_params = fit, params
    return best_fit, best_params


def _to_weekly(history: pd.Series) -> pd.Series:
    """Collapse a dated series to one value per 7-day bucket (the last reading in each bucket)."""
    dated = history.set_axis(pd.to_datetime(history.index))
    return dated.resample('7D').last().dropna()


def _forecast_points(
    fit: Fit, 
    phi: float, 
    last_date, 
    weeks_ahead: int

) -> list[dict]:
    
    """
    Project forward week by week, with a 95% range that widens the further out we look.

    The range is based on how wrong the model's past guesses were (`typical_error`),
    scaled by the square root of the number of weeks ahead. The lower bound never
    goes below zero.
    """
    typical_error = float(fit.errors.std(ddof=1)) if len(fit.errors) > 2 else 0.0
    
    points = []
    for week in range(1, weeks_ahead + 1):
        # the trend fades by a factor of phi each week, so the total push is a sum of shrinking steps
        trend_push = sum(phi ** i for i in range(1, week + 1))
        value = fit.level + trend_push * fit.trend
        margin = Z_95 * typical_error * np.sqrt(week)
        
        points.append({
            'date': (last_date + timedelta(days=7 * week)).isoformat(),
            'mrr_usd': round(float(value), 2),
            'lower_usd': round(float(max(0.0, value - margin)), 2),
            'upper_usd': round(float(value + margin), 2),
        })
    return points


def forecast_mrr(
    series: pd.Series, 
    horizon_days: int = 90

) -> dict:
    
    """
    Forecast MRR weekly, with a 95% interval.

    Args:
        series: index = dates, values = MRR in USD. Missing values are ignored.
        horizon_days: how far ahead to forecast. Rounded up to whole weeks.

    Returns a dict with a `status`:
        'insufficient_history': fewer than MIN_WEEKS of weekly data, `points` is empty.
        'ok': also includes `method`, `weeks_of_history`, `params` (the chosen
              alpha/beta/phi), `last_observed_usd`, and `points`, a list of
              {date, mrr_usd, lower_usd, upper_usd}, one per week.
    """
    history = series.dropna()
    if history.empty:
        return {'status': 'insufficient_history', 'weeks_of_history': 0, 'points': []}
    
    weekly = _to_weekly(history)
    if len(weekly) < MIN_WEEKS:
        return {'status': 'insufficient_history', 'weeks_of_history': len(weekly),
                'min_weeks': MIN_WEEKS, 'points': []}
    
    y = weekly.to_numpy(dtype=float)
    fit, (alpha, beta, phi) = _fit_best(y)
    points = _forecast_points(fit, phi, weekly.index[-1].date(), math.ceil(horizon_days / 7))
    
    return {
        'status': 'ok',
        'method': 'holt_damped',
        'weeks_of_history': len(weekly),
        'params': {'alpha': alpha, 'beta': beta, 'phi': phi},
        'last_observed_usd': round(float(y[-1]), 2),
        'points': points,
    }
