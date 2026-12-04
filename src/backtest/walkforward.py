"""Walk-Forward statt einmaligem Backtest.

Vorgehen (v1, dokumentierte Vereinfachung):
- Pro Parameter-Kombination EIN Backtest über das ganze Segment (Indikatoren
  sind kausal, kein Lookahead). Die Bar-Returns werden dann pro Fenster
  ausgewertet.
- Pro Fold: beste Kombination nach Sharpe im Fold-Train-Fenster, deren Returns
  im Fold-Test-Fenster werden zur OOS-Kurve zusammengesetzt.
- Positionen können über Fenstergrenzen laufen — akzeptierte Näherung, für
  alle Kombinationen identisch.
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
    selected_params: dict           # am häufigsten pro Fold gewählte Kombination
    fold_choices: list              # (fold_start, params) je Fold
    trials: list                    # alle getesteten Kombinationen + Segment-Metriken
    oos_sharpe: float
    oos_max_drawdown: float
    oos_total_return: float
    n_folds: int


def walk_forward(df: pd.DataFrame, strategy, timeframe: str,
                 train_days: int = 120, test_days: int = 30,
                 fees: float = 0.001, slippage: float = 0.0005) -> WFOResult:
    ppy = PERIODS_PER_YEAR[timeframe]
    grid = strategy.grid()

    # 1) Ein Backtest je Kombination über das ganze Segment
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

    # 2) Rolling Folds über das Segment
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
            f"Segment zu kurz für Walk-Forward ({train_days}+{test_days} Tage nötig, "
            f"Segment hat {(end - start).days} Tage)."
        )

    # 3) Pro Fold: Auswahl auf Train-Fenster, Auswertung auf Test-Fenster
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

    # 4) Stabilste Kombination = am häufigsten gewählt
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
