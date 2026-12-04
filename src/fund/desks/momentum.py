"""Momentum-Desk: 12-1-Querschnittsmomentum ueber alle Assetklassen.

Bewusst als EIGENES Desk gefuehrt und separat messbar — Momentum ist die
robusteste dokumentierte Praemie, und wenn am Ende nur Momentum wirkt, soll das
sichtbar sein und nicht in einem Mischsignal verschwinden.

Kein Chart-Muster: es wird nichts interpretiert, nur die Rendite der letzten
zwoelf Monate ohne den juengsten (kurzfristige Umkehr) im Querschnitt gerankt.
"""
from __future__ import annotations

from src.fund.desks.base import Desk, DeskContext, View, register_desk


@register_desk
class MomentumDesk(Desk):
    name = "momentum"
    mandate = "12-1-Momentum im Querschnitt, alle Assetklassen."
    reference = "Jegadeesh/Titman 1993; Asness/Moskowitz/Pedersen 2013 (Value and Momentum Everywhere)"
    uses = ("mom_12_1", "vol_60d")
    horizon_days = 21

    def form_views(self, ctx: DeskContext) -> list[View]:
        xs = ctx.panel.cross_section(["mom_12_1", "vol_60d"])
        if xs.empty:
            return []
        xs = xs.dropna(subset=["mom_12_1"])

        # Risikoadjustiert ranken: 40% Rendite bei 15% Vol ist ein staerkeres
        # Signal als 40% bei 60% Vol. Ohne das dominieren die Krypto-Assets
        # jedes Ranking allein durch ihre Volatilitaet.
        vol = xs["vol_60d"].clip(lower=0.05)
        scores = xs["mom_12_1"] / vol

        def thesis(aid, score, pct):
            m = xs.loc[aid, "mom_12_1"]
            v = xs.loc[aid, "vol_60d"]
            return (f"12-1-Momentum {m:+.1%} bei {v:.0%} Vol "
                    f"-> risikoadjustiert {score:+.2f}, Perzentil {pct:.0%}")

        return self.rank_to_views(ctx, scores, thesis, lambda aid: {
            "mom_12_1": round(float(xs.loc[aid, "mom_12_1"]), 4),
            "vol_60d": round(float(xs.loc[aid, "vol_60d"]), 4)})
