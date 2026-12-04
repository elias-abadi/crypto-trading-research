"""Walk-forward instead of a one-off backtest.

Procedure (v1, documented simplification):
- ONE backtest per parameter combination over the whole segment (indicators
  are causal, no look-ahead). The bar returns are then evaluated
  per window.
- Per fold: the best combination by Sharpe in the fold's train window; its returns
  in the fold's test window are stitched into the OOS curve.
- Positions can run across window boundaries: an accepted approximation,
  identical for all combinations.
"""
from collections import Counter
from dataclasses import dataclass

import numpy as np
import pandas as pd

from src.backtest.engine import PERIODS_PER_YEAR, run_backtest
from src.metrics.core import max_drawdown, sharpe


@dataclass
class WFOResult:
    oos_returns: pd.Series          # zusammengesetzte Out-of-Sample-Returns
    selected_params: dict           # combination chosen most often per fold
    fold_choices: list              # (fold_start, params) per fold
    trials: list                    # all tested combinations + segment metrics
    oos_sharpe: float
    oos_max_drawdown: float
    oos_total_return: float
    n_folds: int


def walk_forward(df: pd.DataFrame, strategy, timeframe: str,
                 train_days: int = 120, test_days: int = 30,
                 fees: float = 0.001, slippage: float = 0.0005) -> WFOResult:
    ppy = PERIODS_PER_YEAR[timeframe]
    grid = strategy.grid()

    # 1) one backtest per combination over the whole segment
    results = []
    for params in grid:
        r = run_backtest(df, strategy, params, timeframe, fees, slippage)
        results.append((params, r))

    trials = [{
        "parameter_set": params,
        "sharpe": r["sharpe"],
        "n_trades": r["n_trades"],
        "total_return": r["total_return"],
        "max_drawdown": r["max_drawdown"],
    } for params, r in results]

    # 2) rolling folds over the segment
    start, end = df.index[0], df.index[-1]
    folds = []
    cursor = start
    while True:
        train_end = cursor + pd.Timedelta(days=train_days)
        test_end = train_end + pd.Timedelta(days=test_days)
        if test_end > end:
            break
        folds.append((cursor, train_end, test_end))
        cursor = cursor + pd.Timedelta(days=test_days)

    if not folds:
        raise ValueError(
            f"Segment too short for walk-forward ({train_days}+{test_days} days needed, "
            f"segment has {(end - start).days} days)."
        )

    # 3) per fold: select on the train window, evaluate on the test window
    oos_parts = []
    fold_choices = []
    for f_start, f_train_end, f_test_end in folds:
        best_params, best_sharpe = None, -np.inf
        for params, r in results:
            window = r["returns"].loc[f_start:f_train_end]
            s = sharpe(window, ppy)
            if s > best_sharpe:
                best_sharpe, best_params = s, params
        winner = next(r for p, r in results if p == best_params)
        oos_parts.append(winner["returns"].loc[f_train_end:f_test_end])
        fold_choices.append((str(f_train_end.date()), best_params))

    oos = pd.concat(oos_parts)
    oos = oos[~oos.index.duplicated(keep="first")]

    # 4) most stable combination = chosen most often
    counts = Counter(tuple(sorted(p.items())) for _, p in fold_choices)
    selected = dict(counts.most_common(1)[0][0])

    return WFOResult(
        oos_returns=oos,
        selected_params=selected,
        fold_choices=fold_choices,
        trials=trials,
        oos_sharpe=sharpe(oos, ppy),
        oos_max_drawdown=max_drawdown(oos),
        oos_total_return=float((1 + oos).prod() - 1),
        n_folds=len(folds),
    )
