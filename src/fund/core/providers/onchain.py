"""Datenerhebung: On-Chain-Metriken von Coin Metrics (Community API, kein Key).

Sammelt ALLES, was je Coin frei und in Tagesfrequenz verfuegbar ist — nicht nur
eine vorausgewaehlte Handvoll. Die Auswahl trifft danach die Analyse, nicht der
Sammler. Das ist der Punkt: ein Sammler, der schon filtert, verbaut der Analyse
die Chance, etwas Unerwartetes zu finden.

Die Abdeckung ist ungleichmaessig — BTC und ETH haben 31 freie Tagesmetriken,
kleinere Coins 22 bis 26. Das Panel traegt die Luecken als NaN; Desks sehen ueber
`cross_section(dropna=True)` nur die Coins, fuer die ihre Merkmale existieren.

knowledge_date = Beobachtungstag + 1 Tag. Coin Metrics finalisiert Tagesdaten
nach UTC-Mitternacht; wer den Wert des Tages D schon am Tag D nutzt, handelt mit
Daten, die es noch nicht gab.
"""
from __future__ import annotations

import time

import pandas as pd
import requests

from src.fund.core.panel import Asset
from src.fund.core.provider import (Provider, ProviderError, ProviderSpec,
                                    register_provider)

BASE = "https://community-api.coinmetrics.io/v4"
CATALOG = f"{BASE}/catalog-v2/asset-metrics"
SERIES = f"{BASE}/timeseries/asset-metrics"

# Reine Metadaten und Referenzkurse — keine Information ueber das Netzwerk.
SKIP = {"AssetCompletionTime", "AssetEODCompletionTime", "ReferenceRate",
        "ReferenceRateEUR", "ReferenceRateUSD", "PriceBTC"}

# Diese Merkmale liefert bereits der Preis-Provider; doppelt fuehrt zu
# Namenskollisionen im Panel.
RENAME = {"PriceUSD": "cm_price", "volume_reported_spot_usd_1d": "cm_volume_usd"}


def free_metrics(asset: str) -> list[str]:
    """Alle frei verfuegbaren Tagesmetriken eines Coins."""
    r = requests.get(CATALOG, params={"assets": asset, "page_size": 10000}, timeout=60)
    r.raise_for_status()
    data = r.json().get("data", [])
    if not data:
        return []
    out = []
    for m in data[0].get("metrics", []):
        name = m["metric"]
        if name in SKIP:
            continue
        for f in m.get("frequencies", []):
            if f.get("frequency") == "1d" and f.get("community"):
                out.append(name)
                break
    return sorted(out)


@register_provider
class OnchainProvider(Provider):
    spec = ProviderSpec(
        name="onchain",
        provides=(),          # dynamisch — wird nach dem Katalog-Abruf gesetzt
        description="Coin Metrics Community: alle freien On-Chain-Tagesmetriken",
        requires_network=True,
    )

    def fetch(self, universe: list[Asset], start: str,
              built: dict[str, pd.DataFrame] | None = None
              ) -> dict[str, pd.DataFrame]:
        coins = [a for a in universe if a.asset_class == "crypto"]
        if not coins:
            raise ProviderError("keine Krypto-Assets im Universum")

        # ticker "BTC-USD" / "BTC" -> Coin-Metrics-Symbol "btc"
        sym = {a.asset_id: a.ticker.split("-")[0].lower() for a in coins}

        collected: dict[str, dict[str, pd.Series]] = {}
        for asset in coins:
            cm = sym[asset.asset_id]
            cached = self.load_cache(f"raw_{cm}", max_age_days=2)
            if cached is not None:
                frame = cached
            else:
                metrics = free_metrics(cm)
                if not metrics:
                    print(f"    ! {cm}: keine freien Metriken")
                    continue
                rows, next_page = [], None
                while True:
                    params = {"assets": cm, "metrics": ",".join(metrics),
                              "frequency": "1d", "start_time": start,
                              "page_size": 10000}
                    if next_page:
                        params = {"next_page_token": next_page}
                    resp = requests.get(SERIES, params=params, timeout=90)
                    if resp.status_code != 200:
                        break
                    js = resp.json()
                    rows.extend(js.get("data", []))
                    next_page = js.get("next_page_token")
                    if not next_page:
                        break
                    time.sleep(0.2)
                if not rows:
                    continue
                frame = pd.DataFrame(rows)
                frame["time"] = pd.to_datetime(frame["time"], utc=True).dt.normalize()
                frame = frame.drop(columns=["asset"]).set_index("time").sort_index()
                frame = frame.apply(pd.to_numeric, errors="coerce")
                self.save_cache(f"raw_{cm}", frame)
                print(f"    + {cm}: {frame.shape[1]} Metriken, {len(frame)} Tage")

            for metric in frame.columns:
                name = RENAME.get(metric, metric)
                collected.setdefault(name, {})[asset.asset_id] = frame[metric].dropna()

        if not collected:
            raise ProviderError("Coin Metrics lieferte keine Daten")

        out: dict[str, pd.DataFrame] = {}
        for name, series_map in collected.items():
            df = pd.DataFrame(series_map).sort_index()
            # Der PIT-Schritt: Tageswert ist erst am Folgetag bekannt.
            df.index = df.index + pd.Timedelta(days=1)
            out[name] = df

        # provides ist erst jetzt bekannt — Spec nachziehen, damit der Builder
        # die Vollstaendigkeitspruefung nicht gegen ein leeres Tupel faehrt.
        type(self).spec = ProviderSpec(
            name=self.spec.name, provides=tuple(sorted(out)),
            description=self.spec.description,
            depends_on=self.spec.depends_on,
            requires_network=True)
        return out
