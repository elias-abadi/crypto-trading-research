"""Current market state: last known price per symbol.

The Binance feed writes here, the paper broker reads here for fills and
mark-to-market. Deliberately a simple in-memory store (single process).
"""
from __future__ import annotations


class MarketState:
    def __init__(self) -> None:
        self._prices: dict[str, float] = {}
        self._times: dict[str, int] = {}

    def update(self, symbol: str, price: float, time: int) -> None:
        self._prices[symbol.upper()] = price
        self._times[symbol.upper()] = time

    def get_price(self, symbol: str) -> float | None:
        return self._prices.get(symbol.upper())

    def get_time(self, symbol: str) -> int | None:
        return self._times.get(symbol.upper())


market = MarketState()
