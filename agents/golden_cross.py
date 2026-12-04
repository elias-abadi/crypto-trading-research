"""Golden Cross / Death Cross — SMA(50/200)-Kreuzung.

Quelle: klassisches, vielfach publiziertes Signal (u. a. ausführlich
untersucht in Brock/Lakonishok/LeBaron, "Simple Technical Trading Rules
and the Stochastic Properties of Stock Returns", Journal of Finance 1992 —
die meistzitierte akademische Studie zu MA-Regeln).

- Long : SMA(50) kreuzt ueber SMA(200)  (Golden Cross)
- Short: SMA(50) kreuzt unter SMA(200)  (Death Cross)
- Stop 3*ATR, Target 3:1, Bias-Exit vs. SMA(50)
- Sehr wenige Signale je Symbol/TF — auf niedrigen TFs entsprechend mehr.

HINWEIS: bewusst KEIN simulate() — Standard-Exit-Engine des Labs.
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
