"""Desk-Interface fuer die Panel-Welt.

Ein Desk ist ein unabhaengiger Research-Agent: es liest ein auf `as_of`
geschnittenes Panel und gibt Views ab. Desks kennen einander nicht.

Unterschied zu v1: Desks arbeiten **im Querschnitt**. Ein Faktor-Desk rankt alle
Assets auf einmal und geht die Extreme long/short, statt je Symbol eine
Einzelmeinung zu bilden. Deshalb `form_views(ctx) -> list[View]`.

Warum Querschnitt statt Absolut-Call: ein Value-Signal sagt nicht "Aktie X steigt",
sondern "X ist billiger als Y". Genau diese Aussage ist empirisch belastbar, die
absolute nicht.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

import numpy as np
import pandas as pd

from src.fund.core.panel import Panel
from src.fund.universe import UniverseConfig


@dataclass
class DeskContext:
    panel: Panel
    as_of: pd.Timestamp
    cfg: UniverseConfig

    def ready(self, *features: str) -> bool:
        return self.panel.has(*features)


@dataclass
class View:
    """Feldnamen bewusst identisch zu v1 — Committee, Logging und Scoring
    laufen unveraendert weiter."""
    desk: str
    symbol: str                 # asset_id
    direction: float            # -1 short .. +1 long
    conviction: float           # 0 .. 1
    horizon_bars: int           # hier: Handelstage
    thesis: str
    evidence: dict = field(default_factory=dict)
    sources: tuple[str, ...] = ()
    kind: Literal["directional", "overlay"] = "directional"

    def __post_init__(self):
        self.direction = float(np.clip(self.direction, -1.0, 1.0))
        self.conviction = float(np.clip(self.conviction, 0.0, 1.0))

    @property
    def signed(self) -> float:
        return self.direction * self.conviction

    def label(self) -> str:
        if self.kind == "overlay":
            return f"risk x{self.conviction:.2f}"
        if abs(self.signed) < 0.05:
            return "flat"
        return ("long" if self.direction > 0 else "short") + f" {abs(self.signed):.2f}"


class Desk:
    name: str = "base"
    mandate: str = ""
    reference: str = ""              # Literaturquelle — Faktoren sind a priori
    uses: tuple[str, ...] = ()       # benoetigte Panel-Merkmale
    asset_classes: tuple[str, ...] = ()
    kind: Literal["directional", "overlay"] = "directional"
    horizon_days: int = 21
    min_assets: int = 8              # unter dieser Breite ist ein Ranking sinnlos
    quantile: float = 0.2            # Top-/Bottom-Quintil

    def form_views(self, ctx: DeskContext) -> list[View]:
        raise NotImplementedError

    def can_run(self, ctx: DeskContext) -> tuple[bool, str]:
        missing = [f for f in self.uses if not ctx.panel.has(f)]
        if missing:
            return False, f"Merkmale fehlen: {', '.join(missing)}"
        return True, ""

    # --- Hilfen --------------------------------------------------------------

    def _scores(self, ctx: DeskContext) -> pd.Series:
        """Rohes Signal je Asset. Hoeher = attraktiver. Von Subklassen gefuellt."""
        raise NotImplementedError

    def _universe(self, ctx: DeskContext) -> list[str]:
        classes = self.asset_classes or None
        return ctx.panel.universe(classes)

    def rank_to_views(self, ctx: DeskContext, scores: pd.Series, thesis_fn,
                      evidence_fn=None, within_class: bool = False) -> list[View]:
        """Querschnitts-Ranking -> Views auf den Extremen.

        Der Score wird in Perzentilraenge gewandelt (robust gegen Ausreisser und
        gegen unterschiedliche Skalen), dann werden Top- und Bottom-Quantil
        besetzt. Die Ueberzeugung waechst linear mit dem Abstand zur Mitte.

        `within_class=True` rankt INNERHALB jeder Assetklasse. Noetig fuer jeden
        Faktor, der als Effekt innerhalb eines Marktes definiert ist: ein Ranking
        von Anleihen-ETFs gegen Aktien-ETFs misst sonst nur den Unterschied der
        Assetklassen, nicht den Faktor.
        """
        scores = scores.replace([np.inf, -np.inf], np.nan).dropna()
        if len(scores) < self.min_assets:
            return []

        if within_class:
            groups = pd.Series({a: ctx.panel.assets[a].asset_class
                                for a in scores.index if a in ctx.panel.assets})
            scores = scores[groups.index]
            counts = groups.value_counts()
            keep = groups[groups.isin(counts[counts >= 4].index)].index
            scores = scores[keep]
            if len(scores) < self.min_assets:
                return []
            pct = scores.groupby(groups[keep]).rank(pct=True)
        else:
            pct = scores.rank(pct=True)
        lo, hi = self.quantile, 1.0 - self.quantile
        views: list[View] = []
        for asset_id, p in pct.items():
            if p >= hi:
                direction = 1.0
                conviction = (p - hi) / max(self.quantile, 1e-9)
            elif p <= lo:
                direction = -1.0
                conviction = (lo - p) / max(self.quantile, 1e-9)
            else:
                continue
            conviction = float(np.clip(0.35 + 0.65 * conviction, 0.0, 1.0))
            ev = {"score": round(float(scores[asset_id]), 6),
                  "percentile": round(float(p), 3),
                  "n_ranked": int(len(scores))}
            if evidence_fn:
                ev.update(evidence_fn(asset_id))
            views.append(View(
                desk=self.name, symbol=asset_id, direction=direction,
                conviction=conviction, horizon_bars=self.horizon_days,
                thesis=thesis_fn(asset_id, scores[asset_id], p),
                evidence=ev, sources=self.uses, kind=self.kind))
        return views


DESKS: dict[str, Desk] = {}


def register_desk(cls):
    inst = cls()
    if inst.name in DESKS:
        raise KeyError(f"Desk '{inst.name}' doppelt registriert")
    DESKS[inst.name] = inst
    return cls


def get_desk(name: str) -> Desk:
    if name not in DESKS:
        raise KeyError(f"Unbekanntes Desk '{name}'. Registriert: {sorted(DESKS)}")
    return DESKS[name]
