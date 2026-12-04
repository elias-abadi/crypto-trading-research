"""Z-Score Mean-Reversion — der Lehrbuch-Klassiker.

Quelle: Standardansatz der Mean-Reversion-Literatur (u. a. Ernest Chan,
"Algorithmic Trading: Winning Strategies", 2013, Kap. 2-3): Abstand vom
gleitenden Mittel in Standardabweichungen als Signal.

- z      = (Close - SMA(n)) / Std(n)
- Long   : z kreuzt unter -z_entry (gestreckt nach unten), Close > SMA(200)
- Short  : z kreuzt ueber +z_entry, Close < SMA(200)
- Stop 2*ATR, Target 1.5:1 — kein Bias-Exit (Reversion: Stop/Target only)

KEIN simulate() — Standard-Exit-Engine des Labs.
"""
import numpy as np
import pandas as pd

STRATEGY_NAME = "zscore_sma"
RISK, LEV, COST, ACCOUNT = 0.0025, 1.0, 0.003, 5000.0
P = {"z_len": 50, "z_entry": 2.0, "trend_sma": 200,
     "atr_window": 14, "sl_atr": 2.0, "rr": 1.5}
WATCHLIST = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
             "LINKUSDT", "AVAXUSDT", "DOGEUSDT", "LTCUSDT"]
BINANCE = "https://api.binance.com/api/v3/klines"


def _atr(df, window):
    pc = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(),
                    (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / window, adjust=False).mean()


def signals(df, p):
    close = df["close"]
    idx = df.index
    n = int(p["z_len"])
    mu = close.rolling(n).mean()
    sd = close.rolling(n).std().replace(0, np.nan)
    z = (close - mu) / sd
    trend = close.rolling(int(p["trend_sma"])).mean()

    thr = float(p["z_entry"])
    lo = z < -thr
    hi = z > thr
    long_e = (lo & ~lo.shift(1, fill_value=False) & (close > trend)).fillna(False)
    short_e = (hi & ~hi.shift(1, fill_value=False) & (close < trend)).fillna(False)

    a = _atr(df, int(p["atr_window"]))
    sfrac = (float(p["sl_atr"]) * a / close).clip(lower=0.005, upper=0.12)
    tfrac = sfrac * float(p["rr"])
    slst = pd.Series(np.nan, idx); tpst = pd.Series(np.nan, idx)
    m = long_e | short_e
    slst[m] = sfrac[m]; tpst[m] = tfrac[m]
    return long_e, short_e, slst, tpst, pd.Series(np.nan, idx)
