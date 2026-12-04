"""Equity/index data via the Yahoo Finance v8 chart API (no API key).

Second data source next to Binance: US equities, ETFs and indices. Returns
the same DataFrame format as the Binance fetch (open/high/low/close/volume,
UTC index), so agents notice no difference. NO tbvol (Yahoo has no order
flow; oflow_imbalance then simply produces no signals).

Yahoo interval limits:
  1m: max ~7 days | 5m/15m/30m: max ~60 days | 60m: max ~730 days | 1d+: full
Multi-hour TFs (2h..12h) do not exist on Yahoo -> resampled from 60m;
3d from 1d. Periods outside the limit are clamped silently.
"""
from __future__ import annotations

import time as _time

import pandas as pd
import requests

YAHOO_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

# lab TF -> (Yahoo base interval, resample rule or None, max days of history)
TF_PLAN = {
    "1m": ("1m", None, 7),
    "5m": ("5m", None, 60),
    "15m": ("15m", None, 60),
    "30m": ("30m", None, 60),
    "1h": ("60m", None, 729),
    "2h": ("60m", "2h", 729),
    "4h": ("60m", "4h", 729),
    "6h": ("60m", "6h", 729),
    "8h": ("60m", "8h", 729),
    "12h": ("60m", "12h", 729),
    "1d": ("1d", None, 20 * 365),
    "3d": ("1d", "3D", 20 * 365),
    "1w": ("1wk", None, 20 * 365),
    "1M": ("1mo", None, 20 * 365),
}

_session = requests.Session()


def is_equity(symbol: str) -> bool:
    """Crypto pairs end in USDT/USDC/BTC etc.; everything else = Yahoo."""
    s = symbol.upper()
    return not (s.endswith("USDT") or s.endswith("USDC") or s.endswith("BUSD"))


def fetch_range(symbol: str, tf: str, start_ms: int, end_ms: int) -> pd.DataFrame:
    """OHLCV for an equity/index in the time window. Raises ValueError for an unknown
    symbol/TF; silently clamps start times that are too old to the Yahoo limit."""
    plan = TF_PLAN.get(tf)
    if plan is None:
        raise ValueError(f"TF {tf} not supported for equities")
    base, rule, max_days = plan

    now_ms = int(_time.time() * 1000)
    min_start = now_ms - max_days * 86_400_000
    p1 = max(start_ms, min_start) // 1000
    p2 = min(end_ms, now_ms) // 1000
    if p2 <= p1:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])

    r = _session.get(YAHOO_URL.format(symbol=symbol),
                     params={"period1": p1, "period2": p2, "interval": base,
                             "events": "history", "includeAdjustedClose": "false"},
                     headers=_HEADERS, timeout=30)
    if r.status_code == 404:
        raise ValueError(f"Yahoo does not know symbol '{symbol}'")
    r.raise_for_status()
    j = r.json()
    result = (j.get("chart") or {}).get("result") or []
    if not result:
        err = ((j.get("chart") or {}).get("error") or {}).get("description", "leere Antwort")
        raise ValueError(f"Yahoo error for {symbol}: {err}")

    res = result[0]
    ts = res.get("timestamp") or []
    quote = ((res.get("indicators") or {}).get("quote") or [{}])[0]
    if not ts or not quote:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])

    df = pd.DataFrame({
        "t": pd.to_datetime(ts, unit="s", utc=True),
        "open": quote.get("open"), "high": quote.get("high"),
        "low": quote.get("low"), "close": quote.get("close"),
        "volume": quote.get("volume"),
    }).dropna(subset=["open", "high", "low", "close"])
    df["volume"] = df["volume"].fillna(0.0)
    df = df.set_index("t").sort_index()
    df = df[~df.index.duplicated(keep="first")].astype(float)

    if rule:
        df = (df.resample(rule)
                .agg({"open": "first", "high": "max", "low": "min",
                      "close": "last", "volume": "sum"})
                .dropna(subset=["open", "high", "low", "close"]))
    return df


def fetch_history(symbol: str, tf: str, limit: int = 500) -> list[dict]:
    """Last N candles in chart format (for /api/history)."""
    plan = TF_PLAN.get(tf) or TF_PLAN["1d"]
    _base, _rule, max_days = plan
    # request a roughly large enough period, then cut to limit
    tf_sec = {"1m": 60, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600, "2h": 7200,
              "4h": 14400, "6h": 21600, "8h": 28800, "12h": 43200, "1d": 86400,
              "3d": 259200, "1w": 604800, "1M": 2592000}.get(tf, 86400)
    span_ms = min(int(limit * tf_sec * 1.6 * 1000), max_days * 86_400_000)
    end_ms = int(_time.time() * 1000)
    df = fetch_range(symbol, tf, end_ms - span_ms, end_ms)
    df = df.tail(limit)
    return [{"time": int(ix.timestamp()), "open": float(o), "high": float(h),
             "low": float(l), "close": float(c), "volume": float(v), "closed": True}
            for ix, o, h, l, c, v in zip(df.index, df["open"], df["high"],
                                         df["low"], df["close"], df["volume"])]
