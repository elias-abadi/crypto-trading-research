"""Provider: Tagespreise fuer ETFs, Aktien und Krypto via yfinance.

knowledge_date = Bar-Datum + 1 Tag. Begruendung: entschieden wird auf dem
Schlusskurs von Tag t, ausgefuehrt fruehestens am Folgetag. Wer den Schluss von
Tag t schon am Tag t als handelbar behandelt, nimmt die Bewegung dieses Tages
kostenlos mit.
"""
from __future__ import annotations

import warnings

import pandas as pd

warnings.filterwarnings("ignore")

from src.fund.core.panel import Asset  # noqa: E402
from src.fund.core.provider import (Provider, ProviderError, ProviderSpec,  # noqa: E402
                                    register_provider)

BATCH = 200          # yfinance vertraegt grosse Batches, aber nicht unbegrenzt
MAX_STALE_DAYS = 5   # Feiertage ueberbruecken, delistete Namen aber nicht ewig halten


@register_provider
class YfPriceProvider(Provider):
    spec = ProviderSpec(
        name="prices",
        provides=("close", "volume"),
        description="Adjustierte Tagesschlusskurse und Volumen (yfinance)",
        requires_network=True,
    )

    @staticmethod
    def _to_business_grid(df: pd.DataFrame) -> pd.DataFrame:
        """Gemeinsames Handelstags-Raster + Ausfuehrungs-Lag von EINEM Handelstag.

        Krypto handelt 7 Tage die Woche, ETFs 5. Ohne gemeinsames Raster sind
        ETF-Spalten am Wochenende NaN — und jede zeilenbasierte Rueckschau
        (`iloc[-253]`, `shift(252)`) trifft in ~2 von 7 Faellen ein Wochenende und
        verliert dort saemtliche ETFs. Genau daran ist die Trendfolge 2022
        gescheitert: sie war in der Haelfte der Monate nur in Krypto investiert.

        Auf dem Handelstags-Raster gilt ausserdem wieder 21 Zeilen = 1 Monat und
        252 Zeilen = 1 Jahr, fuer alle Assetklassen gleich.

        Der Lag ist ein HANDELSTAG statt eines Kalendertags: der Freitagsschluss
        ist am Montag handelbar, nicht am Samstag. Krypto-Wochenendbewegungen
        stecken im Montagskurs.
        """
        if df.empty:
            return df
        idx = pd.DatetimeIndex(df.index)
        idx = idx.tz_localize("UTC") if idx.tz is None else idx.tz_convert("UTC")
        df = df.copy()
        df.index = idx.normalize()
        df = df[~df.index.duplicated(keep="last")].sort_index()

        grid = pd.bdate_range(df.index.min(), df.index.max(), tz="UTC")
        df = df.reindex(grid).ffill(limit=MAX_STALE_DAYS)
        df.index = df.index + pd.tseries.offsets.BusinessDay(1)
        return df.dropna(how="all")

    def fetch(self, universe: list[Asset], start: str,
              built: dict[str, pd.DataFrame] | None = None) -> dict[str, pd.DataFrame]:
        import yfinance as yf

        assets = [a for a in universe if a.asset_class != "macro"]
        if not assets:
            raise ProviderError("keine handelbaren Assets im Universum")

        cached_close = self.load_cache("close")
        cached_vol = self.load_cache("volume")
        if cached_close is not None and cached_vol is not None:
            known = set(cached_close.columns)
            if all(a.asset_id in known for a in assets):
                return {"close": cached_close, "volume": cached_vol}

        by_ticker = {a.ticker: a.asset_id for a in assets}
        tickers = sorted(by_ticker)

        closes, volumes = [], []
        for i in range(0, len(tickers), BATCH):
            chunk = tickers[i:i + BATCH]
            raw = yf.download(chunk, start=start, interval="1d", progress=False,
                              auto_adjust=True, group_by="column", threads=True)
            if raw is None or raw.empty:
                continue
            if isinstance(raw.columns, pd.MultiIndex):
                close = raw["Close"]
                vol = raw["Volume"]
            else:  # yfinance flacht bei genau einem Ticker ab
                close = raw[["Close"]].rename(columns={"Close": chunk[0]})
                vol = raw[["Volume"]].rename(columns={"Volume": chunk[0]})
            closes.append(close)
            volumes.append(vol)

        if not closes:
            raise ProviderError("yfinance lieferte keine Daten")

        close = pd.concat(closes, axis=1)
        volume = pd.concat(volumes, axis=1)
        close = close.rename(columns=by_ticker)
        volume = volume.rename(columns=by_ticker)
        close = close.loc[:, ~close.columns.duplicated()]
        volume = volume.loc[:, ~volume.columns.duplicated()]

        close = self._to_business_grid(close)
        volume = self._to_business_grid(volume).reindex(close.index)
        self.save_cache("close", close)
        self.save_cache("volume", volume)
        return {"close": close, "volume": volume}
