"""Committee: aus unabhaengigen Desk-Views wird ein Portfolio-Vorschlag.

Aggregation je Asset (unveraendert gegenueber v1 — die Mechanik war nie das
Problem, die Signale waren es):

    score    = SUM(w_desk * conviction * direction) / SUM(w_desk * conviction)
    strength = SUM(w_desk * conviction) / SUM(w_desk_aktiv)
    raw      = score * strength
    dissent  = Anteil der Ueberzeugung gegen die Netto-Richtung

`score` sagt, wohin die Ueberzeugung zeigt, `strength` wieviel ueberhaupt da ist.

Ein Unterschied zur Krypto-Version: `strength` wird an der Zahl der Desks
normiert, die dieses Asset ueberhaupt abdecken duerfen. Ein Anleihen-ETF wird von
value und quality gar nicht bewertet — wuerde man durch alle Desks teilen,
saehe jede Anleihe kuenstlich ueberzeugungsarm aus.
"""
from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field

import pandas as pd

from src.fund.core.panel import Panel
from src.fund.desks.base import DESKS, Desk, DeskContext, View
from src.fund.risk import RiskLimits, SizedPosition, size_book
from src.fund.universe import UniverseConfig


@dataclass
class AssetCall:
    symbol: str                      # asset_id — Feldname wie v1 fuer fundlog
    asset_class: str
    score: float
    strength: float
    raw: float
    dissent: float
    views: list[View] = field(default_factory=list)


@dataclass
class Proposal:
    session_id: str
    as_of: str
    timeframe: str
    calls: list[AssetCall]
    positions: list[SizedPosition]
    book: dict
    overlay: list[View]
    manifest: dict
    abstained: dict = field(default_factory=dict)
    vols: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "session_id": self.session_id, "as_of": self.as_of,
            "timeframe": self.timeframe,
            "calls": [{**{k: v for k, v in asdict(c).items() if k != "views"},
                       "views": [asdict(v) for v in c.views]}
                      for c in self.calls if c.raw],
            "positions": [asdict(p) for p in self.positions if p.weight],
            "book": self.book,
            "overlay": [asdict(v) for v in self.overlay],
            "manifest": self.manifest,
            "abstained": self.abstained,
        }

    def weights(self) -> dict[str, float]:
        return {p.symbol: p.weight for p in self.positions if p.weight}


def collect_views(panel: Panel, cfg: UniverseConfig, desks: list[Desk] | None = None
                  ) -> tuple[dict[str, list[View]], list[View], dict[str, str],
                             dict[str, int]]:
    """Jedes Desk bildet unabhaengig seine Meinung ueber den Querschnitt."""
    desks = desks or list(DESKS.values())
    ctx = DeskContext(panel=panel, as_of=panel.as_of, cfg=cfg)

    by_asset: dict[str, list[View]] = {}
    overlay: list[View] = []
    abstained: dict[str, str] = {}
    coverage: dict[str, int] = {}      # asset_id -> Zahl der zustaendigen Desks

    for desk in desks:
        ok, why = desk.can_run(ctx)
        if not ok:
            abstained[desk.name] = why
            continue
        try:
            views = desk.form_views(ctx)
        except Exception as exc:  # noqa: BLE001 - ein Desk kippt nicht die Sitzung
            abstained[desk.name] = f"Fehler: {type(exc).__name__}: {exc}"
            continue
        if not views:
            abstained[desk.name] = "kein Setup"
            continue

        # Zustaendigkeit: welche Assets duerfte dieses Desk ueberhaupt bewerten?
        scope = (panel.universe(list(desk.asset_classes)) if desk.asset_classes
                 else panel.universe())
        if desk.kind == "directional":
            for aid in scope:
                coverage[aid] = coverage.get(aid, 0) + 1

        for v in views:
            if v.kind == "overlay":
                overlay.append(v)
            else:
                by_asset.setdefault(v.symbol, []).append(v)

    return by_asset, overlay, abstained, coverage


def aggregate(views: list[View], weights: dict[str, float], n_covering: int
              ) -> tuple[float, float, float]:
    if not views:
        return 0.0, 0.0, 0.0
    num = sum(weights.get(v.desk, 1.0) * v.conviction * v.direction for v in views)
    conv = sum(weights.get(v.desk, 1.0) * v.conviction for v in views)
    score = num / conv if conv > 0 else 0.0

    # Nenner: alle zustaendigen Desks, auch die schweigenden. Ein Signal von
    # einem aus fuenf Desks ist schwaecher als eines von einem aus einem.
    denom = sum(weights.get(v.desk, 1.0) for v in views)
    silent = max(n_covering - len(views), 0)
    denom += silent * (sum(weights.values()) / len(weights) if weights else 1.0)
    strength = conv / denom if denom > 0 else 0.0

    against = sum(weights.get(v.desk, 1.0) * v.conviction for v in views
                  if v.direction * score < 0)
    dissent = against / conv if conv > 0 else 0.0
    return score, strength, dissent


def overlay_multiplier(overlay: list[View]) -> float:
    """Portfolio-weite Overlays: konservativ das Produkt, gedeckelt.

    Anders als bei der Krypto-Version sind diese Overlays nicht symbolbezogen
    (Liquiditaet und Finanzbedingungen gelten fuer das ganze Buch), deshalb
    wirken sie multiplikativ auf das Brutto.
    """
    mult = 1.0
    for v in overlay:
        if v.symbol == "*":
            mult *= v.conviction
    return float(max(0.2, min(1.0, mult)))


def run_committee(panel: Panel, cfg: UniverseConfig, weights: dict[str, float],
                  limits: RiskLimits, desks: list[Desk] | None = None,
                  min_strength: float = 0.05) -> Proposal:
    by_asset, overlay, abstained, coverage = collect_views(panel, cfg, desks)

    vol_xs = panel.cross_section(["vol_60d"]) if panel.has("vol_60d") else None
    vols = ({k: float(v) for k, v in vol_xs["vol_60d"].dropna().items()}
            if vol_xs is not None and not vol_xs.empty else {})
    classes = {aid: meta.asset_class for aid, meta in panel.assets.items()}

    calls: list[AssetCall] = []
    scores: dict[str, float] = {}
    for asset_id, views in by_asset.items():
        score, strength, dissent = aggregate(views, weights,
                                             coverage.get(asset_id, len(views)))
        raw = 0.0 if strength < min_strength else score * strength
        calls.append(AssetCall(asset_id, classes.get(asset_id, "unknown"),
                               round(score, 4), round(strength, 4), round(raw, 4),
                               round(dissent, 4), views))
        scores[asset_id] = raw

    # Renditehistorie fuer die Kovarianzmatrix des Portfolio-Vol-Targetings.
    # Kommt aus dem Panel und ist damit auf as_of geschnitten wie alles andere.
    returns = (panel.history("ret_1d", lookback=252)
               if limits.target_portfolio_vol and panel.has("ret_1d") else None)
    positions, book = size_book(scores, vols, classes, limits,
                                overlay_multiplier(overlay), returns)
    calls.sort(key=lambda c: abs(c.raw), reverse=True)

    return Proposal(
        session_id=uuid.uuid4().hex[:12],
        as_of=str(panel.as_of), timeframe="1d",
        calls=calls, positions=positions, book=book, overlay=overlay,
        manifest=panel.manifest(), abstained=abstained, vols=vols)
