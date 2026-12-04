"""Risikoschicht: aus Committee-Scores werden handelbare Gewichte.

Reihenfolge bewusst: Vol-Targeting -> Per-Name-Cap -> Klassen-Cap -> Top-N ->
Overlay -> Mindestgroesse -> Brutto-Cap.

Neu gegenueber dem Krypto-Vorlaeufer sind die **Klassen-Caps**. Ohne sie entsteht
ein Aktienfonds mit Anleihe-Dekoration: 1000 Einzelaktien liefern 1000 Signale,
zehn Anleihen-ETFs liefern zehn — die schiere Anzahl wuerde das Buch dominieren,
obwohl Aktien untereinander fast dasselbe Risiko tragen.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

# Obergrenze fuer die Summe |w| je Assetklasse, VOR dem Vol-Targeting.
# Rohstoffe bekommen das zweitgroesste Budget, obwohl sie die kleinste
# Marktkapitalisierung haben: Erdgas, Weizen und Gold teilen praktisch keine
# gemeinsame Ursache, der Sleeve ist intern am staerksten diversifiziert und
# damit fuer Trendfolge der wertvollste. Das ist eine Risiko-, keine
# Marktgewichtung.
DEFAULT_CLASS_CAPS = {
    "equity": 0.45,
    "etf_equity": 0.35,
    "etf_bond": 0.35,
    "etf_commodity": 0.30,
    "etf_fx": 0.20,
    "crypto": 0.12,
}


@dataclass
class RiskLimits:
    max_gross: float = 1.0
    max_name: float = 0.10          # bei 1000 Namen viel enger als bei 8 Coins
    target_vol: float = 0.15        # Ziel-Jahresvol je EINZELposition
    max_vol_scale: float = 2.0
    min_weight: float = 0.002
    max_positions: int = 120
    class_caps: dict[str, float] = field(
        default_factory=lambda: dict(DEFAULT_CLASS_CAPS))
    # Portfolio-Vol-Targeting: None = aus.
    target_portfolio_vol: float | None = None
    max_leverage: float = 2.0
    cov_shrinkage: float = 0.2


@dataclass
class SizedPosition:
    symbol: str
    asset_class: str
    raw_score: float
    vol_scale: float
    weight: float
    notes: list[str] = field(default_factory=list)


def portfolio_vol(weights: pd.Series, returns: pd.DataFrame,
                  shrinkage: float = 0.2) -> float | None:
    """Ex-ante Portfoliovolatilitaet aus der Kovarianzmatrix: sqrt(w' S w).

    Die Einzelpositionen sind bereits auf `target_vol` skaliert, aber das sagt
    nichts ueber das Buch: 30 Positionen mit je 15% Vol ergeben je nach
    Korrelation 4% oder 15% Portfoliovol. Ohne diesen Schritt schwankt das
    tatsaechliche Risiko mit der Korrelationsstruktur statt konstant zu bleiben.

    Shrinkage zur Diagonalen, weil die Stichproben-Kovarianz bei ~70 Assets und
    252 Beobachtungen verrauscht ist und sonst systematisch zu niedrige
    Portfoliovol schaetzt (und damit zu viel Hebel rechtfertigt).
    """
    w = weights[weights != 0]
    if len(w) < 2 or returns is None or returns.empty:
        return None
    cols = [c for c in w.index if c in returns.columns]
    if len(cols) < 2:
        return None
    hist = returns[cols].dropna(how="all")
    if len(hist) < 60:
        return None
    w = w[cols]

    cov = hist.cov().to_numpy() * 252
    if not np.all(np.isfinite(cov)):
        return None
    cov = (1 - shrinkage) * cov + shrinkage * np.diag(np.diag(cov))
    var = float(w.to_numpy() @ cov @ w.to_numpy())
    return float(np.sqrt(var)) if var > 0 else None


def size_book(scores: dict[str, float], vols: dict[str, float],
              classes: dict[str, str], limits: RiskLimits,
              risk_multiplier: float = 1.0,
              returns: "pd.DataFrame | None" = None
              ) -> tuple[list[SizedPosition], dict]:
    positions: list[SizedPosition] = []
    for symbol, score in scores.items():
        if not score:
            continue
        notes: list[str] = []
        vol = vols.get(symbol)
        if vol and vol > 0 and np.isfinite(vol):
            vol_scale = min(limits.target_vol / vol, limits.max_vol_scale)
        else:
            vol_scale = 1.0
            notes.append("keine Vol -> kein Vol-Targeting")
        positions.append(SizedPosition(symbol, classes.get(symbol, "unknown"),
                                       score, round(vol_scale, 3),
                                       score * vol_scale, notes))

    # ERST normalisieren, DANN deckeln. Die umgekehrte Reihenfolge macht die
    # Volatilitaetsgewichtung wirkungslos: tsmom liefert Rohsignale von ±0.5
    # bis ±1.0, nach der Vol-Skalierung liegt jedes Gewicht ueber dem Per-Name-
    # Cap und wird darauf gestutzt — das Buch waere gleichgewichtet, und
    # max_vol_scale haette keinerlei Effekt.
    raw_gross = sum(abs(p.weight) for p in positions)
    if raw_gross > 0:
        norm = limits.max_gross / raw_gross
        for p in positions:
            p.weight *= norm

    for p in positions:
        if abs(p.weight) > limits.max_name:
            p.weight = np.sign(p.weight) * limits.max_name
            p.notes.append(f"Per-Name-Cap {limits.max_name:.1%}")

    # Klassen-Caps: je Klasse proportional herunterskalieren.
    class_gross: dict[str, float] = {}
    for p in positions:
        class_gross[p.asset_class] = class_gross.get(p.asset_class, 0.0) + abs(p.weight)
    class_scale: dict[str, float] = {}
    for klass, gross in class_gross.items():
        cap = limits.class_caps.get(klass)
        if cap and gross > cap and gross > 0:
            class_scale[klass] = cap / gross
    for p in positions:
        s = class_scale.get(p.asset_class)
        if s:
            p.weight *= s
            p.notes.append(f"Klassen-Cap {p.asset_class} x{s:.2f}")

    positions.sort(key=lambda p: abs(p.weight), reverse=True)
    for p in positions[limits.max_positions:]:
        if p.weight:
            p.notes.append(f"ausserhalb Top-{limits.max_positions}")
        p.weight = 0.0

    for p in positions:
        p.weight *= risk_multiplier
        if p.weight and abs(p.weight) < limits.min_weight:
            p.weight = 0.0
            p.notes.append(f"unter Mindestgewicht {limits.min_weight:.2%}")

    gross = sum(abs(p.weight) for p in positions)
    scale = 1.0
    if gross > limits.max_gross and gross > 0:
        scale = limits.max_gross / gross
        for p in positions:
            p.weight *= scale
            if p.weight:
                p.notes.append(f"Brutto-Skalierung x{scale:.2f}")

    # Portfolio-Vol-Targeting ganz zum Schluss: erst steht das Buch, dann wird
    # es als Ganzes auf das Zielrisiko skaliert.
    port_vol, vol_scale = None, 1.0
    if limits.target_portfolio_vol:
        w = pd.Series({p.symbol: p.weight for p in positions})
        port_vol = portfolio_vol(w, returns, limits.cov_shrinkage)
        if port_vol and port_vol > 0:
            vol_scale = float(np.clip(limits.target_portfolio_vol / port_vol,
                                      0.25, limits.max_leverage))
            for p in positions:
                if p.weight:
                    p.weight *= vol_scale

    for p in positions:
        p.weight = round(p.weight, 5)

    by_class = {}
    for p in positions:
        if p.weight:
            by_class[p.asset_class] = round(
                by_class.get(p.asset_class, 0.0) + abs(p.weight), 4)

    book = {
        "gross": round(sum(abs(p.weight) for p in positions), 4),
        "net": round(sum(p.weight for p in positions), 4),
        "n_positions": sum(1 for p in positions if p.weight),
        "risk_multiplier": round(risk_multiplier, 3),
        "gross_scale": round(scale, 3),
        "by_class": by_class,
        "port_vol_exante": round(port_vol, 4) if port_vol else None,
        "vol_target_scale": round(vol_scale, 3),
    }
    return positions, book
