"""Pod: Zeitreihen-Momentum auf USDT-Perpetuals. Gerichtet, nicht neutral.

## Warum dieser Pod anders ist als die beiden anderen

`xs_momentum` und `funding_carry` sind marktneutral: sie verdienen an der
Reihenfolge im Querschnitt und sind gegen die Richtung des Marktes immunisiert.
Genau deshalb koennen sie beide im selben Jahr scheitern — sie leben von
derselben Sorte Streuung.

Dieser Pod behauptet das Gegenteil: **jedes Asset gegen seine eigene
Vergangenheit**. Faellt der Markt anhaltend, ist er short. Das ist keine
bessere Prognose, sondern eine andere Auszahlungsform — Trendfolge hat die
Konvexitaet einer Long-Straddle-Position. Sie verliert in Seitwaertsmaerkten
und verdient in den langen Bewegungen, in denen alles Querschnittliche
zusammenbricht.

Das ist die Rolle im Buch: **nicht Rendite, sondern Gegenlaeufigkeit im
Stress.**

## Kein neuer Trial

Diese Konstruktion ist im Projekt bereits validiert (`src/fund/desks/tsmom.py`,
Multi-Asset-Holdout Sharpe 0,84; Krypto-Holdout Sharpe 0,85 bei +34,3 % CAGR,
waehrend BTC 39 % verlor). Uebernommen werden Horizonte und Schwelle
unveraendert. Wer sie hier nachjustiert, macht daraus einen neuen Trial und
entwertet die Holdout-Zahl.

## Zwei Unterschiede zur Desk-Fassung

**Vola-Gewichtung im Pod.** Der Desk ueberliess das Groessen der Risikoschicht,
weil dort ein Panel mit einheitlichen Assetklassen lag. Hier stehen BTC und ein
Mid-Cap-Alt nebeneinander, deren Vola sich um den Faktor drei unterscheidet.
Gleichgewichtet waere der Pod eine reine Altcoin-Wette. Ex-ante-Vola-Skalierung
je Instrument ist die Standardkonstruktion (Moskowitz/Ooi/Pedersen 2012), nicht
eine Anpassung an diese Daten.

**Brutto 1.0.** Pod-Vertrag. Die absolute Groesse macht Guard und Allocator.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.live.pods.base import Pod, PodContext, register_pod

LOOKBACKS = (21, 63, 126, 252)      # 1, 3, 6, 12 Monate — aus der Desk-Fassung


@register_pod
class CryptoTsmomPod(Pod):
    name = "crypto_tsmom"
    mandate = ("Zeitreihen-Momentum ueber vier Horizonte, jedes Asset gegen "
               "sich selbst. Gerichtet — liefert Konvexitaet, nicht Streuung.")
    reference = ("Moskowitz/Ooi/Pedersen 2012 (Time Series Momentum); "
                 "Hurst/Ooi/Pedersen 2017. Im Projekt validiert: Krypto-"
                 "Holdout Sharpe 0,85")
    uses = ("close",)
    asset_class = "crypto_perp"
    rebalance = "1w"
    market_neutral = False
    min_breadth = 5
    quantile = 0.5                  # kein Ranking: das Vorzeichen ist das Signal

    MIN_AGREEMENT = 0.4             # 2:2 oder schlechter -> kein Trade
    VOL_WINDOW = 60

    def signal(self, ctx: PodContext) -> pd.Series:
        close = ctx.history("close", lookback=max(LOOKBACKS) + self.VOL_WINDOW + 5)
        if close.empty or len(close) < max(LOOKBACKS) + 5:
            return pd.Series(dtype=float)

        last = close.iloc[-1]
        signs = {}
        for lb in LOOKBACKS:
            ret = last / close.iloc[-(lb + 1)] - 1.0
            signs[lb] = np.sign(ret.where(np.isfinite(ret)))

        sign_df = pd.DataFrame(signs).dropna()
        if sign_df.empty:
            return pd.Series(dtype=float)

        agreement = sign_df.mean(axis=1)
        agreement = agreement[agreement.abs() >= self.MIN_AGREEMENT]
        if agreement.empty:
            return pd.Series(dtype=float)

        # Ex-ante-Vola-Skalierung je Instrument: ohne sie waere der Pod eine
        # Altcoin-Wette, weil deren Vola die von BTC um ein Vielfaches uebersteigt.
        vol = close.pct_change(fill_method=None).iloc[-self.VOL_WINDOW:].std()
        vol = vol.reindex(agreement.index).replace(0.0, np.nan)

        # Untergrenze fuer die Vola. 1/Vola ist bei kleinen Nennern explosiv:
        # ein gepegtes Produkt mit 0,8 % Jahresvola bekaeme das Hundertfache an
        # Gewicht und wuerde den Pod allein bestimmen. Der Universumsfilter in
        # `perpdata.load` faengt das ebenfalls ab — zwei Riegel, weil dieser
        # Fehler still ist und das Ergebnis komplett verschiebt.
        floor = float(vol.median()) * 0.25
        vol = vol.clip(lower=floor)

        score = agreement / vol
        return score.replace([np.inf, -np.inf], np.nan).dropna()
