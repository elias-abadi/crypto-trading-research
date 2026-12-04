"""Trade metrics from a trader's point of view, the numbers that matter when
optimising: how many trades, how many green/red, hit rate, reward-to-risk, profit factor.
"""
import numpy as np
import pandas as pd


def compute_trade_stats(trades: pd.DataFrame) -> dict:
    """Expects a 'return' column (return per trade). Robust defaults for 0 trades."""
    empty = {
        "n_trades": 0, "wins": 0, "losses": 0, "win_rate": np.nan,
        "avg_win": np.nan, "avg_loss": np.nan, "rr": np.nan,
        "profit_factor": np.nan, "expectancy": np.nan,
        "best_trade": np.nan, "worst_trade": np.nan,
    }
    if trades is None or len(trades) == 0 or "return" not in trades:
        return empty
    r = trades["return"].astype(float)
    n = len(r)
    win = r[r > 0]
    loss = r[r <= 0]
    gross_win = float(win.sum())
    gross_loss = float(abs(loss.sum()))
    avg_win = float(win.mean()) if len(win) else 0.0
    avg_loss = float(loss.mean()) if len(loss) else 0.0  # <= 0
    return {
        "n_trades": n,
        "wins": int(len(win)),
        "losses": int(len(loss)),
        "win_rate": float(len(win) / n),
        "avg_win": avg_win,
        "avg_loss": avg_loss,
        # reward-to-risk: average win divided by average loss
        "rr": float(avg_win / abs(avg_loss)) if avg_loss != 0 else np.nan,
        # profit factor: sum of wins / sum of losses (>1 = profitable)
        "profit_factor": float(gross_win / gross_loss) if gross_loss > 0 else np.nan,
        "expectancy": float(r.mean()),  # average result per trade
        "best_trade": float(r.max()),
        "worst_trade": float(r.min()),
    }
