"""Dual Supertrend + EMA/RSI-Filter — QuantConnect-League-Strategie.

Quelle: QuantConnect League "Crypto and Stock Momentum" (2024-Q2) —
EMA-Trendfilter + RSI-Momentum + ZWEI Supertrend-Indikatoren (10, x2.5 und
10, x3.0); beide muessen buellish sein -> weniger Fehlsignale. Supertrend
selbst: Olivier Seban. Vielgenutzt in QC-Community-Leaderboards.

- Long : beide Supertrends drehen bullish, Close > EMA(200), RSI(14) > 50
- Short: gespiegelt
- Stop 2*ATR, Target 2:1, Bias-Exit vs. Supertrend(10, 3.0)-Linie
  (die natuerliche Supertrend-Exit-Logik: Flip der Linie = Ausstieg)

KEIN simulate() — Standard-Exit-Engine des Labs.
"""
import numpy as np
import pandas as pd

STRATEGY_NAME = "supertrend_dual"
RISK, LEV, COST, ACCOUNT = 0.0025, 1.0, 0.003, 5000.0
P = {"st_period": 10, "st_mult_a": 2.5, "st_mult_b": 3.0,
     "trend_ema": 200, "rsi_len": 14, "atr_window": 14, "sl_atr": 2.0, "rr": 2.0}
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


def _supertrend(df, period, mult):
    """-> (linie: Series, richtung: Series[+1 bullish / -1 bearish])."""
    hl2 = (df["high"] + df["low"]) / 2
    a = _atr(df, period)
    ub = (hl2 + mult * a).values
    lb = (hl2 - mult * a).values
    close = df["close"].values
    n = len(df)
    line = np.full(n, np.nan)
    trend = np.ones(n)
    fu, fl = ub[0], lb[0]           # "final" upper/lower (geratchte Baender)
    for i in range(1, n):
        fu = min(ub[i], fu) if close[i - 1] <= fu else ub[i]
        fl = max(lb[i], fl) if close[i - 1] >= fl else lb[i]
        if close[i] > fu:
            trend[i] = 1
        elif close[i] < fl:
            trend[i] = -1
        else:
            trend[i] = trend[i - 1]
        line[i] = fl if trend[i] == 1 else fu
    ix = df.index
    return pd.Series(line, ix), pd.Series(trend, ix)


def signals(df, p):
    close = df["close"]
    idx = df.index
    line_a, tr_a = _supertrend(df, int(p["st_period"]), float(p["st_mult_a"]))
    line_b, tr_b = _supertrend(df, int(p["st_period"]), float(p["st_mult_b"]))
    ema = close.ewm(span=int(p["trend_ema"]), adjust=False).mean()
    rsi = _rsi(close, int(p["rsi_len"]))

    both_up = (tr_a > 0) & (tr_b > 0)
    both_dn = (tr_a < 0) & (tr_b < 0)
    long_e = (both_up & ~both_up.shift(1, fill_value=False)
              & (close > ema) & (rsi > 50)).fillna(False)
    short_e = (both_dn & ~both_dn.shift(1, fill_value=False)
               & (close < ema) & (rsi < 50)).fillna(False)

    a = _atr(df, int(p["atr_window"]))
    sfrac = (float(p["sl_atr"]) * a / close).clip(lower=0.005, upper=0.12)
    tfrac = sfrac * float(p["rr"])
    slst = pd.Series(np.nan, idx); tpst = pd.Series(np.nan, idx)
    m = long_e | short_e
    slst[m] = sfrac[m]; tpst[m] = tfrac[m]
    return long_e, short_e, slst, tpst, line_b     # Bias-Exit = ST(10,3)-Linie
