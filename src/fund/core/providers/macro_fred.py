"""Provider: Makrodaten von FRED (St. Louis Fed).

Zugriff ueber den CSV-Graph-Endpoint — der braucht KEINEN API-Key:

    https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS10

knowledge_date = Beobachtungsdatum + Publikations-Lag aus config/fund_universe.yaml.

**Bekannte Vereinfachung:** FRED liefert die AKTUELLE Fassung einer Reihe. BIP,
Beschaeftigung und Industrieproduktion werden nachtraeglich revidiert — der Wert,
den wir fuer Maerz 2010 sehen, ist nicht der, den ein Marktteilnehmer damals sah.
Exakt waeren ALFRED-Vintages (`fredgraph.csv?id=...&vintage_date=...`). Der
konservative Lag deckt den Veroeffentlichungszeitpunkt ab, nicht die Revision.

Fuer Zinsen, Spreads und VIX ist das unkritisch (werden nicht revidiert). Fuer
CPI, PAYEMS, INDPRO und GDPC1 ist es eine echte, dokumentierte Schwaeche.
Makro-Reihen sind deshalb ein eigenes Merkmal 'macro' mit Serien-IDs als Spalten
statt Asset-IDs — sie sind Kontext, keine handelbaren Positionen.
"""
from __future__ import annotations

import io

import pandas as pd
import requests

from src.fund.core.panel import Asset
from src.fund.core.provider import (Provider, ProviderError, ProviderSpec,
                                    register_provider)
from src.fund.universe import load_universe

FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv"


@register_provider
class FredProvider(Provider):
    spec = ProviderSpec(
        name="macro",
        provides=("macro",),
        description="Zinskurve, Spreads, Inflation, Liquiditaet, Stress (FRED, kein Key)",
        requires_network=True,
        asset_indexed=False,      # Spalten sind FRED-Serien-IDs, keine Assets
    )

    def fetch(self, universe: list[Asset], start: str,
              built: dict[str, pd.DataFrame] | None = None) -> dict[str, pd.DataFrame]:
        cached = self.load_cache("macro")
        if cached is not None:
            return {"macro": cached}

        series = load_universe().fred
        cols: dict[str, pd.Series] = {}
        failed: list[str] = []

        for sid, lag_days in series.items():
            try:
                resp = requests.get(FRED_CSV, params={"id": sid}, timeout=30)
                resp.raise_for_status()
                df = pd.read_csv(io.StringIO(resp.text))
                date_col, val_col = df.columns[0], df.columns[1]
                s = pd.Series(pd.to_numeric(df[val_col], errors="coerce").values,
                              index=pd.to_datetime(df[date_col], utc=True)).dropna()
                # Der PIT-Schritt: Beobachtung wird erst nach dem Lag bekannt.
                s.index = s.index + pd.Timedelta(days=int(lag_days))
                cols[sid] = s
            except Exception:  # noqa: BLE001 - einzelne Reihe darf nicht alles kippen
                failed.append(sid)

        if not cols:
            raise ProviderError(f"keine FRED-Reihe abrufbar (versucht: {len(series)})")
        if failed:
            print(f"    ! FRED nicht abrufbar: {', '.join(failed)}")

        out = pd.DataFrame(cols).sort_index()
        out = out.loc[out.index >= pd.Timestamp(start, tz="UTC")]
        self.save_cache("macro", out)
        return {"macro": out}
