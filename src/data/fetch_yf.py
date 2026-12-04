"""Nicht-Krypto-Daten via yfinance (Indizes, Forex, Rohstoffe), auf 8h resampled.

Eigener Cache (data/cache_yf/), damit der Krypto-Cache sauber bleibt. Format wie
fetch_ohlcv: UTC-Index, Spalten open/high/low/close/volume.
"""
import warnings
warnings.filterwarnings("ignore")

import pandas as pd
import yfinance as yf

from src.config import ROOT

CACHE = ROOT / "data" / "cache_yf"


def fetch_yf(ticker: str, tf: str = "8h", period: str = "720d",
             force: bool = False) -> pd.DataFrame:
    CACHE.mkdir(parents=True, exist_ok=True)
    safe = ticker.replace("^", "").replace("=", "_")
    cache_file = CACHE / f"{safe}_{tf}.parquet"
    if cache_file.exists() and not force:
        return pd.read_parquet(cache_file)

    raw = yf.download(ticker, period=period, interval="1h",
                      progress=False, auto_adjust=True)
    if raw.empty:
        raise ValueError(f"Keine Daten für {ticker}")
    # Spalten flachklopfen (yfinance liefert teils MultiIndex)
    if isinstance(raw.columns, pd.MultiIndex):
        raw.columns = raw.columns.get_level_values(0)
    raw = raw.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]]
    if raw.index.tz is None:
        raw.index = raw.index.tz_localize("UTC")
    else:
        raw.index = raw.index.tz_convert("UTC")

    rule = {"8h": "8h", "4h": "4h", "1d": "1d"}[tf]
    df = raw.resample(rule).agg({"open": "first", "high": "max", "low": "min",
                                 "close": "last", "volume": "sum"}).dropna()
    df.to_parquet(cache_file)
    return df
