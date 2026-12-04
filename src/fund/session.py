"""PanelSession — der Einstiegspunkt fuer alles, was Daten braucht.

Baut die Merkmale einmal auf (teuer) und gibt danach beliebig viele auf `as_of`
geschnittene Panels aus (billig). Hier sitzt auch der Holdout-Riegel: derselbe
Ort wie der Zeitschnitt, damit ihn kein Desk umgehen kann.
"""
from __future__ import annotations

import pandas as pd

from src.fund.core.panel import Asset, Panel
from src.fund.core.provider import PanelBuilder
from src.fund.guard import holdout_start, log_access
from src.fund.universe import UniverseConfig, load_universe


class PanelSession:
    def __init__(self, providers: list[str] | None = None,
                 allow_holdout: bool = False, universe: list[Asset] | None = None,
                 cfg: UniverseConfig | None = None):
        self.cfg = cfg or load_universe()
        self.universe = universe if universe is not None else self.cfg.assets
        self.allow_holdout = allow_holdout
        self.builder = PanelBuilder(self.universe, self.cfg.start, providers)
        self.capped_calls = 0

    def build(self, verbose: bool = True) -> "PanelSession":
        if verbose:
            n = len(self.universe)
            print(f"Panel bauen: {n} Assets ab {self.cfg.start}")
        self.builder.build(verbose=verbose)
        return self

    @property
    def degraded(self) -> dict[str, str]:
        return self.builder.degraded

    def panel(self, as_of: pd.Timestamp | str) -> Panel:
        ts = pd.Timestamp(as_of)
        ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
        if not self.allow_holdout:
            limit = holdout_start()
            if ts >= limit:
                ts = limit - pd.Timedelta(days=1)
                self.capped_calls += 1
        return self.builder.at(ts)

    def open_holdout(self, reason: str) -> None:
        """Betriebsregel #2 bewusst oeffnen. Zugriff wird protokolliert."""
        self.allow_holdout = True
        log_access(reason)

    def rebalance_dates(self, date_from: str, date_to: str, step: str = "1ME"
                        ) -> pd.DatetimeIndex:
        """Termine, gefiltert gegen den Holdout (verwerfen statt deckeln)."""
        dates = pd.date_range(date_from, date_to, freq=step, tz="UTC")
        if self.allow_holdout:
            return dates
        limit = holdout_start()
        return pd.DatetimeIndex([d for d in dates if d < limit])
