"""Binance market data: REST history + multi-symbol live feed.

- `fetch_history` loads N candles for a symbol/TF (chart preload, any TF).
- `run_feed` keeps ONE combined WS connection open for ALL watchlist symbols on
  `PRICE_TF` (1m). Every kline updates MarketState + the paper broker
  (mark-to-market, SL/TP) and is broadcast as a `price` message. The chart
  aggregates client-side to the chosen TF.

Reconnect with backoff. Account broadcast throttled (max 1×/s) so that 17 symbols
do not flood the client.
"""
from __future__ import annotations

import asyncio
import json
import time

import httpx
import websockets

from . import config
from .hub import hub
from .market import market
from .paper import broker


def _kline_to_candle(k: list) -> dict:
    return {
        "time": int(k[0]) // 1000,
        "open": float(k[1]),
        "high": float(k[2]),
        "low": float(k[3]),
        "close": float(k[4]),
        "volume": float(k[5]),
        "closed": True,
    }


async def fetch_history(
    symbol: str = config.DEFAULT_SYMBOL,
    interval: str = config.DEFAULT_INTERVAL,
    limit: int = config.HISTORY_LIMIT,
) -> list[dict]:
    params = {"symbol": symbol.upper(), "interval": interval, "limit": limit}
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.get(config.BINANCE_REST, params=params)
        r.raise_for_status()
        rows = r.json()
    return [_kline_to_candle(k) for k in rows]


async def run_feed(symbols: list[str] | None = None) -> None:
    symbols = symbols or config.WATCHLIST
    streams = "/".join(f"{s.lower()}@kline_{config.PRICE_TF}" for s in symbols)
    url = f"{config.BINANCE_WS_COMBINED}?streams={streams}"
    backoff = 1
    last_account = 0.0
    while True:
        try:
            async with websockets.connect(url, ping_interval=20, ping_timeout=20,
                                          max_size=2**22) as ws:
                backoff = 1
                await hub.broadcast({"type": "status", "data": {
                    "feed": "connected", "symbols": len(symbols), "tf": config.PRICE_TF}})
                async for raw in ws:
                    msg = json.loads(raw)
                    data = msg.get("data", msg)
                    k = data.get("k")
                    if not k:
                        continue
                    sym = k["s"]
                    price = float(k["c"])
                    ts = int(k["t"]) // 1000
                    market.update(sym, price, ts)
                    auto_closed = broker.on_price(sym, price, ts)

                    await hub.broadcast({"type": "price", "data": {
                        "symbol": sym, "time": ts,
                        "open": float(k["o"]), "high": float(k["h"]),
                        "low": float(k["l"]), "close": price}})
                    for t in auto_closed:
                        await hub.broadcast({"type": "trade", "data": t})

                    now = time.time()
                    if auto_closed or now - last_account >= 1.0:
                        last_account = now
                        await hub.broadcast({"type": "account", "data": broker.snapshot()})
        except Exception as e:
            await hub.broadcast({"type": "status", "data": {
                "feed": "reconnecting", "error": str(e)[:120]}})
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 30)
