"""Parameter sensitivity check: a strategy must stay stable under ±10%
parameter variation, otherwise overfitting is suspected.
"""
import numpy as np
import pandas as pd

from src.backtest.engine import run_backtest


def sensitivity_check(df: pd.DataFrame, strategy, params: dict, timeframe: str,
                      fees: float, slippage: float,
                      factor: float = 0.5) -> dict:
    base = run_backtest(df, strategy, params, timeframe, fees, slippage)
    perturbed = []
    for p in strategy.perturb(params):
        r = run_backtest(df, strategy, p, timeframe, fees, slippage)
        perturbed.append({"params": p, "sharpe": r["sharpe"]})

    if not perturbed:
        return {"passed": True, "base_sharpe": base["sharpe"], "perturbed": [],
                "median_perturbed": base["sharpe"]}

    median_pert = float(np.median([x["sharpe"] for x in perturbed]))
    passed = (base["sharpe"] > 0
              and median_pert >= factor * base["sharpe"])
    return {
        "passed": bool(passed),
        "base_sharpe": base["sharpe"],
        "median_perturbed": median_pert,
        "perturbed": perturbed,
    }
