"""Kennzahlen fuer den Fund-Layer.

Duenne Wrapper um src/metrics/core.py, damit der Fund-Layer nicht quer in den
Krypto-Research-Teil greift und beide Seiten unabhaengig aendern koennen.
"""
from __future__ import annotations

import pandas as pd

from src.metrics.core import max_drawdown as _max_drawdown
from src.metrics.core import sharpe as _sharpe


def sharpe(returns: pd.Series, periods_per_year: int = 252) -> float:
    return _sharpe(returns, periods_per_year)


def max_drawdown(returns: pd.Series) -> float:
    return _max_drawdown(returns)


def calmar(returns: pd.Series, periods_per_year: int = 252) -> float:
    dd = abs(_max_drawdown(returns))
    if dd < 1e-9:
        return 0.0
    ann = float((1 + returns.fillna(0)).prod() ** (periods_per_year / len(returns)) - 1)
    return ann / dd
