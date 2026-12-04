"""Panel-Fundament: (Datum x Asset) x Merkmale mit echter Point-in-Time-Disziplin.

## Warum nicht wie v1

v1 schnitt Daten pro Bar auf `as_of`. Das genuegt fuer OHLCV, versagt aber bei
Fundamentaldaten: ein Quartalsbericht mit Periodenende 2026-03-28 war erst ab
2026-05-01 oeffentlich. Wer ihn dem 28.03. zuordnet, hat 34 Tage Lookahead und
merkt es nie.

## Der Mechanismus

Jedes Merkmal liegt als **breiter Frame** vor:

    index   = knowledge_date  (Tag, an dem der Wert oeffentlich war)
    columns = asset_id
    values  = Wert

Der PIT-Lesevorgang ist damit eine Zeile:

    frame.loc[:as_of].ffill().iloc[-1]

`ffill` liefert "letzter bekannter Wert" — genau die Semantik von Fundamentaldaten,
die zwischen zwei Berichten konstant bleiben. Was nach `as_of` eingereicht wurde,
existiert im geschnittenen Frame schlicht nicht.

Der Schnitt passiert EINMAL beim Bau des Panels, nicht in den Desks — dieselbe
Garantie wie der zentrale as_of-Schnitt in v1, nur pro Datenpunkt statt pro Bar.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

import numpy as np
import pandas as pd


def last_valid_row(df: pd.DataFrame) -> pd.Series:
    """Letzter Nicht-NaN-Wert je Spalte — vektorisiert.

    `df.ffill().iloc[-1]` waere das Naheliegende, fuellt aber den kompletten
    Frame nur um die letzte Zeile zu lesen. Bei 1000 Assets x 5000 Zeilen x 20
    Merkmalen x 150 Terminen ist das der Unterschied zwischen Minuten und Stunden.
    """
    if df.empty:
        return pd.Series(dtype=float)
    arr = df.to_numpy(dtype=float, copy=False)
    mask = ~np.isnan(arr)
    any_valid = mask.any(axis=0)
    # Letzter True-Index je Spalte: von hinten den ersten Treffer suchen.
    last_idx = mask.shape[0] - 1 - np.argmax(mask[::-1], axis=0)
    vals = np.full(arr.shape[1], np.nan)
    cols = np.flatnonzero(any_valid)
    vals[cols] = arr[last_idx[cols], cols]
    return pd.Series(vals, index=df.columns)


@dataclass(frozen=True)
class Asset:
    asset_id: str                 # "ETF:SPY", "EQ:AAPL", "CRYPTO:BTC"
    ticker: str                   # wie die Datenquelle es nennt
    asset_class: str              # etf_equity | etf_bond | ... | equity | crypto
    name: str = ""
    currency: str = "USD"
    sector: str | None = None
    cik: str | None = None        # SEC-Verknuepfung, nur bei Einzelaktien
    active_from: str | None = None
    active_to: str | None = None  # gesetzt = delisted (Survivorship-Behandlung)

    @property
    def tradeable(self) -> bool:
        return self.asset_class != "macro"


def make_asset_id(asset_class: str, ticker: str) -> str:
    prefix = {"equity": "EQ", "crypto": "CRYPTO", "macro": "MACRO"}.get(
        asset_class, "ETF")
    return f"{prefix}:{ticker}"


class Panel:
    """Ein auf `as_of` geschnittenes Panel. Unveraenderlich nach dem Bau.

    Merkmale liegen als breite Frames vor (index=knowledge_date, columns=asset_id).
    Alle Frames sind bereits auf `as_of` geschnitten — es gibt keinen Weg, aus
    einem Panel Daten zu lesen, die zum Stichtag nicht bekannt waren.
    """

    def __init__(self, features: dict[str, pd.DataFrame], assets: dict[str, Asset],
                 as_of: pd.Timestamp, degraded: dict[str, str] | None = None):
        self.as_of = as_of
        self.assets = assets
        self.degraded = degraded or {}
        # Defensiv nachschneiden: ein Provider koennte es versaeumt haben.
        # Positionsschnitt statt Boolean-Maske — der Index ist sortiert, damit
        # ist searchsorted O(log n) und iloc teilt sich die Bloecke, statt
        # 100 Mio. Zellen zu kopieren.
        self._features = {}
        for name, df in features.items():
            pos = int(df.index.searchsorted(as_of, side="right"))
            self._features[name] = df.iloc[:pos]
        self._xs_cache: dict[str, pd.Series] = {}

    # --- Lesezugriffe --------------------------------------------------------

    def cross_section(self, features: list[str] | None = None,
                      asset_class: str | list[str] | None = None,
                      dropna: bool = False) -> pd.DataFrame:
        """Querschnitt zum Stichtag: index=asset_id, columns=Merkmale.

        Das ist die Hauptsicht fuer Faktor-Desks: alle Assets, ein Zeitpunkt.
        """
        names = features or sorted(self._features)
        cols = {}
        for name in names:
            if name not in self._xs_cache:
                df = self._features.get(name)
                if df is None or df.empty:
                    continue
                # Mehrere Desks fragen dieselben Merkmale ab -> einmal rechnen.
                self._xs_cache[name] = last_valid_row(df)
            cols[name] = self._xs_cache[name]
        if not cols:
            return pd.DataFrame()
        out = pd.DataFrame(cols)

        if asset_class:
            wanted = {asset_class} if isinstance(asset_class, str) else set(asset_class)
            keep = [a for a in out.index
                    if a in self.assets and self.assets[a].asset_class in wanted]
            out = out.loc[keep]
        return out.dropna(how="any") if dropna else out

    def history(self, feature: str, lookback: int | None = None,
                asset_class: str | list[str] | None = None) -> pd.DataFrame:
        """Zeitreihe eines Merkmals: index=Datum, columns=asset_id.

        Fuer Desks, die Historie brauchen (Momentum, Vol, Beta). Der Frame endet
        bei `as_of` — Historie ist erlaubt, Zukunft nicht.
        """
        df = self._features.get(feature)
        if df is None:
            return pd.DataFrame()
        if asset_class:
            wanted = {asset_class} if isinstance(asset_class, str) else set(asset_class)
            keep = [c for c in df.columns
                    if c in self.assets and self.assets[c].asset_class in wanted]
            df = df[keep]
        return df.tail(lookback) if lookback else df

    def series(self, feature: str, asset_id: str) -> pd.Series:
        df = self._features.get(feature)
        if df is None or asset_id not in df.columns:
            return pd.Series(dtype=float)
        return df[asset_id].dropna()

    def macro(self, series_id: str) -> float | None:
        """Letzter bekannter Wert einer Makro-Reihe (Skalar, kein Asset)."""
        df = self._features.get("macro")
        if df is None or series_id not in df.columns:
            return None
        s = df[series_id].dropna()
        return float(s.iloc[-1]) if len(s) else None

    def macro_history(self, series_id: str, lookback: int | None = None) -> pd.Series:
        df = self._features.get("macro")
        if df is None or series_id not in df.columns:
            return pd.Series(dtype=float)
        s = df[series_id].dropna()
        return s.tail(lookback) if lookback else s

    # --- Metadaten -----------------------------------------------------------

    @property
    def feature_names(self) -> list[str]:
        return sorted(self._features)

    def has(self, *features: str) -> bool:
        return all(f in self._features and not self._features[f].empty
                   for f in features)

    def universe(self, asset_class: str | list[str] | None = None) -> list[str]:
        if asset_class is None:
            return sorted(self.assets)
        wanted = {asset_class} if isinstance(asset_class, str) else set(asset_class)
        return sorted(a for a, meta in self.assets.items()
                      if meta.asset_class in wanted)

    def stats(self) -> pd.DataFrame:
        rows = []
        for name, df in sorted(self._features.items()):
            last = df.ffill().iloc[-1] if len(df) else pd.Series(dtype=float)
            rows.append({
                "feature": name,
                "rows": len(df),
                "assets": df.shape[1],
                "coverage": round(float(last.notna().mean()), 3) if len(last) else 0.0,
                "first": str(df.index[0].date()) if len(df) else "-",
                "last": str(df.index[-1].date()) if len(df) else "-",
            })
        return pd.DataFrame(rows)

    def manifest(self) -> dict:
        parts = []
        for name, df in sorted(self._features.items()):
            parts.append({
                "feature": name, "rows": int(len(df)), "assets": int(df.shape[1]),
                "last": str(df.index[-1]) if len(df) else None,
            })
        blob = json.dumps(parts, sort_keys=True)
        return {
            "as_of": str(self.as_of),
            "n_assets": len(self.assets),
            "features": parts,
            "degraded": dict(self.degraded),
            "hash": hashlib.sha256(blob.encode()).hexdigest()[:16],
        }
