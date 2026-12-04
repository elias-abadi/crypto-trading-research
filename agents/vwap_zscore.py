"""VWAP-Z-Score Mean-Reversion.

Quelle (publiziert): Ananth Madhavan, "VWAP Strategies", Journal of Portfolio
Management / Trading (2002) — VWAP als fairer Referenzpreis institutioneller
Execution. Reversion zum VWAP ist ein Standard-Baustein in Execution- und
Intraday-Literatur (u. a. Kissell/Glantz, "Optimal Trading Strategies").

Logik:
- Rolling-VWAP ueber W Bars: sum(TypPreis*Vol) / sum(Vol)
- dev = (Close - VWAP) / VWAP ; z = Z-Score von dev ueber das Fenster
- Long  : z kreuzt unter -Schwelle (2σ unter VWAP gestreckt) UND Close > SMA(200)
- Short : z kreuzt ueber +Schwelle UND Close < SMA(200)
- Stop 2*ATR, Target 1.5:1 — KEIN Bias-Exit (Mean-Reversion: Stop/Target only)

KEIN simulate() — Standard-Exit-Engine des Labs.
"""
import time

import numpy as np
import pandas as pd
import requests

STRATEGY_NAME = "vwap_zscore"
RISK, LEV, COST, ACCOUNT = 0.0025, 1.0, 0.003, 5000.0
P = {"vwap_window": 100, "z_entry": 2.0, "trend_sma": 200,
     "atr_window": 14, "sl_atr": 2.0, "rr": 1.5}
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
    idx = df.index
    w = int(p["vwap_window"])
    tp = (df["high"] + df["low"] + df["close"]) / 3
    pv = (tp * df["volume"]).rolling(w).sum()
    vv = df["volume"].rolling(w).sum().replace(0, np.nan)
    vwap = pv / vv
    dev = (close - vwap) / vwap
    mu = dev.rolling(w).mean()
    sd = dev.rolling(w).std()
    z = (dev - mu) / sd.replace(0, np.nan)

    trend = close.rolling(int(p["trend_sma"])).mean()
    thr = float(p["z_entry"])
    lo = z < -thr
    hi = z > thr
    long_e = (lo & ~lo.shift(1, fill_value=False) & (close > trend)).fillna(False)
    short_e = (hi & ~hi.shift(1, fill_value=False) & (close < trend)).fillna(False)

    a = _atr(df, int(p["atr_window"]))
    sfrac = (float(p["sl_atr"]) * a / close).clip(lower=0.005, upper=0.12)
    tfrac = sfrac * float(p["rr"])
    slst = pd.Series(np.nan, idx); tpst = pd.Series(np.nan, idx)
    m = long_e | short_e
    slst[m] = sfrac[m]; tpst[m] = tfrac[m]
    no_bias = pd.Series(np.nan, idx)       # Mean-Reversion: kein Bias-Exit
    return long_e, short_e, slst, tpst, no_bias
