"""Carry-Desk: Ertrag beim Halten, ohne Preisbewegung.

Carry ist die klassische Multi-Asset-Praemie: Was verdiene ich, wenn sich der
Preis nicht bewegt? Je Assetklasse anders definiert:

  Anleihen   Roll-Down der Zinskurve — eine 10J-Anleihe rutscht mit der Zeit auf
             den 7J-Punkt; ist die Kurve steil, ist das ein Kursgewinn.
  Credit     Risikoaufschlag (OAS) als laufende Entschaedigung.
  Rohstoffe  Ueber die Terminkurve; hier nur naeherungsweise abgebildet.

Der Roll-Down wird aus der FRED-Kurve gerechnet und den Anleihe-ETFs ueber ihre
ungefaehre Duration zugeordnet.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.fund.desks.base import Desk, DeskContext, View, register_desk

# ETF -> (Laufzeitpunkt der Kurve, Duration in Jahren)
BOND_ETFS = {
    "ETF:SHY": ("DGS2", 1.9),
    "ETF:IEI": ("DGS5", 4.5),
    "ETF:IEF": ("DGS10", 7.5),
    "ETF:TLT": ("DGS30", 17.0),
    "ETF:BND": ("DGS7", 6.0),
    "ETF:TIP": ("DFII10", 7.0),
}
CURVE = [("DGS3MO", 0.25), ("DGS6MO", 0.5), ("DGS1", 1.0), ("DGS2", 2.0),
         ("DGS5", 5.0), ("DGS7", 7.0), ("DGS10", 10.0), ("DGS20", 20.0),
         ("DGS30", 30.0)]


@register_desk
class CarryDesk(Desk):
    name = "carry"
    mandate = "Roll-Down der Zinskurve und Credit-Aufschlag als laufender Ertrag."
    reference = "Koijen/Moskowitz/Pedersen/Vrugt 2018 (Carry)"
    uses = ("macro", "close")
    asset_classes = ("etf_bond",)
    horizon_days = 21
    min_assets = 4
    quantile = 0.34            # kleines Universum -> breitere Extreme

    def form_views(self, ctx: DeskContext) -> list[View]:
        panel = ctx.panel
        points = [(mat, panel.macro(sid)) for sid, mat in CURVE]
        points = [(m, y) for m, y in points if y is not None and np.isfinite(y)]
        if len(points) < 4:
            return []
        mats = np.array([m for m, _ in points])
        yields = np.array([y for _, y in points])

        hy = panel.macro("BAMLH0A0HYM2")
        ig = panel.macro("BAMLC0A0CM")

        scores: dict[str, float] = {}
        detail: dict[str, dict] = {}
        for asset_id, (sid, duration) in BOND_ETFS.items():
            if asset_id not in panel.assets:
                continue
            y = panel.macro(sid)
            if y is None or not np.isfinite(y):
                continue
            # Roll-Down: Rendite ein Jahr weiter unten auf der Kurve interpolieren.
            y_rolled = float(np.interp(max(duration - 1.0, 0.08), mats, yields))
            roll_gain = (y - y_rolled) * duration      # Kursgewinn in Prozentpunkten
            total_carry = y + roll_gain
            scores[asset_id] = total_carry
            detail[asset_id] = {"yield": round(y, 3), "duration": duration,
                                "roll_gain": round(roll_gain, 3),
                                "carry_total": round(total_carry, 3)}

        for asset_id, oas in (("ETF:HYG", hy), ("ETF:LQD", ig)):
            if asset_id in panel.assets and oas is not None and np.isfinite(oas):
                scores[asset_id] = float(oas)
                detail[asset_id] = {"oas": round(float(oas), 3)}

        if not scores:
            return []

        def thesis(aid, score, pct):
            d = detail.get(aid, {})
            if "oas" in d:
                return f"Credit-Aufschlag {d['oas']:.2f}%, Perzentil {pct:.0%}"
            return (f"Rendite {d.get('yield', 0):.2f}% + Roll-Down "
                    f"{d.get('roll_gain', 0):+.2f}pp = Carry {score:.2f}%, "
                    f"Perzentil {pct:.0%}")

        return self.rank_to_views(ctx, pd.Series(scores), thesis,
                                  lambda aid: detail.get(aid, {}))
