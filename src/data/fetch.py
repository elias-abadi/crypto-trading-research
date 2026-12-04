"""OHLCV from the Binance public API, cached as Parquet."""
import time

import pandas as pd
import requests

from src.config import CACHE_DIR

BINANCE_URL = "https://api.binance.com/api/v3/klines"
TF_MS = {"15m": 900_000, "30m": 1_800_000, "1h": 3_600_000, "4h": 14_400_000,
         "8h": 28_800_000, "12h": 43_200_000, "1d": 86_400_000}

COLUMNS = ["open_time", "open", "high", "low", "close", "volume",
           "close_time", "qav", "n_trades", "tbbav", "tbqav", "ignore"]


def fetch_ohlcv(symbol: str, timeframe: str, start: str = "2021-01-01",
                end: str | None = None, force: bool = False) -> pd.DataFrame:
    """Load OHLCV with a Parquet cache. Index: UTC open_time."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file = CACHE_DIR / f"{symbol}_{timeframe}.parquet"
    if cache_file.exists() and not force:
        df = pd.read_parquet(cache_file)
        if df.index[0] <= pd.Timestamp(start, tz="UTC"):
            return df.loc[pd.Timestamp(start, tz="UTC"):]

    start_ms = int(pd.Timestamp(start, tz="UTC").timestamp() * 1000)
    end_ts = pd.Timestamp(end, tz="UTC") if end else pd.Timestamp.now(tz="UTC")
    end_ms = int(end_ts.timestamp() * 1000)

    rows = []
    cursor = start_ms
    while cursor < end_ms:
        resp = requests.get(BINANCE_URL, params={
            "symbol": symbol, "interval": timeframe,
            "startTime": cursor, "limit": 1000,
        }, timeout=30)
        resp.raise_for_status()
        batch = resp.json()
        if not batch:
            break
        rows.extend(batch)
        cursor = batch[-1][0] + TF_MS[timeframe]
        time.sleep(0.15)  # rate limit safety

    df = pd.DataFrame(rows, columns=COLUMNS)
    df = df[["open_time", "open", "high", "low", "close", "volume"]].astype(float)
    df["open_time"] = pd.to_datetime(df["open_time"], unit="ms", utc=True)
    df = df.set_index("open_time").sort_index()
    df = df[~df.index.duplicated(keep="first")]
    df.to_parquet(cache_file)
    return df
