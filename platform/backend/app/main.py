"""FastAPI app: live price pipe, paper broker, signal API, static frontend.

Endpoints: see the routes below. WS /ws/stream broadcasts:
    price | account | trade | signal | status
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import agents
from . import ai_convert
from . import backtest as bt
from . import builder
from . import config
from . import equities
from . import robust
from .agent_signals import SignalRecord, store
from .binance_feed import fetch_history, run_feed
from .hub import hub
from .paper import broker

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    # multi-symbol feed (whole watchlist) as a background task
    task = asyncio.create_task(run_feed(config.WATCHLIST))
    yield
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


app = FastAPI(title="Crypto Agent Lab", lifespan=lifespan)


@app.get("/api/health")
async def health() -> dict:
    return {"status": "ok", "symbols": len(config.WATCHLIST), "price_tf": config.PRICE_TF}


@app.get("/api/symbols")
async def symbols() -> dict:
    return {"symbols": config.WATCHLIST, "intervals": config.intervals_sorted(),
            "stocks": config.STOCKS, "indices": config.INDICES}


@app.get("/api/agents")
async def agent_list() -> dict:
    return {"agents": agents.list_agents(), "default": config.DEFAULT_AGENT,
            "presets": config.FUNDED_PRESETS}


@app.post("/api/agents/reload")
async def agent_reload() -> dict:
    agents.clear_cache()
    return {"agents": agents.list_agents()}


class AgentUpload(BaseModel):
    name: str            # file name without .py
    code: str            # Python-Quelltext


@app.post("/api/agents/upload")
async def agent_upload(payload: AgentUpload) -> dict:
    import re
    name = Path(payload.name).stem
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", name):
        raise HTTPException(status_code=400,
                            detail="Name: letters/digits/underscore only, max 64")

    code = payload.code
    ai_converted = False
    if "def signals" not in code:
        # No contract of its own -> the AI tries to translate the contained trading logic
        # (whatever the format/framework) into signals(df, P).
        if not config.GROQ_API_KEY:
            raise HTTPException(status_code=400,
                detail="No agent found: the file needs signals(df, P). "
                       "AI conversion not available: GROQ_API_KEY is "
                       "not set (set the environment variable + restart the server).")
        try:
            code = await run_in_threadpool(ai_convert.convert_to_contract, payload.code)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=f"AI conversion failed: {e}")
        if "def signals" not in code:
            raise HTTPException(status_code=400,
                detail="AI conversion produced no valid agent (missing signals()). "
                       "Check the original code or phrase it differently.")
        ai_converted = True

    try:
        compile(code, f"{name}.py", "exec")   # syntax check without execution
    except SyntaxError as e:
        if ai_converted:
            raise HTTPException(status_code=400,
                detail=f"AI conversion produced invalid code (line {e.lineno}: "
                       f"{e.msg}). Upload again or adjust the original.")
        raise HTTPException(status_code=400, detail=f"Syntaxfehler Zeile {e.lineno}: {e.msg}")

    dest_dir = Path(config.AGENTS_DIR) / "agents"
    dest_dir.mkdir(parents=True, exist_ok=True)
    (dest_dir / f"{name}.py").write_text(code, encoding="utf-8")
    agents.clear_cache()
    # detection report: what does the file bring itself, what does the lab add?
    detected = {
        "signals": True,
        "simulate": "def simulate" in code,     # False -> Standard-Simulator
        "params_P": "P =" in code or "P=" in code,
        "risk": "RISK" in code,
        "watchlist": "WATCHLIST" in code,
        "ai_converted": ai_converted,
    }
    return {"status": "ok", "name": name, "detected": detected,
            "agents": agents.list_agents()}


@app.get("/api/history")
async def history(
    symbol: str = config.DEFAULT_SYMBOL,
    interval: str = config.DEFAULT_INTERVAL,
    limit: int = config.HISTORY_LIMIT,
) -> dict:
    if interval not in config.ALLOWED_INTERVALS:
        interval = config.DEFAULT_INTERVAL
    if equities.is_equity(symbol):
        candles = await run_in_threadpool(equities.fetch_history, symbol, interval,
                                          min(limit, 1000))
        return {"symbol": symbol.upper(), "interval": interval, "candles": candles,
                "source": "yahoo", "live": False}
    candles = await fetch_history(symbol, interval, min(limit, 1000))
    return {"symbol": symbol.upper(), "interval": interval, "candles": candles,
            "source": "binance", "live": True}


class OrderIn(BaseModel):
    symbol: str = config.DEFAULT_SYMBOL
    side: str            # "long" | "short"
    size_usd: float
    sl: float | None = None
    tp: float | None = None
    source: str = "manual"


class ResetIn(BaseModel):
    start_balance: float | None = None


@app.get("/api/account")
async def account() -> dict:
    return broker.snapshot()


@app.get("/api/trades")
async def trades() -> dict:
    return {"trades": [asdict(t) for t in broker.trades]}


@app.get("/api/equity")
async def equity() -> dict:
    return {"curve": broker.equity_curve}


@app.post("/api/orders")
async def place_order(order: OrderIn) -> dict:
    try:
        result = broker.place_order(order.symbol, order.side, order.size_usd,
                                    order.sl, order.tp, order.source)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await hub.broadcast({"type": "account", "data": broker.snapshot()})
    return result


@app.post("/api/positions/{symbol}/close")
async def close_position(symbol: str) -> dict:
    result = broker.close_position(symbol, reason="manual")
    if result is None:
        raise HTTPException(status_code=404, detail=f"no open position in {symbol}")
    await hub.broadcast({"type": "account", "data": broker.snapshot()})
    await hub.broadcast({"type": "trade", "data": result})
    return result


@app.post("/api/reset")
async def reset(payload: ResetIn) -> dict:
    broker.reset(payload.start_balance)
    await hub.broadcast({"type": "account", "data": broker.snapshot()})
    return broker.snapshot()


class SignalIn(BaseModel):
    symbol: str
    side: str                    # "long" | "short"
    entry: float
    sl: float | None = None
    tp: float | None = None
    size_usd: float
    tf: str = config.DEFAULT_INTERVAL
    strategy: str = "unknown"
    score: float | None = None
    reason: str = ""
    candle_time: int | None = None


@app.get("/api/signals")
async def signals(symbol: str | None = None) -> dict:
    return {"signals": store.list(symbol)}


@app.get("/api/markers")
async def markers(symbol: str = config.DEFAULT_SYMBOL) -> dict:
    return {"symbol": symbol.upper(), "markers": store.markers_for(symbol)}


@app.post("/api/v1/signals")
async def submit_signal(sig: SignalIn, x_api_key: str = Header(default="")) -> dict:
    if x_api_key != config.API_KEY:
        raise HTTPException(status_code=401, detail="ungueltiger API-Key")

    rec = SignalRecord(
        symbol=sig.symbol.upper(), side=sig.side.lower(), entry=sig.entry, sl=sig.sl,
        tp=sig.tp, size_usd=sig.size_usd, tf=sig.tf, strategy=sig.strategy,
        score=sig.score, reason=sig.reason, candle_time=sig.candle_time,
    )
    try:
        result = broker.place_order(sig.symbol, sig.side, sig.size_usd, sig.sl, sig.tp,
                                    source="agent")
        rec.status = "filled"
        rec.fill_px = result["fill_px"]
    except ValueError as e:
        rec.status = "rejected"
        rec.detail = str(e)

    store.add(rec)
    await hub.broadcast({"type": "signal", "data": asdict(rec)})
    await hub.broadcast({"type": "account", "data": broker.snapshot()})
    if rec.status == "rejected":
        raise HTTPException(status_code=400, detail=rec.detail)
    return {"status": rec.status, "fill_px": rec.fill_px, "signal": asdict(rec)}


class BacktestIn(BaseModel):
    symbols: list[str] = [config.DEFAULT_SYMBOL]
    tf: str = config.DEFAULT_INTERVAL
    start: str                       # "YYYY-MM-DD"
    end: str                         # "YYYY-MM-DD" (inklusiv)
    start_balance: float = 5000.0
    agent: str | None = None         # agent file name (without .py); None = default
    funded: dict | None = None       # prop-firm params -> additional evaluation
    params: dict | None = None       # P override only for this run (tuning)


@app.post("/api/backtest")
async def backtest(req: BacktestIn) -> dict:
    if req.tf not in config.ALLOWED_INTERVALS:
        raise HTTPException(status_code=400, detail=f"TF {req.tf} not allowed")
    syms = [s.upper() for s in req.symbols] or [config.DEFAULT_SYMBOL]
    try:
        if len(syms) == 1:
            return await run_in_threadpool(bt.run_backtest, syms[0], req.tf,
                                           req.start, req.end, req.start_balance,
                                           req.agent, req.funded, req.params)
        return await run_in_threadpool(bt.run_backtest_multi, syms, req.tf,
                                       req.start, req.end, req.start_balance,
                                       req.agent, req.funded, req.params)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Backtest error: {e}")


class TfScanIn(BaseModel):
    symbols: list[str] = [config.DEFAULT_SYMBOL]
    start: str
    end: str
    agent: str | None = None
    tfs: list[str] = ["1h", "2h", "4h", "6h", "12h", "1d"]


@app.post("/api/tfscan")
async def tfscan(req: TfScanIn) -> dict:
    # only allowed TFs, no sub-30m scans (data volume), max 8
    tfs = [t for t in req.tfs
           if t in config.ALLOWED_INTERVALS and config.TF_SECONDS.get(t, 0) >= 1800][:8]
    tfs.sort(key=lambda t: config.TF_SECONDS[t])
    if not tfs:
        raise HTTPException(status_code=400, detail="no valid TFs (min 30m)")
    syms = [s.upper() for s in req.symbols] or [config.DEFAULT_SYMBOL]
    try:
        return await run_in_threadpool(bt.tf_scan, syms, tfs, req.start, req.end,
                                       5000.0, req.agent)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"TF scan error: {e}")


class BuilderIn(BaseModel):
    name: str = ""
    indicator: str = "rsi"
    mode: str = "meanrev"            # meanrev | momentum
    direction: str = "both"          # both | long | short
    period: int | None = None
    period2: int | None = None
    level: float | None = None
    level_short: float | None = None
    filter: str = "ema200"           # none | ema200 | sma200 | adx25
    sl_atr: float = 2.0
    rr: float = 2.0
    bias_ema: int = 50


@app.post("/api/builder")
async def builder_create(req: BuilderIn) -> dict:
    try:
        name = builder.save(req.model_dump())
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except SyntaxError as e:
        raise HTTPException(status_code=500, detail=f"Generator error: {e}")
    agents.clear_cache()
    try:
        agents.load_agent(name)      # sofort validieren
    except ValueError as e:
        raise HTTPException(status_code=500, detail=f"Generierter Agent ungueltig: {e}")
    return {"status": "ok", "name": name, "agents": agents.list_agents()}


@app.get("/api/agents/{name}/params")
async def agent_params(name: str) -> dict:
    try:
        ag = agents.load_agent(name)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    p = getattr(ag, "P", {}) or {}
    # offer only JSON-serialisable, numeric parameters
    clean = {k: v for k, v in p.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
    return {"name": name, "params": clean}


class LeaderboardIn(BaseModel):
    symbols: list[str] = [config.DEFAULT_SYMBOL]
    tf: str = config.DEFAULT_INTERVAL
    start: str
    end: str


@app.post("/api/leaderboard")
async def leaderboard(req: LeaderboardIn) -> dict:
    if req.tf not in config.ALLOWED_INTERVALS:
        raise HTTPException(status_code=400, detail=f"TF {req.tf} not allowed")
    syms = [s.upper() for s in req.symbols] or [config.DEFAULT_SYMBOL]
    try:
        return await run_in_threadpool(bt.leaderboard, syms, req.tf, req.start, req.end)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Leaderboard error: {e}")


class PortfolioIn(BaseModel):
    agents: list[str | dict]         # 2-4 agents: "name", "name@tf" or
    #                                  {agent, tf, symbols} (eigenes Universum)
    symbols: list[str] = [config.DEFAULT_SYMBOL]
    tf: str = config.DEFAULT_INTERVAL
    start: str
    end: str
    funded: dict | None = None       # prop-firm check for the combination too
    risk_scale: float = 1.0          # linear risk dial (0.1 .. 5)


@app.post("/api/portfolio")
async def portfolio_combo(req: PortfolioIn) -> dict:
    if req.tf not in config.ALLOWED_INTERVALS:
        raise HTTPException(status_code=400, detail=f"TF {req.tf} not allowed")
    syms = [s.upper() for s in req.symbols] or [config.DEFAULT_SYMBOL]
    try:
        return await run_in_threadpool(bt.combo, req.agents, syms, req.tf,
                                       req.start, req.end, 5000.0, req.funded,
                                       req.risk_scale)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Portfolio error: {e}")


class RobustIn(BaseModel):
    agents: list[str] = ["all"]      # ["all"] = all available (max 8)
    symbols: list[str] = [config.DEFAULT_SYMBOL]
    tfs: list[str] = ["1h", "4h", "1d"]
    start: str
    end: str
    oos_frac: float = 0.3            # letzte 30 % = Out-of-Sample


@app.post("/api/robust")
async def robust_matrix(req: RobustIn) -> dict:
    syms = [s.upper() for s in req.symbols] or [config.DEFAULT_SYMBOL]
    try:
        return await run_in_threadpool(robust.run_matrix, req.agents, syms, req.tfs,
                                       req.start, req.end, req.oos_frac)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Robustness error: {e}")


@app.websocket("/ws/stream")
async def ws_stream(ws: WebSocket) -> None:
    await hub.connect(ws)
    try:
        while True:
            # nothing meaningful is received from the client; keep the connection open.
            await ws.receive_text()
    except WebSocketDisconnect:
        await hub.disconnect(ws)
    except Exception:
        await hub.disconnect(ws)


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


# static assets (in case CSS/JS are split out later)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
