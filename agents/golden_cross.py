"""Golden cross / death cross: SMA(50/200) crossover.

Source: a classic, widely published signal (studied at length in, among
others, Brock/Lakonishok/LeBaron, "Simple Technical Trading Rules and the
Stochastic Properties of Stock Returns", Journal of Finance 1992, the
most-cited academic study of moving-average rules).

- Long : SMA(50) crosses above SMA(200)  (golden cross)
- Short: SMA(50) crosses below SMA(200)  (death cross)
- Stop 3*ATR, target 3:1, bias exit vs. SMA(50)
- Very few signals per symbol/timeframe; more on lower timeframes.

NOTE: deliberately NO simulate(); uses the lab's standard exit engine.
"""
import numpy as np
import pandas as pd

STRATEGY_NAME = "golden_cross"
RISK, LEV, COST, ACCOUNT = 0.0025, 1.0, 0.003, 5000.0
P = {"fast": 50, "slow": 200, "atr_window": 14, "sl_atr": 3.0, "rr": 3.0}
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
    f = close.rolling(int(p["fast"])).mean()
    s = close.rolling(int(p["slow"])).mean()
    long_e = ((f > s) & (f.shift(1) <= s.shift(1))).fillna(False)
    short_e = ((f < s) & (f.shift(1) >= s.shift(1))).fillna(False)
    a = _atr(df, int(p["atr_window"]))
    sfrac = (float(p["sl_atr"]) * a / close).clip(lower=0.005, upper=0.12)
    tfrac = sfrac * float(p["rr"])
    slst = pd.Series(np.nan, df.index); tpst = pd.Series(np.nan, df.index)
    m = long_e | short_e
    slst[m] = sfrac[m]; tpst[m] = tfrac[m]
    return long_e, short_e, slst, tpst, f      # Bias-Exit vs. SMA(50)
