"""Bollinger-Band Mean-Reversion — John Bollinger.

Quelle (publiziert): John Bollinger, "Bollinger on Bollinger Bands" (2001).
Klassische Band-Rueckkehr-Logik, unzaehlige Open-Source-Repliken.

- Long : Close faellt unter das untere Band (20, 2σ), Trendfilter Close > SMA(200)
- Short: Close steigt ueber das obere Band, Close < SMA(200)
- Stop 2*ATR, Target 1.5:1 — KEIN Bias-Exit (ewma = NaN):
  Mean-Reversion exitet ueber Stop/Target, nicht ueber Trendlinien.

HINWEIS: Diese Datei hat bewusst KEIN simulate() — das Lab haengt die
Standard-Exit-Engine automatisch an (Demo fuer den lockeren Upload-Contract).
"""
import numpy as np
import pandas as pd

STRATEGY_NAME = "bollinger_meanrev"
RISK, LEV, COST, ACCOUNT = 0.0025, 1.0, 0.003, 5000.0
P = {"bb_len": 20, "bb_dev": 2.0, "trend_sma": 200, "atr_window": 14,
     "sl_atr": 2.0, "rr": 1.5}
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
    mid = close.rolling(int(p["bb_len"])).mean()
    sd = close.rolling(int(p["bb_len"])).std()
    upper = mid + float(p["bb_dev"]) * sd
    lower = mid - float(p["bb_dev"]) * sd
    trend = close.rolling(int(p["trend_sma"])).mean()
    # nur der Kreuzungs-Balken (Close verlaesst das Band), nicht jeder Balken draussen
    below = close < lower
    above = close > upper
    long_e = (below & ~below.shift(1, fill_value=False) & (close > trend)).fillna(False)
    short_e = (above & ~above.shift(1, fill_value=False) & (close < trend)).fillna(False)
    a = _atr(df, int(p["atr_window"]))
    sfrac = (float(p["sl_atr"]) * a / close).clip(lower=0.005, upper=0.12)
    tfrac = sfrac * float(p["rr"])
    slst = pd.Series(np.nan, df.index); tpst = pd.Series(np.nan, df.index)
    m = long_e | short_e
    slst[m] = sfrac[m]; tpst[m] = tfrac[m]
    no_bias = pd.Series(np.nan, df.index)      # NaN-ewma = kein Bias-Exit
    return long_e, short_e, slst, tpst, no_bias
