"""Liquiditaets-Overlay: Netto-Liquiditaet und Finanzbedingungen -> Risikobudget.

Netto-Liquiditaet = Fed-Bilanz - Reverse Repo - Treasury General Account.
Das ist der Teil der Zentralbankbilanz, der tatsaechlich im Finanzsystem
ankommt — schrumpft er, wird Risiko teurer, unabhaengig von jedem Einzelsignal.

Overlay statt Richtungs-Call: das Desk sagt nicht, WAS gekauft werden soll,
sondern WIEVIEL Risiko insgesamt vertretbar ist.
"""
from __future__ import annotations

import numpy as np

from src.fund.desks.base import Desk, DeskContext, View, register_desk


@register_desk
class LiquidityOverlayDesk(Desk):
    name = "liquidity"
    mandate = "Netto-Liquiditaet und Finanzbedingungen drosseln das Brutto-Exposure."
    reference = "Adrian/Shin 2010 (Liquidity and Leverage); Chicago Fed NFCI"
    uses = ("macro",)
    kind = "overlay"
    horizon_days = 21

    def form_views(self, ctx: DeskContext) -> list[View]:
        panel = ctx.panel
        mult, reasons = 1.0, []

        # NFCI: positiv = straffere Bedingungen als der Durchschnitt.
        nfci = panel.macro("NFCI")
        if nfci is not None and np.isfinite(nfci):
            if nfci > 0.5:
                mult *= 0.6
                reasons.append(f"Finanzbedingungen deutlich straff (NFCI {nfci:+.2f})")
            elif nfci > 0.0:
                mult *= 0.85
                reasons.append(f"Finanzbedingungen straff (NFCI {nfci:+.2f})")

        # Netto-Liquiditaet: Trend ueber ~3 Monate.
        walcl = panel.macro_history("WALCL")
        rrp = panel.macro_history("RRPONTSYD")
        tga = panel.macro_history("WTREGEN")
        if len(walcl) > 20:
            net = walcl.copy()
            for other, scale in ((rrp, 1000.0), (tga, 1000.0)):
                if len(other) > 20:
                    net = net.subtract(other.reindex(net.index).ffill() * scale
                                       / 1000.0, fill_value=0.0)
            if len(net) > 14:
                change = float(net.iloc[-1] / net.iloc[max(-14, -len(net))] - 1.0)
                if change < -0.02:
                    mult *= 0.75
                    reasons.append(f"Netto-Liquiditaet {change:+.1%} in 3 Monaten")

        vix = panel.macro("VIXCLS")
        if vix is not None and np.isfinite(vix) and vix > 30:
            mult *= 0.7
            reasons.append(f"VIX {vix:.0f}")

        mult = float(np.clip(round(mult, 3), 0.25, 1.0))
        return [View(
            desk=self.name, symbol="*", direction=0.0, conviction=mult,
            horizon_bars=self.horizon_days,
            thesis="; ".join(reasons) if reasons else "Liquiditaet unauffaellig, volles Budget",
            evidence={"multiplier": mult, "nfci": nfci, "vix": vix,
                      "reasons": reasons},
            sources=self.uses, kind="overlay")]
