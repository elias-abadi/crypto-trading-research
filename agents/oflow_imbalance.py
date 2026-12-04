"""Order-Flow-Imbalance (OFI) — Mikrostruktur-Momentum.

Quelle (publiziert): Cont, Kukanov, Stoikov, "The Price Impact of Order Book
Events", Journal of Financial Econometrics 12(1), 2014 — Order-Flow-Imbalance
als staerkster Kurzfrist-Preistreiber. Praktiker-Variante: "Volume Delta".

Daten: Echte L2-Orderbook-Historie ist nicht frei verfuegbar. Proxy hier:
Binance-Kline-Feld 9 (Taker-Buy-Base-Volume) = aggregierter Market-Buy-Flow
je Candle -> delta = buys - sells ist historisch exakt rekonstruierbar.
Das Lab liefert die Spalte als df["tbvol"] mit.

Logik:
- ofi   = (2*tbvol - volume) / volume   (Anteil Netto-Kaufdruck, -1..+1)
- z     = Z-Score des EMA-geglaetteten OFI ueber ein Rolling-Fenster
- Long  : z kreuzt ueber +Schwelle UND Close > EMA(200)  (Flow + Trend)
- Short : z kreuzt unter -Schwelle UND Close < EMA(200)
- Stop 2*ATR, Target 2:1, Bias-Exit vs. EMA(50)

KEIN simulate() — Standard-Exit-Engine des Labs.
"""
import time

import numpy as np
import pandas as pd
import requests

STRATEGY_NAME = "oflow_imbalance"
RISK, LEV, COST, ACCOUNT = 0.0025, 1.0, 0.003, 5000.0
P = {"ofi_ema": 20, "z_window": 100, "z_entry": 1.5, "trend_ema": 200,
     "atr_window": 14, "sl_atr": 2.0, "rr": 2.0, "exit_ema": 50}
WATCHLIST = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
             "LINKUSDT", "AVAXUSDT", "DOGEUSDT", "LTCUSDT"]
BINANCE = "https://api.binance.com/api/v3/klines"
TF_MS = {"1m": 60_000, "5m": 300_000, "15m": 900_000, "30m": 1_800_000,
         "1h": 3_600_000, "2h": 7_200_000, "4h": 14_400_000, "6h": 21_600_000,
         "8h": 28_800_000, "12h": 43_200_000, "1d": 86_400_000}


def fetch_recent(symbol, tf="4h", days=320):
    """Live-Fetch INKLUSIVE Taker-Buy-Volume (Kline-Feld 9)."""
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
    cols = ["t", "open", "high", "low", "close", "volume",
            "x1", "x2", "x3", "tbvol", "x5", "x6"]
    df = pd.DataFrame(rows, columns=cols)[
        ["t", "open", "high", "low", "close", "volume", "tbvol"]].astype(float)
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
    if "tbvol" not in df.columns:      # Datenquelle ohne Order-Flow -> keine Signale
        empty = pd.Series(False, idx)
        nan = pd.Series(np.nan, idx)
        return empty, empty, nan, nan, nan

    vol = df["volume"].replace(0, np.nan)
    ofi = ((2 * df["tbvol"] - df["volume"]) / vol).fillna(0.0)          # -1..+1
    ofi_s = ofi.ewm(span=int(p["ofi_ema"]), adjust=False).mean()
    mu = ofi_s.rolling(int(p["z_window"])).mean()
    sd = ofi_s.rolling(int(p["z_window"])).std()
    z = (ofi_s - mu) / sd.replace(0, np.nan)

    trend = close.ewm(span=int(p["trend_ema"]), adjust=False).mean()
    thr = float(p["z_entry"])
    hi = z > thr
    lo = z < -thr
    long_e = (hi & ~hi.shift(1, fill_value=False) & (close > trend)).fillna(False)
    short_e = (lo & ~lo.shift(1, fill_value=False) & (close < trend)).fillna(False)

    a = _atr(df, int(p["atr_window"]))
    sfrac = (float(p["sl_atr"]) * a / close).clip(lower=0.005, upper=0.12)
    tfrac = sfrac * float(p["rr"])
    slst = pd.Series(np.nan, idx); tpst = pd.Series(np.nan, idx)
    m = long_e | short_e
    slst[m] = sfrac[m]; tpst[m] = tfrac[m]
    return long_e, short_e, slst, tpst, close.ewm(span=int(p["exit_ema"]), adjust=False).mean()
