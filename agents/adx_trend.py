"""ADX/DMI-Trendfolge — J. Welles Wilder.

Quelle (publiziert): Wilder, "New Concepts in Technical Trading Systems"
(1978) — dasselbe Buch, das RSI, ATR und Parabolic SAR einfuehrte.
Directional Movement: +DI/-DI-Kreuzung als Signal, ADX > Schwelle als
Trendstaerke-Filter (Wilders Kernidee: nur handeln, wenn ueberhaupt Trend da ist).

- Long : +DI kreuzt ueber -DI UND ADX(14) > 25
- Short: -DI kreuzt ueber +DI UND ADX(14) > 25
- Stop 2*ATR, Target 2:1, Bias-Exit vs. EMA(50)

KEIN simulate() — Standard-Exit-Engine des Labs.
"""
import numpy as np
import pandas as pd

STRATEGY_NAME = "adx_trend"
RISK, LEV, COST, ACCOUNT = 0.0025, 1.0, 0.003, 5000.0
P = {"dmi_len": 14, "adx_min": 25, "atr_window": 14, "sl_atr": 2.0, "rr": 2.0,
     "exit_ema": 50}
WATCHLIST = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
             "LINKUSDT", "AVAXUSDT", "DOGEUSDT", "LTCUSDT"]
BINANCE = "https://api.binance.com/api/v3/klines"


def _atr(df, window):
    pc = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(),
                    (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / window, adjust=False).mean()


def _dmi(df, length):
    up = df["high"].diff()
    dn = -df["low"].diff()
    plus = pd.Series(np.where((up > dn) & (up > 0), up, 0.0), df.index)
    minus = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), df.index)
    atr = _atr(df, length)
    pdi = 100 * plus.ewm(alpha=1 / length, adjust=False).mean() / atr
    mdi = 100 * minus.ewm(alpha=1 / length, adjust=False).mean() / atr
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    adx = dx.ewm(alpha=1 / length, adjust=False).mean()
    return pdi, mdi, adx


def signals(df, p):
    close = df["close"]
    idx = df.index
    pdi, mdi, adx = _dmi(df, int(p["dmi_len"]))
    strong = adx > float(p["adx_min"])
    cross_up = (pdi > mdi) & (pdi.shift(1) <= mdi.shift(1))
    cross_dn = (mdi > pdi) & (mdi.shift(1) <= pdi.shift(1))
    long_e = (cross_up & strong).fillna(False)
    short_e = (cross_dn & strong).fillna(False)

    a = _atr(df, int(p["atr_window"]))
    sfrac = (float(p["sl_atr"]) * a / close).clip(lower=0.005, upper=0.12)
    tfrac = sfrac * float(p["rr"])
    slst = pd.Series(np.nan, idx); tpst = pd.Series(np.nan, idx)
    m = long_e | short_e
    slst[m] = sfrac[m]; tpst[m] = tfrac[m]
    return long_e, short_e, slst, tpst, close.ewm(span=int(p["exit_ema"]), adjust=False).mean()
