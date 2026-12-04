"""Datenerhebung: DefiLlama — echte Fundamentaldaten fuer Krypto.

## Warum das die interessanteste Quelle im Projekt ist

Bei Aktien gibt es Umsatz, Gewinn und Buchwert; daraus werden Bewertungs-
kennzahlen. Fuer Krypto galt lange, dass es so etwas nicht gibt. DefiLlama
liefert es aber:

    TVL             im Protokoll hinterlegtes Kapital   ~ Bilanzsumme
    Gebuehren       was Nutzer zahlen                   ~ Umsatz
    Umsatz/Revenue  was beim Protokoll haengenbleibt    ~ Gewinn

Damit werden Verhaeltnisse rechenbar, die es sonst nur bei Aktien gibt:

    tvl_to_mcap      Kapital je Bewertungseinheit   ~ Kurs-Buchwert
    fees_to_mcap     Gebuehren je Bewertungseinheit ~ Gewinnrendite
    rev_to_mcap      Umsatz je Bewertungseinheit

Und anders als bei US-Aktien gibt es hier kein Survivorship-Problem in den
Fundamentaldaten selbst: DefiLlama behaelt tote Protokolle im Datensatz.

## Point-in-Time

DefiLlama stellt TVL taeglich fest. knowledge_date = Beobachtungstag + 1.
Achtung, bekannte Schwaeche: DefiLlama korrigiert historische TVL-Werte
gelegentlich rueckwirkend (neue Adressen, korrigierte Preise). Ein echtes
Vintage-Archiv gibt es nicht. Das ist dieselbe Klasse von Problem wie
FRED-Revisionen und wird dokumentiert, nicht wegdefiniert.
"""
from __future__ import annotations

import time

import pandas as pd
import requests

from src.fund.core.panel import Asset
from src.fund.core.provider import (Provider, ProviderError, ProviderSpec,
                                    register_provider)

LLAMA = "https://api.llama.fi"


def protocol_map() -> dict[str, dict]:
    """Token-Symbol -> groesstes Protokoll mit diesem Token."""
    r = requests.get(f"{LLAMA}/protocols", timeout=60)
    r.raise_for_status()
    out: dict[str, dict] = {}
    for p in r.json():
        sym = (p.get("symbol") or "").upper().lstrip("$")
        if not sym or sym in ("-", "NONE") or not p.get("tvl"):
            continue
        if sym not in out or (p.get("tvl") or 0) > (out[sym].get("tvl") or 0):
            out[sym] = p
    return out


def _series_from_chart(chart, value_key=None) -> pd.Series:
    if not chart:
        return pd.Series(dtype=float)
    recs = []
    for row in chart:
        if isinstance(row, dict):
            ts, val = row.get("date"), row.get(value_key or "totalLiquidityUSD")
        else:
            ts, val = row[0], row[1]
        if ts is None or val is None:
            continue
        recs.append((pd.to_datetime(int(ts), unit="s", utc=True), float(val)))
    if not recs:
        return pd.Series(dtype=float)
    s = pd.Series(dict(sorted(recs)))
    return s[~s.index.duplicated(keep="last")]


@register_provider
class DefiLlamaProvider(Provider):
    spec = ProviderSpec(
        name="defillama",
        provides=("tvl", "fees", "revenue"),
        description="DefiLlama: TVL, Gebuehren und Umsatz je Protokoll-Token",
        requires_network=True,
    )

    def fetch(self, universe: list[Asset], start: str,
              built: dict[str, pd.DataFrame] | None = None
              ) -> dict[str, pd.DataFrame]:
        coins = [a for a in universe if a.asset_class == "crypto"]
        if not coins:
            raise ProviderError("keine Krypto-Assets im Universum")

        cached = {f: self.load_cache(f, max_age_days=3) for f in self.spec.provides}
        if all(v is not None for v in cached.values()):
            known = set(cached["tvl"].columns)
            if all(a.asset_id in known for a in coins):
                return cached

        pmap = protocol_map()
        tvl, fees, rev = {}, {}, {}
        hits = 0
        for i, asset in enumerate(coins, 1):
            base = asset.ticker.replace("USDT", "").replace("-USD", "").upper()
            proto = pmap.get(base)
            if not proto:
                continue
            slug = proto.get("slug")
            if not slug:
                continue
            hits += 1
            try:
                r = requests.get(f"{LLAMA}/protocol/{slug}", timeout=45)
                if r.status_code == 200:
                    s = _series_from_chart(r.json().get("tvl", []))
                    if len(s) > 100:
                        tvl[asset.asset_id] = s
                time.sleep(0.15)
            except Exception:  # noqa: BLE001
                pass
            for kind, target in (("dailyFees", fees), ("dailyRevenue", rev)):
                try:
                    r = requests.get(f"{LLAMA}/summary/fees/{slug}",
                                     params={"dataType": kind}, timeout=45)
                    if r.status_code == 200:
                        s = _series_from_chart(r.json().get("totalDataChart", []))
                        if len(s) > 100:
                            target[asset.asset_id] = s
                    time.sleep(0.15)
                except Exception:  # noqa: BLE001
                    pass
            if i % 20 == 0:
                print(f"    ... {i}/{len(coins)} Coins, {hits} mit Protokoll, "
                      f"TVL {len(tvl)} / Fees {len(fees)} / Rev {len(rev)}")

        if not tvl:
            raise ProviderError("keine TVL-Daten geladen")

        out = {}
        for name, d in (("tvl", tvl), ("fees", fees), ("revenue", rev)):
            if not d:
                out[name] = pd.DataFrame()
                continue
            frame = pd.DataFrame(d).sort_index()
            frame.index = frame.index.normalize() + pd.Timedelta(days=1)
            out[name] = frame
            self.save_cache(name, frame)
        return out
