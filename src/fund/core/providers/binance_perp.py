"""Datenerhebung: Binance USDT-Perpetuals — Preise und Funding fuer das breite
Krypto-Universum.

Warum Perps statt Spot: das ist, was auf einer Prop-Firma tatsaechlich handelbar
ist, es gibt sie fuer ~670 Coins statt fuer eine Handvoll, und das Funding ist
ein eigenes, nicht-preisbasiertes Signal.

## Breite ist hier der ganze Punkt

Das Informationsverhaeltnis eines Querschnittsfaktors skaliert mit sqrt(Anzahl
Assets). Mit 13 Coins (sqrt = 3.6) ist ein IC von 0.03 weder nachweisbar noch
handelbar. Mit 150 Coins (sqrt = 12) aendert sich das grundlegend.

## Survivorship

`exchangeInfo` listet nur HEUTE handelbare Perps. Delistete fehlen. Binance
liefert deren Klines zwar weiter, wenn man das Symbol kennt — eine Liste
historischer Symbole gibt es aber nicht frei. Die Verzerrung wird dokumentiert,
nicht behauptet, sie existiere nicht.
"""
from __future__ import annotations

import time

import pandas as pd
import requests

from src.config import CACHE_DIR
from src.fund.core.panel import Asset
from src.fund.core.provider import (Provider, ProviderError, ProviderSpec,
                                    register_provider)

FAPI = "https://fapi.binance.com"
KLINES = f"{FAPI}/fapi/v1/klines"
FUNDING = f"{FAPI}/fapi/v1/fundingRate"
EXINFO = f"{FAPI}/fapi/v1/exchangeInfo"
PERP_CACHE = CACHE_DIR / "perp"


def perp_universe(min_history_before: str = "2023-01-01") -> pd.DataFrame:
    """Aktive USDT-Perps mit Handelsbeginn."""
    r = requests.get(EXINFO, timeout=60)
    r.raise_for_status()
    rows = []
    for s in r.json()["symbols"]:
        if s.get("quoteAsset") != "USDT" or s.get("status") != "TRADING":
            continue
        rows.append({"symbol": s["symbol"], "base": s["baseAsset"].upper(),
                     "onboard": pd.to_datetime(s["onboardDate"], unit="ms", utc=True)})
    df = pd.DataFrame(rows).sort_values("onboard")
    df["old_enough"] = df["onboard"] < pd.Timestamp(min_history_before, tz="UTC")
    return df


def _klines(symbol: str, start_ms: int) -> pd.DataFrame:
    rows, cursor = [], start_ms
    end_ms = int(pd.Timestamp.now(tz="UTC").timestamp() * 1000)
    while cursor < end_ms:
        resp = requests.get(KLINES, params={"symbol": symbol, "interval": "1d",
                                            "startTime": cursor, "limit": 1500},
                            timeout=40)
        if resp.status_code != 200:
            break
        batch = resp.json()
        if not batch:
            break
        rows.extend(batch)
        cursor = batch[-1][0] + 86_400_000
        if len(batch) < 1500:
            break
        time.sleep(0.1)
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows).iloc[:, :6]
    df.columns = ["open_time", "open", "high", "low", "close", "volume"]
    df = df.astype(float)
    df["open_time"] = pd.to_datetime(df["open_time"], unit="ms", utc=True)
    return df.set_index("open_time").sort_index()


def _funding(symbol: str, start_ms: int) -> pd.Series:
    rows, cursor = [], start_ms
    end_ms = int(pd.Timestamp.now(tz="UTC").timestamp() * 1000)
    while cursor < end_ms:
        resp = requests.get(FUNDING, params={"symbol": symbol, "startTime": cursor,
                                             "limit": 1000}, timeout=40)
        if resp.status_code != 200:
            break
        batch = resp.json()
        if not batch:
            break
        rows.extend(batch)
        cursor = int(batch[-1]["fundingTime"]) + 1
        if len(batch) < 1000:
            break
        time.sleep(0.1)
    if not rows:
        return pd.Series(dtype=float)
    df = pd.DataFrame(rows)
    ts = pd.to_datetime(df["fundingTime"], unit="ms", utc=True)
    s = pd.Series(df["fundingRate"].astype(float).values, index=ts).sort_index()
    return s.resample("1D").sum()      # 3 Zahlungen taeglich -> Tagessumme


@register_provider
class BinancePerpProvider(Provider):
    spec = ProviderSpec(
        name="perp",
        provides=("close", "volume", "funding"),
        description="Binance USDT-Perpetuals: Tagesbars und Funding",
        requires_network=True,
    )

    def fetch(self, universe: list[Asset], start: str,
              built: dict[str, pd.DataFrame] | None = None
              ) -> dict[str, pd.DataFrame]:
        coins = [a for a in universe if a.asset_class == "crypto"]
        if not coins:
            raise ProviderError("keine Krypto-Assets im Universum")
        PERP_CACHE.mkdir(parents=True, exist_ok=True)
        start_ms = int(pd.Timestamp(start, tz="UTC").timestamp() * 1000)

        closes, vols, fund = {}, {}, {}
        for i, asset in enumerate(coins, 1):
            symbol = asset.ticker if asset.ticker.endswith("USDT") else f"{asset.ticker}USDT"
            cache = PERP_CACHE / f"{symbol}.parquet"
            if cache.exists():
                df = pd.read_parquet(cache)
            else:
                df = _klines(symbol, start_ms)
                if df.empty:
                    continue
                f = _funding(symbol, start_ms)
                df["funding"] = f.reindex(df.index).fillna(0.0)
                df.to_parquet(cache)
                if i % 25 == 0:
                    print(f"    ... {i}/{len(coins)} Perps geladen")
            if df.empty:
                continue
            closes[asset.asset_id] = df["close"]
            vols[asset.asset_id] = df["volume"]
            if "funding" in df:
                fund[asset.asset_id] = df["funding"]

        if not closes:
            raise ProviderError("keine Perp-Daten geladen")

        out = {}
        for name, d in (("close", closes), ("volume", vols), ("funding", fund)):
            if not d:
                continue
            frame = pd.DataFrame(d).sort_index()
            frame.index = frame.index.normalize()
            # Tagesschluss ist erst am Folgetag handelbar.
            frame.index = frame.index + pd.Timedelta(days=1)
            out[name] = frame
        return out
