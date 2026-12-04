"""Quality-Desk: Profitabilitaet und konservative Bilanz.

Bruttoprofitabilitaet (Novy-Marx) statt Nettomarge: sie steht weiter oben in der
GuV und ist deshalb weniger durch Bilanzierungswahlrechte verzerrt.
"""
from __future__ import annotations

import numpy as np

from src.fund.desks.base import Desk, DeskContext, View, register_desk


@register_desk
class QualityDesk(Desk):
    name = "quality"
    mandate = "Hohe Profitabilitaet, niedrige Verschuldung, moderates Bilanzwachstum."
    reference = "Novy-Marx 2013 (Gross Profitability); Fama/French 2015 (RMW, CMA)"
    uses = ("gross_profit", "assets_bs", "net_income", "equity_bs", "lt_debt")
    asset_classes = ("equity",)
    horizon_days = 63

    def form_views(self, ctx: DeskContext) -> list[View]:
        xs = ctx.panel.cross_section(
            ["gross_profit", "assets_bs", "net_income", "equity_bs", "lt_debt"],
            asset_class="equity")
        if xs.empty:
            return []

        assets = xs["assets_bs"].where(xs["assets_bs"] > 0)
        equity = xs["equity_bs"].where(xs["equity_bs"] > 0)

        gross_profitability = xs["gross_profit"] / assets
        roe = xs["net_income"] / equity
        leverage = (xs["lt_debt"] / assets).fillna(0.0)

        # Asset Growth: schnell wachsende Bilanzen liefern empirisch schlechtere
        # Renditen (Ueberinvestition). Historie aus dem Panel, PIT-konform.
        hist = ctx.panel.history("assets_bs")
        growth = None
        if not hist.empty and len(hist) > 4:
            latest = hist.ffill().iloc[-1]
            year_ago = hist.ffill().reindex(
                hist.index[hist.index <= ctx.as_of - np.timedelta64(365, "D")]
            )
            if len(year_ago):
                growth = (latest / year_ago.iloc[-1] - 1.0)

        parts = [gross_profitability.rank(pct=True), roe.rank(pct=True),
                 (-leverage).rank(pct=True)]
        if growth is not None:
            parts.append((-growth).rank(pct=True))
        scores = sum(parts) / len(parts)
        scores = scores.dropna()

        def thesis(aid, score, pct):
            gp = gross_profitability.get(aid, np.nan)
            r = roe.get(aid, np.nan)
            return (f"Bruttoprofitabilitaet {gp:.1%}, ROE {r:.1%}, "
                    f"Verschuldung {leverage.get(aid, np.nan):.1%} "
                    f"-> Quality-Perzentil {pct:.0%}")

        return self.rank_to_views(ctx, scores, thesis, lambda aid: {
            "gross_profitability": round(float(gross_profitability.get(aid, np.nan)), 4),
            "roe": round(float(roe.get(aid, np.nan)), 4),
            "leverage": round(float(leverage.get(aid, np.nan)), 4)})
