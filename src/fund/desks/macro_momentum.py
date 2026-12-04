"""Makro-Momentum: Trend IN DEN MAKRODATEN, nicht im Preis.

## Abgrenzung zur Charttechnik

Dieses Desk sieht keinen einzigen Kurs. Es liest ausschliesslich veroeffentlichte
Wirtschaftsdaten (FRED) und fragt: bewegen sich Wachstum, Inflation, Kredit- und
Finanzbedingungen gerade auf- oder abwaerts? Daraus folgt, welche Assetklasse
begueenstigt ist.

## Warum Trend statt Niveau

Ein Niveau-Signal ("Inflation ist hoch") liefert ueber 18 Jahre eine Handvoll
unabhaengiger Beobachtungen — vier Konjunkturzyklen. Damit laesst sich nichts
validieren.

Der Trend eines Makro-Indikators liefert dagegen laufend neue Information: jede
Veroeffentlichung aktualisiert die Richtung. Ausserdem reagieren Maerkte
empirisch auf die Veraenderung von Erwartungen, nicht auf das Niveau — ein
Wachstum von 2%, das von 1% kommt, wirkt anders als dieselben 2% von 3% kommend.

Konstruktion je Indikator: z-standardisierte Veraenderung gegenueber dem Stand
vor 3 und vor 12 Monaten, gemittelt. Danach werden die Indikatoren zu vier
Faktoren gebuendelt (Wachstum, Inflation, Kredit, Dollar) und ueber eine feste
Sensitivitaetsmatrix auf die Assetklassen abgebildet.

Die Matrix ist a priori aus oekonomischer Logik gesetzt, nicht angepasst:
Anleihen leiden unter steigender Inflation und steigendem Wachstum, Rohstoffe
profitieren von beidem, Aktien von Wachstum und leiden unter Kreditstress.

Referenz: Brooks/Moskowitz 2017 (Yield Curve Premia), AQR Macro Momentum;
Ilmanen 2011 (Expected Returns), Kapitel zu Makro-Risikofaktoren.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.fund.desks.base import Desk, DeskContext, View, register_desk

# Faktor -> {FRED-Reihe: Vorzeichen}. Vorzeichen = wirkt die Reihe positiv auf
# den Faktor? (Erstantraege steigen = Wachstum faellt -> -1)
FACTORS: dict[str, dict[str, int]] = {
    "growth": {"PAYEMS": +1, "INDPRO": +1, "ICSA": -1, "AWHMAN": +1,
               "MANEMP": +1, "HOUST": +1, "PERMIT": +1, "NEWORDER": +1,
               "RSAFS": +1, "TCU": +1, "USSLIND": +1, "UMCSENT": +1},
    "inflation": {"CPIAUCSL": +1, "PCEPI": +1, "PPIACO": +1,
                  "EXPINF1YR": +1, "MICH": +1, "T10YIE": +1},
    "credit": {"BAMLH0A0HYM2": +1, "BAMLC0A0CM": +1, "AAA10Y": +1,
               "NFCI": +1, "STLFSI4": +1, "KCFSI": +1, "DRTSCILM": +1},
    "dollar": {"TWEXBGSMTH": +1},
}

# Assetklasse -> Sensitivitaet je Faktor. Vorzeichen aus oekonomischer Logik.
# 'credit' steigt = Stress steigt, deshalb ueberall negativ ausser Anleihen.
SENSITIVITY: dict[str, dict[str, float]] = {
    "etf_equity":    {"growth": +1.0, "inflation": -0.3, "credit": -1.0, "dollar": -0.2},
    "etf_bond":      {"growth": -0.7, "inflation": -1.0, "credit": +0.4, "dollar": +0.2},
    "etf_commodity": {"growth": +0.7, "inflation": +1.0, "credit": -0.3, "dollar": -0.8},
    "etf_fx":        {"growth": +0.2, "inflation": +0.0, "credit": -0.4, "dollar": -1.0},
    "crypto":        {"growth": +0.5, "inflation": +0.2, "credit": -1.0, "dollar": -0.5},
}
LOOKBACKS_MONTHS = (3, 12)


@register_desk
class MacroMomentumDesk(Desk):
    name = "macro_momentum"
    mandate = "Trend in Wachstum, Inflation, Kredit und Dollar -> Assetklassen-Neigung."
    reference = "AQR Macro Momentum; Brooks/Moskowitz 2017; Ilmanen 2011"
    uses = ("macro",)
    horizon_days = 42
    min_assets = 1

    @staticmethod
    def _trend_z(series: pd.Series, months: int) -> float | None:
        """Standardisierte Veraenderung gegenueber dem Stand vor `months` Monaten.

        Standardisiert an der eigenen Historie, damit Reihen mit
        unterschiedlichen Einheiten (Prozent, Index, Tausend Personen)
        vergleichbar werden.
        """
        s = series.dropna()
        if len(s) < 60:
            return None
        # Auf Monatsraster bringen: FRED mischt taegliche, woechentliche und
        # monatliche Reihen; ohne Vereinheitlichung waere `months` bedeutungslos.
        m = s.resample("ME").last().dropna()
        if len(m) < months + 24:
            return None
        change = m.diff(months)
        std = change.rolling(60, min_periods=24).std()
        z = change / std.replace(0, np.nan)
        z = z.dropna()
        if z.empty:
            return None
        return float(np.clip(z.iloc[-1], -3, 3))

    def _factor_scores(self, ctx: DeskContext) -> dict[str, float]:
        out: dict[str, float] = {}
        for factor, members in FACTORS.items():
            vals: list[float] = []
            for sid, direction in members.items():
                s = ctx.panel.macro_history(sid)
                if s.empty:
                    continue
                zs = [self._trend_z(s, m) for m in LOOKBACKS_MONTHS]
                zs = [z for z in zs if z is not None]
                if zs:
                    vals.append(direction * float(np.mean(zs)))
            if len(vals) >= 2:      # ein einzelner Indikator ist kein Faktor
                out[factor] = float(np.clip(np.mean(vals), -2, 2))
        return out

    def form_views(self, ctx: DeskContext) -> list[View]:
        factors = self._factor_scores(ctx)
        if len(factors) < 2:
            return []

        views: list[View] = []
        for asset_id, meta in ctx.panel.assets.items():
            sens = SENSITIVITY.get(meta.asset_class)
            if not sens:
                continue
            raw = sum(sens.get(f, 0.0) * v for f, v in factors.items())
            if abs(raw) < 0.2:
                continue
            # Deckel: das Signal beruht auf wenigen Konjunkturzyklen, es hat
            # keine volle Ueberzeugung verdient.
            conviction = float(np.clip(abs(raw) / 2.5, 0.0, 0.8))
            drivers = sorted(factors.items(), key=lambda kv: -abs(
                sens.get(kv[0], 0.0) * kv[1]))[:2]
            views.append(View(
                desk=self.name, symbol=asset_id,
                direction=float(np.sign(raw)), conviction=conviction,
                horizon_bars=self.horizon_days,
                thesis=(f"{meta.asset_class}: "
                        + ", ".join(f"{f} {v:+.2f}" for f, v in drivers)
                        + f" -> Neigung {raw:+.2f}"),
                evidence={"raw": round(raw, 3),
                          **{f"f_{k}": round(v, 3) for k, v in factors.items()}},
                sources=self.uses))
        return views
