"""Parabolic SAR Trendfolge — J. Welles Wilder.

Quelle (publiziert): Wilder, "New Concepts in Technical Trading Systems"
(1978). Parabolic Stop-and-Reverse: beschleunigender Trailing-Punkt; ein
Flip der SAR-Seite = Trendwechsel-Signal. Hier mit EMA(200)-Filter, um
Seitwaertsmarkt-Flips auszusortieren (bekannteste PSAR-Schwaeche).

- Long : SAR flippt unter den Preis UND Close > EMA(200)
- Short: SAR flippt ueber den Preis UND Close < EMA(200)
- Stop 2*ATR, Target 2.5:1, Bias-Exit vs. EMA(50)

KEIN simulate() — Standard-Exit-Engine des Labs.
"""
import numpy as np
import pandas as pd

STRATEGY_NAME = "psar_trend"
RISK, LEV, COST, ACCOUNT = 0.0025, 1.0, 0.003, 5000.0
P = {"af_start": 0.02, "af_step": 0.02, "af_max": 0.2, "trend_ema": 200,
     "atr_window": 14, "sl_atr": 2.0, "rr": 2.5, "exit_ema": 50}
WATCHLIST = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
             "LINKUSDT", "AVAXUSDT", "DOGEUSDT", "LTCUSDT"]
BINANCE = "https://api.binance.com/api/v3/klines"


def _atr(df, window):
    pc = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(),
                    (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / window, adjust=False).mean()


def _psar(df, af_start, af_step, af_max):
    """-> Series[+1 long-Seite / -1 short-Seite] (Wilder-Original-Rekursion)."""
    high, low = df["high"].values, df["low"].values
    n = len(df)
    side = np.ones(n)
    sar = low[0]
    ep = high[0]
    af = af_start
    up = True
    for i in range(1, n):
        sar = sar + af * (ep - sar)
        if up:
            sar = min(sar, low[i - 1], low[i - 2] if i >= 2 else low[i - 1])
            if low[i] < sar:                     # Flip auf Short-Seite
                up, sar, ep, af = False, ep, low[i], af_start
            elif high[i] > ep:
                ep, af = high[i], min(af + af_step, af_max)
        else:
            sar = max(sar, high[i - 1], high[i - 2] if i >= 2 else high[i - 1])
            if high[i] > sar:                    # Flip auf Long-Seite
                up, sar, ep, af = True, ep, high[i], af_start
            elif low[i] < ep:
                ep, af = low[i], min(af + af_step, af_max)
        side[i] = 1 if up else -1
    return pd.Series(side, df.index)


def signals(df, p):
    close = df["close"]
    idx = df.index
    side = _psar(df, float(p["af_start"]), float(p["af_step"]), float(p["af_max"]))
    ema = close.ewm(span=int(p["trend_ema"]), adjust=False).mean()

    flip_up = (side > 0) & (side.shift(1) <= 0)
    flip_dn = (side < 0) & (side.shift(1) >= 0)
    long_e = (flip_up & (close > ema)).fillna(False)
    short_e = (flip_dn & (close < ema)).fillna(False)

    a = _atr(df, int(p["atr_window"]))
    sfrac = (float(p["sl_atr"]) * a / close).clip(lower=0.005, upper=0.12)
    tfrac = sfrac * float(p["rr"])
    slst = pd.Series(np.nan, idx); tpst = pd.Series(np.nan, idx)
    m = long_e | short_e
    slst[m] = sfrac[m]; tpst[m] = tfrac[m]
    return long_e, short_e, slst, tpst, close.ewm(span=int(p["exit_ema"]), adjust=False).mean()
