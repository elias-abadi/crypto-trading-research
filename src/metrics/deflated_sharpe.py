"""Deflated Sharpe Ratio (Bailey & López de Prado 2014).

Corrects the Sharpe for the number of strategies tested: the more trials
in total (across ALL runs, failed ones too), the higher the bar.
Returns a probability (PSR against the expected max Sharpe under the
null hypothesis), e.g. >= 0.90 as the pass criterion.
"""
import numpy as np
import pandas as pd
from scipy.stats import kurtosis, norm, skew

EULER = 0.5772156649015329


def expected_max_sharpe(n_trials: int, var_trial_sharpes: float) -> float:
    """Expected maximum (per-bar) Sharpe of n_trials random strategies."""
    if n_trials < 2 or var_trial_sharpes <= 0:
        return 0.0
    return float(np.sqrt(var_trial_sharpes) * (
        (1 - EULER) * norm.ppf(1 - 1 / n_trials)
        + EULER * norm.ppf(1 - 1 / (n_trials * np.e))
    ))


def deflated_sharpe(returns: pd.Series, n_trials: int,
                    trial_sharpes_per_bar: list[float]) -> float:
    """DSR probability for the return series of the candidate strategy.

    returns: per-bar returns (e.g. the walk-forward OOS curve)
    n_trials: total number of all combinations tested so far (from the DB)
    trial_sharpes_per_bar: per-bar Sharpes of the trials (for the variance)
    """
    r = returns.dropna()
    if len(r) < 10 or r.std() == 0:
        return 0.0
    sr = float(r.mean() / r.std())  # per-Bar-Sharpe
    var_trials = float(np.var(trial_sharpes_per_bar)) if len(trial_sharpes_per_bar) > 1 else 0.0
    sr0 = expected_max_sharpe(n_trials, var_trials)

    g3 = float(skew(r))
    g4 = float(kurtosis(r, fisher=False))
    denom = 1 - g3 * sr + (g4 - 1) / 4 * sr**2
    if denom <= 0:
        return 0.0
    return float(norm.cdf((sr - sr0) * np.sqrt(len(r) - 1) / np.sqrt(denom)))
