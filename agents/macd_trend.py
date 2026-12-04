"""MACD-Trendfolge — Gerald Appel.

Quelle (publiziert): Gerald Appel entwickelte den MACD in den 1970ern;
Standardwerk "Technical Analysis: Power Tools for Active Investors" (2005).
MACD(12,26,9)-Signalkreuzung ist DER Lehrbuch-Trendindikator.

- Long : MACD-Linie kreuzt ueber Signal-Linie, Trendfilter Close > EMA(200)
- Short: MACD kreuzt unter Signal, Close < EMA(200)
- Stop 2*ATR, Target 2.5:1, Bias-Exit vs. EMA(50)

HINWEIS: bewusst KEIN simulate() — Standard-Exit-Engine des Labs.
"""
import numpy as np
import pandas as pd

STRATEGY_NAME = "macd_trend"
RISK, LEV, COST, ACCOUNT = 0.0025, 1.0, 0.003, 5000.0
P = {"fast": 12, "slow": 26, "signal": 9, "trend_ema": 200,
     "atr_window": 14, "sl_atr": 2.0, "rr": 2.5, "exit_ema": 50}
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
    ema = lambda s, n: s.ewm(span=n, adjust=False).mean()   # noqa: E731
    macd = ema(close, int(p["fast"])) - ema(close, int(p["slow"]))
    sig = ema(macd, int(p["signal"]))
    trend = ema(close, int(p["trend_ema"]))
    cross_up = (macd > sig) & (macd.shift(1) <= sig.shift(1))
    cross_dn = (macd < sig) & (macd.shift(1) >= sig.shift(1))
    long_e = (cross_up & (close > trend)).fillna(False)
    short_e = (cross_dn & (close < trend)).fillna(False)
    a = _atr(df, int(p["atr_window"]))
    sfrac = (float(p["sl_atr"]) * a / close).clip(lower=0.005, upper=0.12)
    tfrac = sfrac * float(p["rr"])
    slst = pd.Series(np.nan, df.index); tpst = pd.Series(np.nan, df.index)
    m = long_e | short_e
    slst[m] = sfrac[m]; tpst[m] = tfrac[m]
    return long_e, short_e, slst, tpst, ema(close, int(p["exit_ema"]))
