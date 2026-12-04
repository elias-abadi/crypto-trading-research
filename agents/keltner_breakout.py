"""Keltner-Channel-Breakout — Chester Keltner / Linda Raschke.

Quelle (publiziert): Chester Keltner, "How to Make Money in Commodities"
(1960); moderne ATR-Variante popularisiert von Linda Bradford Raschke
(EMA(20)-Mittellinie + ATR-Baender), Standard in "Street Smarts" (1996).

- Long : Close schliesst OBERHALB des oberen Bandes (EMA20 + 2*ATR),
         nur der erste Ausbruchs-Balken
- Short: Close unter dem unteren Band, gespiegelt
- Stop 2*ATR, Target 2:1, Bias-Exit vs. Kanal-Mittellinie (EMA20)

KEIN simulate() — Standard-Exit-Engine des Labs.
"""
import numpy as np
import pandas as pd

STRATEGY_NAME = "keltner_breakout"
RISK, LEV, COST, ACCOUNT = 0.0025, 1.0, 0.003, 5000.0
P = {"ema_len": 20, "kc_mult": 2.0, "atr_window": 14, "sl_atr": 2.0, "rr": 2.0}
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
    mid = close.ewm(span=int(p["ema_len"]), adjust=False).mean()
    a = _atr(df, int(p["atr_window"]))
    upper = mid + float(p["kc_mult"]) * a
    lower = mid - float(p["kc_mult"]) * a

    above = close > upper
    below = close < lower
    long_e = (above & ~above.shift(1, fill_value=False)).fillna(False)
    short_e = (below & ~below.shift(1, fill_value=False)).fillna(False)

    sfrac = (float(p["sl_atr"]) * a / close).clip(lower=0.005, upper=0.12)
    tfrac = sfrac * float(p["rr"])
    slst = pd.Series(np.nan, idx); tpst = pd.Series(np.nan, idx)
    m = long_e | short_e
    slst[m] = sfrac[m]; tpst[m] = tfrac[m]
    return long_e, short_e, slst, tpst, mid       # Bias-Exit = Mittellinie
