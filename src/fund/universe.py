"""Universum und Segmentgrenzen aus config/fund_universe.yaml."""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

import pandas as pd
import yaml

from src.config import ROOT
from src.fund.core.panel import Asset, make_asset_id

UNIVERSE_CONFIG = ROOT / "config" / "fund_universe.yaml"


@dataclass
class UniverseConfig:
    start: str
    splits: dict[str, tuple[pd.Timestamp, pd.Timestamp | None]]
    costs_bps: dict[str, int]
    fred: dict[str, int]
    equities: dict
    assets: list[Asset] = field(default_factory=list)
    raw: dict = field(default_factory=dict)

    def cost(self, asset_class: str) -> float:
        """Transaktionskosten als Bruchteil (nicht Basispunkte)."""
        return self.costs_bps.get(asset_class, 10) / 10_000.0

    def by_class(self, asset_class: str) -> list[Asset]:
        return [a for a in self.assets if a.asset_class == asset_class]

    def segment_bounds(self, segment: str) -> tuple[pd.Timestamp, pd.Timestamp]:
        start, end = self.splits[segment]
        return start, (end if end is not None else pd.Timestamp.now(tz="UTC"))

    def segment_of(self, ts: pd.Timestamp | str) -> str:
        ts = _utc(ts)
        for name in ("train", "validation", "holdout"):
            start, end = self.splits[name]
            if start <= ts and (end is None or ts <= end):
                return name
        return "pre_data"


def _utc(ts) -> pd.Timestamp:
    t = pd.Timestamp(ts)
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")


@lru_cache(maxsize=1)
def load_universe() -> UniverseConfig:
    with open(UNIVERSE_CONFIG, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    splits = {}
    for name, (start, end) in cfg["splits"].items():
        splits[name] = (_utc(start), _utc(end) if end else None)

    excluded = set(cfg.get("excluded", []))
    assets: list[Asset] = []
    for asset_class, tickers in cfg.get("etfs", {}).items():
        for ticker, name in tickers.items():
            if ticker in excluded:
                continue
            assets.append(Asset(asset_id=make_asset_id(asset_class, ticker),
                                ticker=ticker, asset_class=asset_class, name=name))
    for ticker, name in cfg.get("crypto", {}).items():
        if ticker in excluded:
            continue
        short = ticker.split("-")[0]
        assets.append(Asset(asset_id=make_asset_id("crypto", short),
                            ticker=ticker, asset_class="crypto", name=name))

    return UniverseConfig(
        start=cfg.get("start", "2005-01-01"),
        splits=splits,
        costs_bps=cfg.get("costs_bps", {}),
        fred=cfg.get("fred", {}),
        equities=cfg.get("equities", {}),
        assets=assets,
        raw=cfg)
