"""Abgeleitete Bewertungskennzahlen fuer Krypto-Token.

## Das Marktkapitalisierungs-Problem und seine Loesung

Die klassische Bewertungskennzahl waere TVL/Marktkapitalisierung. Historische
Marktkapitalisierungen gibt es aber nicht frei: CoinGecko verlangt seit Kurzem
einen Key, DefiLlama liefert nur den aktuellen Stand.

Ausweg: statt TVL/mcap wird TVL/Preis gebildet und **gegen die eigene Historie**
z-standardisiert. Die Umlaufmenge steckt als Faktor in TVL/Preis, aendert sich
aber langsam gegenueber dem 365-Tage-Fenster des Z-Scores und faellt dadurch
weitgehend heraus. Erst diese Z-Scores werden quer ueber die Coins verglichen.

Die Aussage lautet also nicht "Coin A ist billiger als Coin B", sondern
"Coin A ist relativ zu seiner eigenen Vergangenheit billiger als Coin B relativ
zu seiner". Fuer einen Querschnittsfaktor ist das die sauberere Frage — und sie
kommt ohne die fehlenden Daten aus.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.fund.core.panel import Asset
from src.fund.core.provider import (Provider, ProviderError, ProviderSpec,
                                    register_provider)

WINDOW = 365


def _z(df: pd.DataFrame, window: int = WINDOW) -> pd.DataFrame:
    mean = df.rolling(window, min_periods=120).mean()
    std = df.rolling(window, min_periods=120).std()
    return ((df - mean) / std.replace(0, np.nan)).replace([np.inf, -np.inf], np.nan)


@register_provider
class CryptoValueProvider(Provider):
    spec = ProviderSpec(
        name="crypto_value",
        provides=("tvl_per_price_z", "fees_per_price_z", "rev_per_price_z",
                  "tvl_growth_90", "fees_growth_90", "tvl_vs_price_90",
                  "fees_vs_price_90", "funding_z", "rev_margin"),
        description="Bewertungs- und Wachstumskennzahlen aus TVL, Gebuehren, Umsatz",
        depends_on=("perp", "defillama"),
    )

    def fetch(self, universe: list[Asset], start: str,
              built: dict[str, pd.DataFrame] | None = None
              ) -> dict[str, pd.DataFrame]:
        if not built or "close" not in built:
            raise ProviderError("'close' fehlt — perp-Provider ausgefallen?")
        close = built["close"]
        tvl = built.get("tvl", pd.DataFrame())
        fees = built.get("fees", pd.DataFrame())
        rev = built.get("revenue", pd.DataFrame())

        def align(df):
            if df is None or df.empty:
                return pd.DataFrame(index=close.index)
            cols = [c for c in df.columns if c in close.columns]
            return df[cols].reindex(close.index).ffill(limit=7)

        tvl, fees, rev = align(tvl), align(fees), align(rev)
        px = close.replace(0, np.nan)
        out: dict[str, pd.DataFrame] = {}

        # Bewertung: Fundamentalgroesse je Preiseinheit, gegen eigene Historie
        out["tvl_per_price_z"] = _z(tvl.div(px[tvl.columns], axis=0)) if len(tvl.columns) \
            else pd.DataFrame(index=close.index)
        # Gebuehren und Umsatz sind Tagesgroessen -> erst glaetten, dann skalieren
        fees_s = fees.rolling(30, min_periods=10).mean() if len(fees.columns) else fees
        rev_s = rev.rolling(30, min_periods=10).mean() if len(rev.columns) else rev
        out["fees_per_price_z"] = _z(fees_s.div(px[fees_s.columns], axis=0)) \
            if len(fees_s.columns) else pd.DataFrame(index=close.index)
        out["rev_per_price_z"] = _z(rev_s.div(px[rev_s.columns], axis=0)) \
            if len(rev_s.columns) else pd.DataFrame(index=close.index)

        # Wachstum der Fundamentalgroesse
        out["tvl_growth_90"] = tvl.pct_change(90) if len(tvl.columns) \
            else pd.DataFrame(index=close.index)
        out["fees_growth_90"] = fees_s.pct_change(90) if len(fees_s.columns) \
            else pd.DataFrame(index=close.index)

        # Divergenz: waechst das Protokoll schneller als sein Preis?
        px_g = px.pct_change(90)
        for name, src in (("tvl_vs_price_90", tvl), ("fees_vs_price_90", fees_s)):
            if len(src.columns):
                g = src.pct_change(90)
                out[name] = g.sub(px_g[g.columns], axis=0)
            else:
                out[name] = pd.DataFrame(index=close.index)

        # Marge: wieviel der Gebuehren bleibt beim Protokoll?
        if len(rev_s.columns) and len(fees_s.columns):
            common = [c for c in rev_s.columns if c in fees_s.columns]
            out["rev_margin"] = (rev_s[common] / fees_s[common].replace(0, np.nan)
                                 ).clip(0, 2)
        else:
            out["rev_margin"] = pd.DataFrame(index=close.index)

        # Funding als Positionierungsmass
        funding = built.get("funding")
        out["funding_z"] = (_z(funding.rolling(7, min_periods=3).mean(), 180)
                            if funding is not None and not funding.empty
                            else pd.DataFrame(index=close.index))

        for k, v in out.items():
            out[k] = v.replace([np.inf, -np.inf], np.nan)
        return out
