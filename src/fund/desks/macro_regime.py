"""Makro-Regime-Desk: Wachstums-/Inflations-Quadrant -> Assetklassen-Neigung.

Die klassische Vier-Quadranten-Logik: je nachdem, ob Wachstum und Inflation ueber
oder unter Erwartung liegen, gewinnen andere Assetklassen.

    Wachstum hoch / Inflation niedrig  ->  Aktien
    Wachstum hoch / Inflation hoch     ->  Rohstoffe
    Wachstum niedrig / Inflation niedrig -> Anleihen
    Wachstum niedrig / Inflation hoch  ->  inflationsindexiert, Gold (Stagflation)

Als DIRECTIONAL-Desk gefuehrt, nicht als Overlay: es hat eine echte Meinung
darueber, welche Klasse jetzt vorne liegt.

Wachstums- und Inflationsimpuls kommen als Veraenderungsrate gegenueber dem
Vorjahr — Niveaus sind fuer Regime-Aussagen unbrauchbar, weil sie ueber Jahrzehnte
driften.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.fund.desks.base import Desk, DeskContext, View, register_desk

# Assetklasse -> Neigung je Quadrant (growth_up, inflation_up)
TILTS = {
    (True, False):  {"etf_equity": 1.0, "etf_bond": -0.3, "etf_commodity": 0.2, "crypto": 0.6},
    (True, True):   {"etf_equity": 0.2, "etf_bond": -1.0, "etf_commodity": 1.0, "crypto": 0.3},
    (False, False): {"etf_equity": -0.6, "etf_bond": 1.0, "etf_commodity": -0.5, "crypto": -0.4},
    (False, True):  {"etf_equity": -1.0, "etf_bond": -0.4, "etf_commodity": 0.8, "crypto": -0.2},
}
QUADRANT_NAME = {
    (True, False): "Wachstum hoch / Inflation faellt (Goldilocks)",
    (True, True): "Wachstum hoch / Inflation steigt (Ueberhitzung)",
    (False, False): "Wachstum schwach / Inflation faellt (Disinflation)",
    (False, True): "Wachstum schwach / Inflation steigt (Stagflation)",
}


@register_desk
class MacroRegimeDesk(Desk):
    name = "macro_regime"
    mandate = "Wachstums-/Inflations-Quadrant bestimmt die Assetklassen-Neigung."
    reference = "Dalio: All Weather / Economic Machine; Ilmanen 2011 (Expected Returns)"
    uses = ("macro",)
    horizon_days = 42
    min_assets = 4

    @staticmethod
    def _yoy_impulse(series: pd.Series, months: int = 12) -> float | None:
        """Veraenderung der Jahresrate gegenueber dem Stand vor 3 Monaten.

        Zwei Ableitungen: erst Jahresrate (entfernt Niveau-Drift), dann deren
        Veraenderung (der Impuls). Maerkte reagieren auf die zweite Ableitung.
        """
        s = series.dropna()
        if len(s) < 30:
            return None
        yoy = s.pct_change(periods=min(months, len(s) - 1))
        recent = yoy.dropna()
        if len(recent) < 4:
            return None
        return float(recent.iloc[-1] - recent.iloc[max(-4, -len(recent))])

    def form_views(self, ctx: DeskContext) -> list[View]:
        panel = ctx.panel
        payems = panel.macro_history("PAYEMS")
        indpro = panel.macro_history("INDPRO")
        cpi = panel.macro_history("CPIAUCSL")
        claims = panel.macro_history("ICSA")

        growth_parts = [x for x in (self._yoy_impulse(payems),
                                    self._yoy_impulse(indpro)) if x is not None]
        # Erstantraege sind ein Gegenindikator: steigende Antraege = schwaches Wachstum
        c = self._yoy_impulse(claims)
        if c is not None:
            growth_parts.append(-c)
        infl = self._yoy_impulse(cpi)

        if not growth_parts or infl is None:
            return []

        growth = float(np.mean(growth_parts))
        growth_up, inflation_up = growth > 0, infl > 0
        tilts = TILTS[(growth_up, inflation_up)]
        quadrant = QUADRANT_NAME[(growth_up, inflation_up)]

        # Ueberzeugung aus der Deutlichkeit des Signals, hart gedeckelt: Makro-Calls
        # auf zwei verrauschten Ableitungen verdienen keine volle Position.
        clarity = min(abs(growth) * 40 + abs(infl) * 40, 1.0)
        base_conviction = 0.25 + 0.45 * clarity

        views: list[View] = []
        for asset_id, meta in panel.assets.items():
            tilt = tilts.get(meta.asset_class)
            if tilt is None or abs(tilt) < 0.15:
                continue
            views.append(View(
                desk=self.name, symbol=asset_id,
                direction=float(np.sign(tilt)),
                conviction=float(base_conviction * abs(tilt)),
                horizon_bars=self.horizon_days,
                thesis=f"{quadrant} -> {meta.asset_class} {tilt:+.1f}",
                evidence={"quadrant": quadrant,
                          "growth_impulse": round(growth, 5),
                          "inflation_impulse": round(infl, 5),
                          "tilt": tilt, "clarity": round(clarity, 3)},
                sources=self.uses))
        return views
