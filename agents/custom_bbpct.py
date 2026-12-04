"""custom_bbpct — im Strategie-Builder erstellt.

Entry   : Bollinger %b (20, 2σ) (Periode 20) · Mean-Reversion (kreuzt unter Level = Long) · Level 0.0 / 1.0
Filter  : EMA(200)-Trend
Exit    : Stop 2.0*ATR · Target 2.0:1 · Bias-Exit EMA(50)
Richtung: Long + Short

Generiert vom Lab-Builder — Datei ist normaler Agent-Code und kann frei
editiert werden (Parameter unten in P, Logik in signals()).
"""
import numpy as np
import pandas as pd

STRATEGY_NAME = "custom_bbpct"
RISK, LEV, COST, ACCOUNT = 0.0025, 1.0, 0.003, 5000.0
P = {"period": 20, "period2": 50, "level": 0.0, "level_short": 1.0,
     "atr_window": 14, "sl_atr": 2.0, "rr": 2.0, "bias_ema": 50}
WATCHLIST = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
             "LINKUSDT", "AVAXUSDT", "DOGEUSDT", "LTCUSDT"]
BINANCE = "https://api.binance.com/api/v3/klines"


def _atr(df, window):
    pc = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(),
                    (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / window, adjust=False).mean()


def _rsi(close, length):
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / length, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / length, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def _adx(df, length):
    up = df["high"].diff()
    dn = -df["low"].diff()
    plus = pd.Series(np.where((up > dn) & (up > 0), up, 0.0), df.index)
    minus = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), df.index)
    atr = _atr(df, length)
    pdi = 100 * plus.ewm(alpha=1 / length, adjust=False).mean() / atr
    mdi = 100 * minus.ewm(alpha=1 / length, adjust=False).mean() / atr
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    return dx.ewm(alpha=1 / length, adjust=False).mean()


def signals(df, p):
    close = df["close"]
    idx = df.index

    # ---- Entry-Indikator: Bollinger %b (20, 2σ) ----
    mid = close.rolling(20).mean()
    sd = close.rolling(20).std()
    ind = (close - (mid - 2*sd)) / ((4*sd).replace(0, np.nan))

    lv, lv_s = float(p["level"]), float(p["level_short"])
    below = ind < lv
    above = ind > lv_s
    long_raw = below & ~below.shift(1, fill_value=False)
    short_raw = above & ~above.shift(1, fill_value=False)

    # ---- Trendfilter: EMA(200)-Trend ----
    trend = close.ewm(span=200, adjust=False).mean()
    long_e = (long_raw & (close > trend)).fillna(False)
    short_e = (short_raw & (close < trend)).fillna(False)


    a = _atr(df, int(p["atr_window"]))
    sfrac = (float(p["sl_atr"]) * a / close).clip(lower=0.005, upper=0.12)
    tfrac = sfrac * float(p["rr"])
    slst = pd.Series(np.nan, idx); tpst = pd.Series(np.nan, idx)
    m = long_e | short_e
    slst[m] = sfrac[m]; tpst[m] = tfrac[m]

    bias_n = int(p["bias_ema"])
    bias = close.ewm(span=bias_n, adjust=False).mean() if bias_n > 0 else pd.Series(np.nan, idx)
    return long_e, short_e, slst, tpst, bias
