"""Donchian channel breakout: "Turtle Trading" system 1 (adapted).

Source (published): Richard Dennis / William Eckhardt, the Turtle rules
(disclosed by Curtis Faith, "Way of the Turtle", 2007; the original rules
are freely available as "The Original Turtle Trading Rules").

Logic (mapped onto the lab framework):
- Entry long : close breaks above the N-period high (upper Donchian)
- Entry short: close breaks below the N-period low (lower Donchian)
- Stop      : 2 * ATR (the Turtles' "2N")
- Target    : 2:1 on the stop (the Turtles used trailing exits; here a
              framework-compatible hard target + bias exit vs. EMA)
- Bias exit : close crosses EMA(50) against the position

Classic trend-following system: low hit rate, positive skew; it lives
off a few large winners. Expectation on crypto/4h untested.
"""
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests

STRATEGY_NAME = "donchian_turtle"
RISK, LEV, COST, ACCOUNT = 0.0025, 1.0, 0.003, 5000.0
P = {"channel": 20, "atr_window": 14, "sl_atr": 2.0, "rr": 2.0, "exit_ema": 50}
WATCHLIST = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
             "LINKUSDT", "AVAXUSDT", "DOGEUSDT", "LTCUSDT"]
BINANCE = "https://api.binance.com/api/v3/klines"
TF_MS = {"1m": 60_000, "5m": 300_000, "15m": 900_000, "30m": 1_800_000,
         "1h": 3_600_000, "2h": 7_200_000, "4h": 14_400_000, "6h": 21_600_000,
         "8h": 28_800_000, "12h": 43_200_000, "1d": 86_400_000}


def fetch_recent(symbol, tf="4h", days=320):
    end = int(pd.Timestamp.now(tz="UTC").timestamp() * 1000)
    cur = end - days * 86_400_000
    rows = []
    while cur < end:
        r = requests.get(BINANCE, params={"symbol": symbol, "interval": tf,
                         "startTime": cur, "limit": 1000}, timeout=30)
        r.raise_for_status()
        b = r.json()
        if not b:
            break
        rows.extend(b); cur = b[-1][0] + TF_MS[tf]; time.sleep(0.1)
    cols = ["t", "open", "high", "low", "close", "volume", "x1", "x2", "x3", "x4", "x5", "x6"]
    df = pd.DataFrame(rows, columns=cols)[["t", "open", "high", "low", "close", "volume"]].astype(float)
    df["t"] = pd.to_datetime(df["t"], unit="ms", utc=True)
    return df.set_index("t").sort_index().loc[lambda d: ~d.index.duplicated(keep="first")].iloc[:-1]


def _atr(df, window):
    pc = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(),
                    (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / window, adjust=False).mean()


def signals(df, p):
    close = df["close"]
    n = int(p["channel"])
    upper = df["high"].rolling(n).max().shift(1)     # channel WITHOUT the current candle
    lower = df["low"].rolling(n).min().shift(1)
    long_e = (close > upper).fillna(False)
    short_e = (close < lower).fillna(False)
    # only the FIRST breakout bar, not every bar above the channel
    long_e = long_e & ~long_e.shift(1, fill_value=False)
    short_e = short_e & ~short_e.shift(1, fill_value=False)
    a = _atr(df, int(p["atr_window"]))
    sfrac = (float(p["sl_atr"]) * a / close).clip(lower=0.005, upper=0.12)
    tfrac = sfrac * float(p["rr"])
    slst = pd.Series(np.nan, df.index); tpst = pd.Series(np.nan, df.index)
    m = long_e | short_e
    slst[m] = sfrac[m]; tpst[m] = tfrac[m]
    exit_bias = close.ewm(span=int(p["exit_ema"]), adjust=False).mean()
    return long_e, short_e, slst, tpst, exit_bias


def simulate(df, long_e, short_e, slst, tpst, ewma):
    close, high, low = df["close"].values, df["high"].values, df["low"].values
    wv = ewma.values; ix = df.index; n = len(df)
    le, se, slv, tpv = long_e.values, short_e.values, slst.values, tpst.values
    trades = []; i = 0
    while i < n:
        if not (le[i] or se[i]):
            i += 1; continue
        sfrac = slv[i]
        if np.isnan(sfrac) or sfrac <= 0:
            i += 1; continue
        side = "Long" if le[i] else "Short"; entry, tfrac = close[i], tpv[i]
        if side == "Long":
            stop, target = entry * (1 - sfrac), entry * (1 + tfrac)
        else:
            stop, target = entry * (1 + sfrac), entry * (1 - tfrac)
        realized, exit_i, reason = None, i, "eod"
        for j in range(i + 1, min(n, i + 300)):
            exit_i = j
            if side == "Long":
                if low[j] <= stop: realized, reason = stop / entry - 1, "stop"; break
                if high[j] >= target: realized, reason = target / entry - 1, "target"; break
                if close[j] < wv[j]: realized, reason = close[j] / entry - 1, "bias"; break
            else:
                if high[j] >= stop: realized, reason = entry / stop - 1, "stop"; break
                if low[j] <= target: realized, reason = entry / target - 1, "target"; break
                if close[j] > wv[j]: realized, reason = entry / close[j] - 1, "bias"; break
        if realized is None:
            px = close[exit_i]
            realized = (px / entry - 1) if side == "Long" else (entry / px - 1)
        realized -= COST
        trades.append({"entry_time": ix[i], "exit_time": ix[exit_i], "side": side,
                       "entry_px": entry, "stop_px": stop, "target_px": target,
                       "risk_frac": sfrac, "trade_ret": realized, "exit_reason": reason})
        i = exit_i + 1
    return pd.DataFrame(trades)
