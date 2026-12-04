"""Pod: Funding-Carry auf USDT-Perpetuals, marktneutral.

## Der Punkt: das ist kein Preissignal

Dieser Pod schaut den Preis gar nicht an. Er handelt einen **Zahlungsstrom**.

Ein Perpetual hat keinen Verfall. Damit er am Spotpreis klebt, zahlen alle acht
Stunden die Longs an die Shorts (positives Funding) oder umgekehrt. Wer die
Seite haelt, die bezahlt wird, verdient unabhaengig davon, wohin der Preis
laeuft — das ist eine Praemie fuer die Bereitstellung von Hebel, kein
Kursgewinn.

Positives Funding heisst: die Longs draengen, Hebel ist knapp. Short zu sein
verdient dort Geld. Der Pod geht deshalb **short in die Namen mit dem hoechsten
Funding** und long in die mit dem niedrigsten. Marktneutral, weil beide Beine
gleich gross sind.

## Ehrlicher Vorbehalt

`docs/DATA.md` protokolliert einen gescheiterten Funding-Test: Train Sharpe
0,73 -> Validation 0,05. Das war ein **Zeitreihen-Contrarian-Signal** ("hohes
Funding = Preis faellt gleich"), also eine Preisprognose aus dem Funding.
Dieser Pod behauptet etwas anderes: er nimmt die Zahlung mit und prognostiziert
nichts. Verwandt genug, um es hier hinzuschreiben — die Trial-Zaehlung
beruecksichtigt es.

## Konstruktion

Gerankt wird das ueber 7 Tage geglaettete Funding. Glaettung, weil eine
Einzelzahlung von einem Liquidationsereignis dominiert sein kann; 7 Tage sind
kurz genug, dass das Signal aktuell bleibt.

Die Kosten sind hier der Gegner: das Funding betraegt typisch 0,01 % je acht
Stunden (~11 % p.a.), ein Round-Trip kostet ~30 bp. Bei zu haeufigem Umschichten
frisst die Gebuehr die Praemie. Deshalb woechentlich, nicht taeglich.
"""
from __future__ import annotations

import pandas as pd

from src.live.pods.base import Pod, PodContext, register_pod


@register_pod
class FundingCarryPod(Pod):
    name = "funding_carry"
    mandate = ("Wer die bezahlte Seite des Perpetual-Fundings haelt, verdient "
               "eine Hebel-Bereitstellungspraemie. Keine Preisprognose.")
    reference = "Perpetual-Basis als Carry; vgl. Koijen et al. 2018 (Carry)"
    uses = ("funding",)
    asset_class = "crypto_perp"
    rebalance = "1w"
    market_neutral = True
    min_breadth = 20
    quantile = 0.25

    WINDOW = 7

    def signal(self, ctx: PodContext) -> pd.Series:
        funding = ctx.history("funding", lookback=self.WINDOW + 5)
        if funding.empty or len(funding) < self.WINDOW:
            return pd.Series(dtype=float)

        # Hohes Funding -> attraktiv fuer die SHORT-Seite, also negatives Signal.
        smoothed = funding.iloc[-self.WINDOW:].mean()
        complete = funding.iloc[-self.WINDOW:].notna().all()
        return (-smoothed[complete]).dropna()
