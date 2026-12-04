"""Provider-Interface + Panel-Builder.

Ein Provider liefert Merkmale als breite Frames:

    {feature_name: DataFrame(index=knowledge_date, columns=asset_id)}

Der `knowledge_date`-Index ist die Kernpflicht jedes Providers: er muss den Tag
tragen, an dem der Wert oeffentlich war — NICHT den Tag, auf den er sich bezieht.
Woher der kommt, ist quellenspezifisch:

    SEC        `filed` (exakt)
    FRED       Beobachtungsdatum + Publikations-Lag aus config/fund_universe.yaml
    Preise     Bar-Datum + 1 Tag (entschieden am Schluss, ausgefuehrt am Folgetag)
    Derived    max() der Eingangs-Knowledge-Dates

Registry-Muster und Degradationsverhalten sind aus v1 uebernommen: Import =
Registrierung, Dependencies topologisch aufgeloest, eine ausgefallene Quelle
kippt nicht die Sitzung, sondern landet sichtbar in `degraded`.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from src.config import ROOT
from src.fund.core.panel import Asset, Panel

PANEL_CACHE = ROOT / "data" / "panel"


@dataclass(frozen=True)
class ProviderSpec:
    name: str
    provides: tuple[str, ...]
    description: str
    depends_on: tuple[str, ...] = ()
    requires_network: bool = False
    # False = Spalten sind KEINE asset_ids (z.B. FRED-Serien-IDs). Solche
    # Merkmale duerfen nicht auf das Asset-Universum gefiltert werden.
    asset_indexed: bool = True


class ProviderError(RuntimeError):
    """Provider kann nicht liefern. Der Builder markiert ihn als degraded."""


class Provider:
    spec: ProviderSpec

    def fetch(self, universe: list[Asset], start: str,
              built: dict[str, pd.DataFrame] | None = None
              ) -> dict[str, pd.DataFrame]:
        """Merkmale bauen. `built` = bereits gebaute Merkmale der Dependencies."""
        raise NotImplementedError

    # --- Hilfen fuer Subklassen ---------------------------------------------

    def cache_path(self, feature: str):
        d = PANEL_CACHE / self.spec.name
        d.mkdir(parents=True, exist_ok=True)
        return d / f"{feature}.parquet"

    def load_cache(self, feature: str, max_age_days: int = 1) -> pd.DataFrame | None:
        path = self.cache_path(feature)
        if not path.exists():
            return None
        df = pd.read_parquet(path)
        if df.empty:
            return None
        age = pd.Timestamp.now(tz="UTC").normalize() - df.index[-1]
        return None if age > pd.Timedelta(days=max_age_days) else df

    def save_cache(self, feature: str, df: pd.DataFrame) -> None:
        df.to_parquet(self.cache_path(feature))


PROVIDERS: dict[str, Provider] = {}


def register_provider(cls):
    inst = cls()
    if inst.spec.name in PROVIDERS:
        raise KeyError(f"Provider '{inst.spec.name}' doppelt registriert")
    PROVIDERS[inst.spec.name] = inst
    return cls


def get_provider(name: str) -> Provider:
    if name not in PROVIDERS:
        raise KeyError(f"Unbekannter Provider '{name}'. Registriert: {sorted(PROVIDERS)}")
    return PROVIDERS[name]


def resolve_order(names: list[str]) -> list[str]:
    order: list[str] = []
    visiting: set[str] = set()

    def visit(n: str, chain: tuple[str, ...] = ()) -> None:
        if n in order:
            return
        if n in visiting:
            raise ProviderError(f"Zyklus: {' -> '.join(chain + (n,))}")
        visiting.add(n)
        for dep in get_provider(n).spec.depends_on:
            visit(dep, chain + (n,))
        visiting.discard(n)
        order.append(n)

    for name in names:
        visit(name)
    return order


def normalize_knowledge_index(df: pd.DataFrame) -> pd.DataFrame:
    """Index auf tagesgenaue UTC-Zeitstempel bringen und sortieren.

    Ohne einheitliche Normalisierung schlagen die as_of-Vergleiche zwischen
    Providern subtil fehl (naive vs. tz-aware, Zeit-Komponente).
    """
    if df.empty:
        return df
    idx = pd.DatetimeIndex(df.index)
    idx = idx.tz_localize("UTC") if idx.tz is None else idx.tz_convert("UTC")
    df = df.copy()
    df.index = idx.normalize()
    df = df[~df.index.duplicated(keep="last")]
    return df.sort_index()


class PanelBuilder:
    """Baut Merkmale einmal auf und schneidet sie danach beliebig oft auf as_of.

    Der teure Teil (Netzabrufe, SEC-Parsing) passiert genau einmal; ein Backtest
    mit 200 Rebalance-Terminen ruft danach nur noch `.at(date)` auf.
    """

    def __init__(self, universe: list[Asset], start: str,
                 providers: list[str] | None = None):
        self.universe = universe
        self.start = start
        self.enabled = list(providers) if providers else sorted(PROVIDERS)
        self.features: dict[str, pd.DataFrame] = {}
        self.degraded: dict[str, str] = {}
        self._asset_indexed: dict[str, bool] = {}
        self._built = False

    def build(self, verbose: bool = True) -> "PanelBuilder":
        for name in resolve_order(self.enabled):
            provider = get_provider(name)
            try:
                out = provider.fetch(self.universe, self.start, self.features)
                if not out:
                    raise ProviderError("keine Merkmale geliefert")
                missing = [f for f in provider.spec.provides if f not in out]
                if missing:
                    raise ProviderError(f"Merkmale fehlen: {missing}")
            except Exception as exc:  # noqa: BLE001 - ein Provider kippt nicht den Bau
                self.degraded[name] = f"{type(exc).__name__}: {exc}"
                if verbose:
                    print(f"  ! {name}: {self.degraded[name]}")
                continue

            for feature, df in out.items():
                df = normalize_knowledge_index(df)
                self._asset_indexed[feature] = provider.spec.asset_indexed
                if feature in self.features:
                    # Gleicher Merkmalsname aus mehreren Providern (z.B. 'close'
                    # aus yfinance und Binance): spaltenweise zusammenfuehren.
                    self.features[feature] = self.features[feature].combine_first(df)
                else:
                    self.features[feature] = df
            if verbose:
                shapes = ", ".join(f"{f} {out[f].shape}" for f in provider.spec.provides
                                   if f in out)
                print(f"  + {name}: {shapes}")
        self._built = True
        return self

    def at(self, as_of: pd.Timestamp | str) -> Panel:
        if not self._built:
            raise ProviderError("build() zuerst aufrufen")
        ts = pd.Timestamp(as_of)
        ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
        assets = {a.asset_id: a for a in self.universe}

        # Der Parquet-Cache kann Spalten aus einem GROESSEREN Universum eines
        # frueheren Laufs enthalten. Ohne diesen Filter sehen Desks Assets, die
        # gar nicht Teil der Sitzung sind — und das Buch enthaelt Positionen,
        # die niemand angefordert hat.
        scoped = {}
        for name, df in self.features.items():
            if self._asset_indexed.get(name, True):
                keep = [c for c in df.columns if c in assets]
                scoped[name] = df[keep]
            else:
                scoped[name] = df
        return Panel(scoped, assets, ts, self.degraded)
