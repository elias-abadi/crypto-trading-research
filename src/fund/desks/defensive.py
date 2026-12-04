"""Defensive-Desk: Betting Against Beta / Low Volatility.

Empirisch verdienen Assets mit niedrigem Beta risikoadjustiert mehr als solche mit
hohem — erklaert ueber Hebelbeschraenkungen: wer nicht hebeln darf, kauft
stattdessen risikoreiche Titel und treibt deren Preis.

Das Desk geht deshalb niedriges Beta long, hohes Beta short.
"""
from __future__ import annotations

from src.fund.desks.base import Desk, DeskContext, View, register_desk


@register_desk
class DefensiveDesk(Desk):
    name = "defensive"
    mandate = "Niedriges Beta long, hohes Beta short (risikoadjustiert ueberlegen)."
    reference = "Frazzini/Pedersen 2014 (Betting Against Beta); Baker/Bradley/Wurgler 2011"
    uses = ("beta_spy", "vol_60d")
    horizon_days = 21

    def form_views(self, ctx: DeskContext) -> list[View]:
        xs = ctx.panel.cross_section(["beta_spy", "vol_60d"]).dropna()
        if xs.empty:
            return []

        # Beta und Vol zusammen: beide messen dasselbe Phaenomen aus zwei Winkeln,
        # gemeinsam ist das Ranking stabiler als einzeln.
        scores = -(xs["beta_spy"].rank(pct=True) + xs["vol_60d"].rank(pct=True)) / 2.0

        def thesis(aid, score, pct):
            klass = ctx.panel.assets[aid].asset_class
            return (f"Beta {xs.loc[aid, 'beta_spy']:.2f}, Vol "
                    f"{xs.loc[aid, 'vol_60d']:.0%} -> defensiv-Perzentil {pct:.0%} "
                    f"innerhalb {klass}")

        # within_class ist hier zwingend, nicht optional: BAB ist als Effekt
        # INNERHALB eines Marktes definiert. Ein Ranking ueber Assetklassen hinweg
        # misst nur "Anleihen haben weniger Beta als Aktien" — eine Tautologie.
        return self.rank_to_views(ctx, scores, thesis, lambda aid: {
            "beta_spy": round(float(xs.loc[aid, "beta_spy"]), 3),
            "vol_60d": round(float(xs.loc[aid, "vol_60d"]), 4),
            "asset_class": ctx.panel.assets[aid].asset_class},
            within_class=True)
