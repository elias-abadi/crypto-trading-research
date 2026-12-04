"""In-memory log of agent signals.

Every signal arriving through the signal API is stored here (with fill info
and status) so the dashboard can show a feed and the chart can place entry
markers. A pure view layer; the paper broker does the execution.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field, asdict


@dataclass
class SignalRecord:
    symbol: str
    side: str
    entry: float
    sl: float | None
    tp: float | None
    size_usd: float
    tf: str
    strategy: str
    score: float | None = None
    reason: str = ""
    candle_time: int | None = None
    status: str = "received"        # "filled" | "rejected"
    fill_px: float | None = None
    detail: str = ""
    received_at: int = field(default_factory=lambda: int(time.time()))


class SignalStore:
    def __init__(self, cap: int = 500) -> None:
        self._items: list[SignalRecord] = []
        self._cap = cap

    def add(self, rec: SignalRecord) -> None:
        self._items.append(rec)
        if len(self._items) > self._cap:
            self._items = self._items[-self._cap:]

    def list(self, symbol: str | None = None) -> list[dict]:
        items = self._items
        if symbol:
            items = [s for s in items if s.symbol == symbol.upper()]
        return [asdict(s) for s in reversed(items)]   # neueste zuerst

    def markers_for(self, symbol: str) -> list[dict]:
        """Only filled entries of the symbol, ascending by candle time."""
        out = []
        for s in self._items:
            if s.symbol == symbol.upper() and s.status == "filled" and s.candle_time:
                out.append(s)
        out.sort(key=lambda s: s.candle_time)
        return [asdict(s) for s in out]


store = SignalStore()
