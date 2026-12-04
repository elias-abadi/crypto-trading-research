"""Broadcast hub: distributes live candle updates to all connected WS clients.

One hub per process. The Binance feed pushes updates in (`broadcast`),
every browser client attaches as a WebSocket. The hub also keeps the
last seen candle so that a freshly connected client sees something immediately.
"""
from __future__ import annotations

import asyncio
from typing import Any

from fastapi import WebSocket


class Hub:
    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()
        self._lock = asyncio.Lock()
        self.last_candle: dict[str, Any] | None = None

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        async with self._lock:
            self._clients.add(ws)
        # give a freshly connected client the latest state immediately
        if self.last_candle is not None:
            try:
                await ws.send_json({"type": "candle", "data": self.last_candle})
            except Exception:
                pass

    async def disconnect(self, ws: WebSocket) -> None:
        async with self._lock:
            self._clients.discard(ws)

    async def broadcast(self, message: dict[str, Any]) -> None:
        if message.get("type") == "candle":
            self.last_candle = message["data"]
        async with self._lock:
            targets = list(self._clients)
        dead: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        if dead:
            async with self._lock:
                for ws in dead:
                    self._clients.discard(ws)


hub = Hub()
