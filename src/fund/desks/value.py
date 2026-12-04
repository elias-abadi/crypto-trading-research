"""Value-Desk: Bewertung im Querschnitt.

Aktien: Buchwert/Marktwert und Gewinnrendite aus SEC-Fundamentaldaten.
Beides strikt Point-in-Time — Zaehler aus dem letzten EINGEREICHTEN Bericht,
Nenner aus dem letzten bekannten Kurs.
"""
from __future__ import annotations

import numpy as np

from src.fund.desks.base import Desk, DeskContext, View, register_desk


@register_desk
class ValueDesk(Desk):
    name = "value"
    mandate = "Guenstige Bewertung im Querschnitt (Buch/Markt + Gewinnrendite)."
    reference = "Fama/French 1992, 2015; Asness/Frazzini 2013 (The Devil in HML's Details)"
    uses = ("close", "shares", "equity_bs", "net_income")
    asset_classes = ("equity",)
    horizon_days = 63          # Value braucht Zeit, quartalsweise Umschichtung

    def form_views(self, ctx: DeskContext) -> list[View]:
        xs = ctx.panel.cross_section(
            ["close", "shares", "equity_bs", "net_income"],
            asset_class="equity")
        if xs.empty:
            return []

        mcap = xs["close"] * xs["shares"]
        mcap = mcap.where(mcap > 0)
        book_to_market = xs["equity_bs"] / mcap
        earnings_yield = xs["net_income"] / mcap

        # Negatives Eigenkapital ist kein Value-Signal, sondern eine Notlage.
        book_to_market = book_to_market.where(xs["equity_bs"] > 0)

        both = np.log1p(book_to_market.clip(lower=0)).rank(pct=True) \
            .add(earnings_yield.rank(pct=True), fill_value=np.nan)
        scores = (both / 2.0).dropna()

        def thesis(aid, score, pct):
            bm = book_to_market.get(aid, float("nan"))
            ey = earnings_yield.get(aid, float("nan"))
            return (f"Buch/Markt {bm:.2f}, Gewinnrendite {ey:.1%} "
                    f"-> kombiniertes Value-Perzentil {pct:.0%}")

        return self.rank_to_views(ctx, scores, thesis, lambda aid: {
            "book_to_market": round(float(book_to_market.get(aid, np.nan)), 4),
            "earnings_yield": round(float(earnings_yield.get(aid, np.nan)), 4),
            "market_cap_bn": round(float(mcap.get(aid, np.nan)) / 1e9, 2)})
