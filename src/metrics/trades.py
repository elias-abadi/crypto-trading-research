"""Trade-Kennzahlen aus Trader-Sicht — die Zahlen, auf die es beim Optimieren
ankommt: wie viele Trades, wie viele grün/rot, Trefferquote, CRV, Profit-Faktor.
"""
import numpy as np
import pandas as pd


def compute_trade_stats(trades: pd.DataFrame) -> dict:
    """Erwartet Spalte 'return' (Rendite je Trade). Robuste Defaults bei 0 Trades."""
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
        # CRV / Risk-Reward: durchschnittlicher Gewinn geteilt durch durchschn. Verlust
        "rr": float(avg_win / abs(avg_loss)) if avg_loss != 0 else np.nan,
        # Profit-Faktor: Summe Gewinne / Summe Verluste (>1 = profitabel)
        "profit_factor": float(gross_win / gross_loss) if gross_loss > 0 else np.nan,
        "expectancy": float(r.mean()),  # Ø Ergebnis pro Trade
        "best_trade": float(r.max()),
        "worst_trade": float(r.min()),
    }
