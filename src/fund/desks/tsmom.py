"""Zeitreihen-Momentum (TSMOM) — der Arbeitspferd-Desk.

## Warum das hier der wichtigste Desk ist

Querschnittsfaktoren (Value, Quality, Momentum-Ranking) brauchen Breite: das
Informationsverhaeltnis skaliert mit sqrt(Anzahl Assets). Bei 40 ETFs ist selbst
ein echter Edge nicht nachweisbar — und nicht handelbar.

Zeitreihen-Momentum hat dieses Problem nicht. Jedes Asset wird **gegen seine
eigene Vergangenheit** beurteilt: steigt es, wird es gekauft; faellt es, wird es
verkauft. Die Breite kommt aus der Zeit, nicht aus dem Querschnitt. Genau deshalb
laufen Managed-Futures-Fonds auf 40-60 Instrumenten und nicht auf 3000.

## Konstruktion

Vier Horizonte (1, 3, 6, 12 Monate). Jeder liefert ein Vorzeichen; der Mittelwert
ist das Signal:

    signal = mean(sign(r_21), sign(r_63), sign(r_126), sign(r_252))   in [-1, 1]

Alle vier einig  -> |signal| = 1.0, volle Ueberzeugung
Drei zu eins     -> |signal| = 0.5
Zwei zu zwei     -> |signal| = 0.0, kein Trade

Das ist bewusst grob. Vorzeichen statt Renditehoehe macht das Signal robust gegen
Ausreisser — ein einzelner Crash-Monat kippt nicht die Positionierung. Mehrere
Horizonte statt einem verhindern, dass die Strategie an einer willkuerlich
gewaehlten Lookback-Laenge haengt (der klassische Overfitting-Einstieg bei
Trendfolge).

Die Groessenskalierung nach Volatilitaet passiert NICHT hier, sondern in der
Risikoschicht (`risk.py`, target_vol). Sonst wuerde zweimal skaliert.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.fund.desks.base import Desk, DeskContext, View, register_desk

LOOKBACKS = (21, 63, 126, 252)     # Handelstage: 1, 3, 6, 12 Monate


@register_desk
class TsmomDesk(Desk):
    name = "tsmom"
    mandate = "Zeitreihen-Momentum ueber vier Horizonte; jedes Asset gegen sich selbst."
    reference = "Moskowitz/Ooi/Pedersen 2012 (Time Series Momentum); Hurst/Ooi/Pedersen 2017"
    uses = ("close",)
    horizon_days = 21
    min_assets = 1                 # kein Ranking -> keine Mindestbreite noetig

    def form_views(self, ctx: DeskContext) -> list[View]:
        close = ctx.panel.history("close")
        if close.empty or len(close) < max(LOOKBACKS) + 5:
            return []

        last = close.iloc[-1]
        signs: dict[int, pd.Series] = {}
        for lb in LOOKBACKS:
            past = close.iloc[-(lb + 1)]
            ret = last / past - 1.0
            signs[lb] = np.sign(ret.where(np.isfinite(ret)))

        sign_df = pd.DataFrame(signs)
        # Nur Assets mit vollstaendiger Historie ueber alle Horizonte.
        sign_df = sign_df.dropna()
        if sign_df.empty:
            return []
        signal = sign_df.mean(axis=1)

        views: list[View] = []
        for asset_id, s in signal.items():
            if abs(s) < 0.4:           # 2:2 oder schlechter -> kein Trade
                continue
            agree = int((sign_df.loc[asset_id] == np.sign(s)).sum())
            rets = {f"r_{lb}d": round(float(close[asset_id].iloc[-1]
                                            / close[asset_id].iloc[-(lb + 1)] - 1), 4)
                    for lb in LOOKBACKS}
            views.append(View(
                desk=self.name, symbol=asset_id,
                direction=float(np.sign(s)),
                conviction=float(abs(s)),
                horizon_bars=self.horizon_days,
                thesis=(f"{agree}/4 Horizonte "
                        f"{'aufwaerts' if s > 0 else 'abwaerts'} "
                        f"(1M {rets['r_21d']:+.1%}, 3M {rets['r_63d']:+.1%}, "
                        f"6M {rets['r_126d']:+.1%}, 12M {rets['r_252d']:+.1%})"),
                evidence={"signal": round(float(s), 3), "agree": agree, **rets},
                sources=self.uses))
        return views
