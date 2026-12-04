"""MACD trend following (Gerald Appel).

Source (published): Gerald Appel developed the MACD in the 1970s; standard
reference "Technical Analysis: Power Tools for Active Investors" (2005).
The MACD(12,26,9) signal crossover is THE textbook trend indicator.

- Long : MACD line crosses above the signal line, trend filter close > EMA(200)
- Short: MACD crosses below the signal line, close < EMA(200)
- Stop 2*ATR, target 2.5:1, bias exit vs. EMA(50)

NOTE: deliberately NO simulate(); uses the lab's standard exit engine.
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
