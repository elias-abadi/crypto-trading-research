"""Pod-Interface — bewusst assetklassen-agnostisch.

Ein Pod bekommt einen `PodContext` mit einer einzigen Zugriffsmethode
(`history`) und gibt Zielgewichte zurueck. Er weiss nicht, ob dahinter ein
ETF-Panel, ein Krypto-Perp-Frame oder ein Futures-Board liegt. Genau deshalb
laesst sich dieselbe Instanz spaeter auf jeden Markt richten.

## Vertrag

    target_weights(ctx) -> dict[symbol, weight]     mit sum(|w|) == 1.0

Brutto 1.0 ist Konvention, keine Groessenaussage. Ein Pod trifft **keine**
Risikoentscheidung — sonst wird zweimal skaliert und niemand weiss mehr, wer
wofuer verantwortlich war.

## Marktneutralitaet

`market_neutral = True` zieht das Klassenmittel aus den Gewichten. Bei Krypto
sind rund 70 % der Querschnittsvarianz der gemeinsame BTC-Faktor; wer den
stehen laesst, misst am Ende Beta und reisst bei jedem Crash die
Drawdown-Grenze. Fuer jeden Querschnitts-Pod ist das Pflicht.
"""
from __future__ import annotations

import hashlib
import inspect
from dataclasses import dataclass, field
from typing import Callable, Literal

import numpy as np
import pandas as pd


@dataclass
class PodContext:
    """Alles, was ein Pod sehen darf — und nichts darueber hinaus.

    `history(feature, lookback)` liefert einen DataFrame (index=Zeit,
    columns=Symbol), der bereits auf `as_of` geschnitten ist. Der Schnitt
    passiert in der Datenschicht, nicht im Pod.
    """
    as_of: pd.Timestamp
    history: Callable[..., pd.DataFrame]
    symbols: list[str]
    classes: dict[str, str] = field(default_factory=dict)
    meta: dict = field(default_factory=dict)

    def has(self, *features: str) -> bool:
        return all(f in self.meta.get("features", ()) for f in features)


class Pod:
    name: str = "base"
    mandate: str = ""                       # was dieser Pod behauptet
    reference: str = ""                     # Literaturquelle — a priori, nicht gesucht
    uses: tuple[str, ...] = ()              # benoetigte Merkmale
    asset_class: str = ""                   # leer = alle
    rebalance: Literal["4h", "1d", "1w"] = "1d"
    market_neutral: bool = False
    min_breadth: int = 1                    # unter dieser Breite kein Trade
    quantile: float = 0.2

    # --- Vertrag -------------------------------------------------------------

    def signal(self, ctx: PodContext) -> pd.Series:
        """Rohsignal je Symbol. Hoeher = attraktiver. Von Subklassen gefuellt."""
        raise NotImplementedError

    def target_weights(self, ctx: PodContext) -> dict[str, float]:
        s = self.signal(ctx)
        s = s.replace([np.inf, -np.inf], np.nan).dropna()
        if len(s) < self.min_breadth:
            return {}
        return self.to_weights(s, ctx)

    def can_run(self, ctx: PodContext) -> tuple[bool, str]:
        missing = [f for f in self.uses if not ctx.has(f)]
        return (False, f"Merkmale fehlen: {', '.join(missing)}") if missing else (True, "")

    # --- Hilfen --------------------------------------------------------------

    def to_weights(self, scores: pd.Series, ctx: PodContext) -> dict[str, float]:
        """Signal -> Gewichte mit Brutto 1.0.

        Querschnitts-Pods (`quantile < 0.5`) besetzen die Extreme long/short.
        Zeitreihen-Pods setzen `quantile = 0.5` und handeln das Vorzeichen.
        """
        if self.quantile >= 0.5:
            w = scores.copy()
        else:
            pct = scores.rank(pct=True)
            lo, hi = self.quantile, 1.0 - self.quantile
            w = pd.Series(0.0, index=scores.index)
            w[pct >= hi] = 1.0
            w[pct <= lo] = -1.0

        if self.market_neutral:
            groups = pd.Series({s: ctx.classes.get(s, "") for s in w.index})
            w = w - w.groupby(groups).transform("mean")

        gross = w.abs().sum()
        if gross < 1e-9:
            return {}
        w = w / gross
        return {k: float(v) for k, v in w.items() if abs(v) > 1e-6}

    # --- Identitaet ----------------------------------------------------------

    @classmethod
    def spec_hash(cls) -> str:
        """SHA-256 der Quelldatei. Der Beweis, dass der Pod eingefroren war."""
        src = inspect.getsource(inspect.getmodule(cls))
        return hashlib.sha256(src.encode("utf-8")).hexdigest()[:16]

    def describe(self) -> dict:
        return {"name": self.name, "mandate": self.mandate,
                "reference": self.reference, "asset_class": self.asset_class,
                "rebalance": self.rebalance, "market_neutral": self.market_neutral,
                "uses": list(self.uses), "spec_hash": self.spec_hash()}


def blend_weights(target: dict[str, float], previous: dict[str, float],
                  aggressiveness: float) -> dict[str, float]:
    """Partielle Anpassung Richtung Ziel statt Vollrebalancing.

    Gaerleanu/Pedersen 2013 (Dynamic Trading with Predictable Returns and
    Transaction Costs): bei linearen Kosten ist die optimale Politik **nicht**,
    das Zielportfolio herzustellen, sondern sich ihm mit konstanter Rate zu
    naehern. Wieviel, haengt vom Verhaeltnis aus Signalzerfall zu Kosten ab.

        w_t = w_{t-1} + a * (ziel - w_{t-1})

    `a = 1` ist Vollrebalancing, `a = 0.4` halbiert den Umschlag ungefaehr. Das
    ist kein Trick gegen die Kostenrechnung, sondern die Anerkennung, dass der
    letzte Schritt Richtung Ziel am wenigsten Signal und am meisten Kosten
    traegt.

    Anschliessend wird auf Brutto 1.0 renormiert, damit der Pod-Vertrag haelt.
    """
    a = float(min(max(aggressiveness, 0.0), 1.0))
    if a >= 1.0 or not previous:
        return dict(target)
    blended = {s: previous.get(s, 0.0) + a * (target.get(s, 0.0) - previous.get(s, 0.0))
               for s in set(target) | set(previous)}
    blended = {s: w for s, w in blended.items() if abs(w) > 1e-6}
    gross = sum(abs(w) for w in blended.values())
    if gross < 1e-9:
        return {}
    return {s: w / gross for s, w in blended.items()}


POD_REGISTRY: dict[str, Pod] = {}


def register_pod(cls):
    inst = cls()
    if inst.name in POD_REGISTRY:
        raise KeyError(f"Pod '{inst.name}' doppelt registriert")
    POD_REGISTRY[inst.name] = inst
    return cls


def get_pod(name: str) -> Pod:
    if name not in POD_REGISTRY:
        raise KeyError(f"Unbekannter Pod '{name}'. Registriert: {sorted(POD_REGISTRY)}")
    return POD_REGISTRY[name]
