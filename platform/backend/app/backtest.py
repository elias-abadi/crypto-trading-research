"""Backtest engine: an agent over a chosen period, one or several symbols.

Uses the IDENTICAL strategy logic as the live agent. The agent is INTERCHANGEABLE:
`agent` name -> `agents.load_agent()` loads any .py file that fulfils the
contract (signals()/simulate()). Default: config.DEFAULT_AGENT.

- `run_backtest`        : one symbol -> candles + markers + trades + equity + stats
- `run_backtest_multi`  : several symbols -> portfolio equity + aggregate stats
                          + per-symbol breakdown + combined trade list

Optional `funded` params -> additional prop-firm evaluation (funded.evaluate).
"""
from __future__ import annotations

import threading
import time as _time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import requests

from . import analytics as ana
from . import equities
from . import funded as fnd
from .agents import load_agent

TF_MS = {"1m": 60_000, "5m": 300_000, "15m": 900_000, "30m": 1_800_000,
         "1h": 3_600_000, "2h": 7_200_000, "4h": 14_400_000, "6h": 21_600_000,
         "8h": 28_800_000, "12h": 43_200_000, "1d": 86_400_000,
         "3d": 259_200_000, "1w": 604_800_000, "1M": 2_592_000_000}

# ---------------- OHLCV cache ----------------
# Repeated backtests (other agent/same period, switching TF back and forth,
# portfolio drill-down) hit the same Binance range. The cache saves the
# network round trip entirely. Key = (symbol, TF, start_ms, end_ms).
_CACHE_MAX = 128
_CACHE_TTL = 600.0                          # 10 min, market data fresh enough for research
_cache: "OrderedDict[tuple, tuple[float, pd.DataFrame]]" = OrderedDict()
_cache_lock = threading.Lock()
# A shared session pool saves TCP/TLS handshakes across many requests.
_session = requests.Session()


def _cache_get(key):
    with _cache_lock:
        hit = _cache.get(key)
        if hit is None:
            return None
        ts, df = hit
        if _time.time() - ts > _CACHE_TTL:
            _cache.pop(key, None)
            return None
        _cache.move_to_end(key)
        return df


def _cache_put(key, df) -> None:
    with _cache_lock:
        _cache[key] = (_time.time(), df)
        _cache.move_to_end(key)
        while len(_cache) > _CACHE_MAX:
            _cache.popitem(last=False)


def clear_cache() -> None:
    with _cache_lock:
        _cache.clear()


# ---------------- data ----------------
def _fetch_range(ag, symbol: str, tf: str, start_ms: int, end_ms: int) -> pd.DataFrame:
    key = (symbol.upper(), tf, start_ms, end_ms)
    cached = _cache_get(key)
    if cached is not None:
        return cached
    # equities/indices -> Yahoo (without tbvol); crypto -> Binance (with tbvol)
    if equities.is_equity(symbol):
        df = equities.fetch_range(symbol, tf, start_ms, end_ms)
        _cache_put(key, df)
        return df
    rows: list = []
    cur = start_ms
    for _ in range(60):
        r = _session.get(ag.BINANCE, params={"symbol": symbol.upper(), "interval": tf,
                         "startTime": cur, "endTime": end_ms, "limit": 1000}, timeout=30)
        r.raise_for_status()
        b = r.json()
        if not b:
            break
        rows.extend(b)
        nxt = b[-1][0] + TF_MS[tf]
        if nxt <= cur or len(b) < 1000:
            break
        cur = nxt
    # Index 9 of the Binance kline = taker buy base volume (market-buy flow),
    # a historically available order-flow proxy for microstructure strategies.
    cols = ["t", "open", "high", "low", "close", "volume",
            "x1", "x2", "x3", "tbvol", "x5", "x6"]
    df = pd.DataFrame(rows, columns=cols)[
        ["t", "open", "high", "low", "close", "volume", "tbvol"]].astype(float)
    df["t"] = pd.to_datetime(df["t"], unit="ms", utc=True)
    df = df.set_index("t").sort_index()
    df = df[~df.index.duplicated(keep="first")]
    _cache_put(key, df)
    return df


def _normalize_signals(df, le, se, slst, tpst, ewma):
    """Convert signals() return values tolerantly into Series.

    AI-converted or foreign agents sometimes return scalars
    (e.g. slst=0.02 instead of a Series) or None; the engine should accept that
    as long as the meaning is unambiguous."""
    import numpy as np
    ix = df.index

    def series(x, fill):
        if isinstance(x, pd.Series):
            return x
        if x is None:
            return pd.Series(fill, ix)
        if np.isscalar(x):
            return pd.Series(x, ix)
        return pd.Series(x, ix)          # ndarray/Liste passender Laenge

    le = series(le, False).fillna(False).astype(bool)
    se = series(se, False).fillna(False).astype(bool)
    slst = series(slst, np.nan).astype(float)
    tpst = series(tpst, np.nan).astype(float)
    ewma = series(ewma, np.nan).astype(float)
    return le, se, slst, tpst, ewma


def _simulate_symbol(ag, symbol: str, tf: str, start_ts, end_ts, params: dict | None = None):
    """-> (window_df, trades_df filtered to window).

    `params` overrides ag.P ONLY for this call (no module mutation;
    the cached agent module stays unchanged)."""
    # Agents with long regime filters (e.g. a 200d SMA on 8h) declare
    # their need themselves via WARMUP_BARS; the default stays 300.
    warm = max(300, int(getattr(ag, "WARMUP_BARS", 300))) * TF_MS[tf]
    df = _fetch_range(ag, symbol, tf, int(start_ts.timestamp() * 1000) - warm,
                      int(end_ts.timestamp() * 1000))
    if len(df) < 60:
        return df.iloc[0:0], df.iloc[0:0]
    p = {**(ag.P or {}), **(params or {})} if params else ag.P
    le, se, slst, tpst, ewma = _normalize_signals(df, *ag.signals(df, p))
    trades = ag.simulate(df, le, se, slst, tpst, ewma)
    if len(trades):
        m = (trades["entry_time"] >= start_ts) & (trades["entry_time"] <= end_ts)
        trades = trades[m].reset_index(drop=True)
    win = df[(df.index >= start_ts) & (df.index <= end_ts)]
    return win, trades


# ---------------- Bausteine ----------------
def _records(trades_df, symbol: str) -> list[dict]:
    out = []
    for t in trades_df.itertuples():
        out.append({
            "symbol": symbol, "side": t.side,
            "entry_time": int(pd.Timestamp(t.entry_time).timestamp()),
            "exit_time": int(pd.Timestamp(t.exit_time).timestamp()),
            "entry_px": float(t.entry_px), "stop_px": float(t.stop_px),
            "target_px": float(t.target_px), "risk_frac": float(t.risk_frac),
            "trade_ret": float(t.trade_ret), "exit_reason": str(t.exit_reason),
        })
    return out


def _curve_and_stats(ag, recs: list[dict], start_balance: float, start_time: int):
    """recs already sorted by exit_time. -> (equity_curve, stats)."""
    equity = peak = start_balance
    maxdd = 0.0
    curve = [{"time": start_time, "value": round(start_balance, 2)}]
    wins = 0
    gross_win = gross_loss = 0.0
    pnls: list[float] = []
    for r in recs:
        pos = min(ag.RISK / max(r["risk_frac"], 1e-4), ag.LEV)
        pnl = pos * r["trade_ret"]
        pnls.append(pnl)
        equity *= (1 + pnl)
        peak = max(peak, equity)
        maxdd = min(maxdd, equity / peak - 1)
        # Lightweight Charts requires strictly ascending times: if several trades
        # exit in the same candle (portfolio!), replace the last point instead of appending.
        if curve[-1]["time"] == r["exit_time"]:
            curve[-1] = {"time": r["exit_time"], "value": round(equity, 2)}
        else:
            curve.append({"time": r["exit_time"], "value": round(equity, 2)})
        if r["trade_ret"] > 0:
            wins += 1
            gross_win += r["trade_ret"]
        else:
            gross_loss += abs(r["trade_ret"])
    n = len(recs)
    losses = n - wins
    stats = {
        "trades": n,
        "win_rate": round(wins / n * 100, 1) if n else 0.0,
        "total_return": round((equity / start_balance - 1) * 100, 2),
        "end_equity": round(equity, 2),
        "max_dd": round(maxdd * 100, 2),
        "profit_factor": round(gross_win / gross_loss, 2) if gross_loss > 0 else None,
        "avg_win": round(gross_win / wins * 100, 2) if wins else 0.0,
        "avg_loss": round(gross_loss / losses * 100, 2) if losses else 0.0,
        "avg_trade": round(sum(pnls) / n * 100, 3) if n else 0.0,   # Erwartungswert %/Trade
    }
    return curve, stats


def _markers(recs: list[dict]) -> list[dict]:
    m = []
    for r in recs:
        is_long = r["side"] == "Long"
        m.append({"time": r["entry_time"], "position": "belowBar" if is_long else "aboveBar",
                  "color": "#3fb950" if is_long else "#f85149",
                  "shape": "arrowUp" if is_long else "arrowDown", "text": r["side"]})
        m.append({"time": r["exit_time"], "position": "aboveBar" if is_long else "belowBar",
                  "color": "#666666", "shape": "circle", "text": r["exit_reason"][:1]})
    m.sort(key=lambda x: x["time"])
    return m


def _trade_dicts(ag, recs: list[dict]) -> list[dict]:
    out = []
    for r in recs:
        pos = min(ag.RISK / max(r["risk_frac"], 1e-4), ag.LEV)
        entry, stop, target = r["entry_px"], r["stop_px"], r["target_px"]
        ret, reason = r["trade_ret"], r["exit_reason"]
        is_long = r["side"] == "Long"
        # reconstruct the exit price (stop/target exact, otherwise from the net return)
        if reason == "stop":
            exit_px = stop
        elif reason == "target":
            exit_px = target
        else:
            g = ret + ag.COST
            exit_px = entry * (1 + g) if is_long else entry / (1 + g)
        risk_dist = abs(entry - stop)
        rr = round(abs(target - entry) / risk_dist, 2) if risk_dist > 0 else None
        out.append({
            "symbol": r["symbol"], "side": r["side"],
            "entry_time": r["entry_time"], "exit_time": r["exit_time"],
            "entry": round(entry, 6), "exit": round(exit_px, 6),
            "stop": round(stop, 6), "target": round(target, 6),
            "exit_reason": reason, "rr": rr,
            "duration_h": round((r["exit_time"] - r["entry_time"]) / 3600, 1),
            "ret_pct": round(ret * 100, 2),
            "pnl_pct": round(pos * ret * 100, 2),
        })
    return out


def _candles(win) -> list[dict]:
    return [{"time": int(ix.timestamp()), "open": float(o), "high": float(h),
             "low": float(l), "close": float(c), "volume": float(v)}
            for ix, o, h, l, c, v in zip(win.index, win["open"], win["high"],
                                         win["low"], win["close"], win["volume"])]


# ---------------- Public ----------------
def _safe_one(fn, sym):
    """One symbol may fail (e.g. newly listed) without killing the run."""
    try:
        return fn(sym)
    except Exception:
        return None


def _bounds(start: str, end: str):
    start_ts = pd.Timestamp(start, tz="UTC")
    end_ts = pd.Timestamp(end, tz="UTC") + pd.Timedelta(days=1)   # 'to' inclusive
    if end_ts <= start_ts:
        raise ValueError("'to' must be after 'from'")
    return start_ts, end_ts


def _buy_hold_pct(win) -> float | None:
    """Benchmark: buy & hold over the window (close to close)."""
    if len(win) < 2:
        return None
    return round((float(win["close"].iloc[-1]) / float(win["close"].iloc[0]) - 1) * 100, 2)


def _agent_indicator(ag, symbol: str, tf: str, start_ts, end_ts,
                     params: dict | None) -> dict | None:
    """Optional agent hook: `indicator(df, P) -> pd.Series` (0..1 or similar).

    Makes the strategy's INNER VIEW visible, e.g. the analog consensus
    of the pattern matcher as a subpane below the chart. If the hook is missing
    or raises, there is simply no indicator (no error)."""
    fn = getattr(ag, "indicator", None)
    if fn is None:
        return None
    try:
        warm = 300 * TF_MS[tf]
        df = _fetch_range(ag, symbol, tf, int(start_ts.timestamp() * 1000) - warm,
                          int(end_ts.timestamp() * 1000))
        p = {**(ag.P or {}), **(params or {})} if params else ag.P
        s = fn(df, p)
        s = s[(s.index >= start_ts) & (s.index <= end_ts)].dropna()
        name = str(getattr(ag, "INDICATOR_NAME", "agent"))
        return {"name": name,
                "points": [{"time": int(ix.timestamp()), "value": round(float(v), 4)}
                           for ix, v in s.items()]}
    except Exception:
        return None


def run_backtest(symbol: str, tf: str, start: str, end: str,
                 start_balance: float = 5000.0, agent: str | None = None,
                 funded: dict | None = None, params: dict | None = None) -> dict:
    if tf not in TF_MS:
        raise ValueError(f"Timeframe {tf} not supported")
    ag = load_agent(agent)
    start_ts, end_ts = _bounds(start, end)
    win, trades = _simulate_symbol(ag, symbol, tf, start_ts, end_ts, params)
    if len(win) < 1:
        raise ValueError("not enough data in the period")
    recs = _records(trades, symbol.upper())
    recs_exit = sorted(recs, key=lambda r: r["exit_time"])
    curve, stats = _curve_and_stats(ag, recs_exit, start_balance, int(start_ts.timestamp()))
    out = {"mode": "single", "symbol": symbol.upper(), "tf": tf, "start": start, "end": end,
           "candles": _candles(win), "markers": _markers(recs), "equity": curve,
           "trades": _trade_dicts(ag, recs), "stats": stats,
           "analytics": ana.compute(recs_exit, ag.RISK, ag.LEV, start_balance),
           "buy_hold_pct": _buy_hold_pct(win),
           "params_override": bool(params),
           "strategy": getattr(ag, "__name__", "agent").replace("_lab_agent_", "")}
    ind = _agent_indicator(ag, symbol, tf, start_ts, end_ts, params)
    if ind:
        out["agent_indicator"] = ind
    if funded and recs_exit:
        out["funded"] = fnd.evaluate(recs_exit, funded, ag.RISK)
        if funded.get("campaign"):
            out["funded"]["campaign"] = fnd.campaign(recs_exit, funded, ag.RISK)
    return out


def run_backtest_multi(symbols: list[str], tf: str, start: str, end: str,
                       start_balance: float = 5000.0, agent: str | None = None,
                       funded: dict | None = None, params: dict | None = None) -> dict:
    if tf not in TF_MS:
        raise ValueError(f"Timeframe {tf} not supported")
    ag = load_agent(agent)
    start_ts, end_ts = _bounds(start, end)
    start_time = int(start_ts.timestamp())

    bh: list[float] = []

    def _one(sym: str):
        win, trades = _simulate_symbol(ag, sym, tf, start_ts, end_ts, params)
        recs = _records(trades, sym.upper())
        recs_exit = sorted(recs, key=lambda r: r["exit_time"])
        _c, s = _curve_and_stats(ag, recs_exit, start_balance, start_time)
        b = _buy_hold_pct(win)
        if b is not None:
            bh.append(b)
        return sym.upper(), recs, {
            "symbol": sym.upper(), "trades": s["trades"], "return": s["total_return"],
            "win_rate": s["win_rate"], "max_dd": s["max_dd"],
            "pnl": round(s["end_equity"] - start_balance, 2),
        }

    # symbols in parallel (fetch is I/O-bound); order does not matter, sorted later.
    all_recs: list[dict] = []
    per_symbol: list[dict] = []
    workers = min(8, max(1, len(symbols)))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for res in ex.map(lambda s: _safe_one(_one, s), symbols):
            if res is None:
                continue
            _sym, recs, row = res
            per_symbol.append(row)
            all_recs.extend(recs)

    all_exit = sorted(all_recs, key=lambda r: r["exit_time"])
    curve, stats = _curve_and_stats(ag, all_exit, start_balance, start_time)
    stats["symbols"] = len([p for p in per_symbol if p["trades"] > 0])
    per_symbol.sort(key=lambda p: p["return"], reverse=True)
    all_entry = sorted(all_recs, key=lambda r: r["entry_time"])
    out = {"mode": "portfolio", "symbols": [s.upper() for s in symbols], "tf": tf,
           "start": start, "end": end, "equity": curve, "stats": stats,
           "per_symbol": per_symbol, "trades": _trade_dicts(ag, all_entry),
           "analytics": ana.compute(all_exit, ag.RISK, ag.LEV, start_balance),
           "buy_hold_pct": round(sum(bh) / len(bh), 2) if bh else None,
           "params_override": bool(params),
           "strategy": getattr(ag, "__name__", "agent").replace("_lab_agent_", "")}
    if funded and all_exit:
        out["funded"] = fnd.evaluate(all_exit, funded, ag.RISK)
        if funded.get("campaign"):
            out["funded"]["campaign"] = fnd.campaign(all_exit, funded, ag.RISK)
    return out


def tf_scan(symbols: list[str], tfs: list[str], start: str, end: str,
            start_balance: float = 5000.0, agent: str | None = None) -> dict:
    """TF robustness: same strategy + same period over several
    timeframes. The core question of the research project: does the edge hold only on
    one TF (overfitting suspected) or across neighbouring TFs (robust)?"""
    ag = load_agent(agent)
    start_ts, end_ts = _bounds(start, end)
    st = int(start_ts.timestamp())
    rows: list[dict] = []
    for tf in tfs:
        if tf not in TF_MS:
            continue

        def one(sym: str, _tf: str = tf):
            _w, tr = _simulate_symbol(ag, sym, _tf, start_ts, end_ts)
            return _records(tr, sym.upper())

        all_recs: list[dict] = []
        with ThreadPoolExecutor(max_workers=min(8, max(1, len(symbols)))) as ex:
            for recs in ex.map(lambda s: _safe_one(one, s), symbols):
                if recs:
                    all_recs.extend(recs)
        recs_exit = sorted(all_recs, key=lambda r: r["exit_time"])
        _c, s = _curve_and_stats(ag, recs_exit, start_balance, st)
        a = ana.compute(recs_exit, ag.RISK, ag.LEV, start_balance)
        rows.append({"tf": tf, "trades": s["trades"], "return": s["total_return"],
                     "win_rate": s["win_rate"], "max_dd": s["max_dd"],
                     "sharpe": a["sharpe"] if a else None})
    return {"agent": getattr(ag, "__name__", "agent").replace("_lab_agent_", ""),
            "symbols": [s.upper() for s in symbols], "start": start, "end": end,
            "tfs": rows}


def leaderboard(symbols: list[str], tf: str, start: str, end: str,
                start_balance: float = 5000.0) -> dict:
    """Rank all available agents on an identical selection/period.

    Core feature of the test environment: same data, same costs, same
    period; only the strategy varies. Broken agents are skipped
    instead of killing the run. Sorting: Sharpe descending (None last)."""
    from . import agents as ag_mod
    if tf not in TF_MS:
        raise ValueError(f"Timeframe {tf} not supported")
    start_ts, end_ts = _bounds(start, end)
    st = int(start_ts.timestamp())

    rows: list[dict] = []
    for meta in ag_mod.list_agents():
        name = meta["name"]
        try:
            ag = load_agent(name)
        except Exception:
            continue

        def one(sym: str, _ag=ag):
            _w, tr = _simulate_symbol(_ag, sym, tf, start_ts, end_ts)
            return _records(tr, sym.upper())

        all_recs: list[dict] = []
        try:
            with ThreadPoolExecutor(max_workers=min(8, max(1, len(symbols)))) as ex:
                for recs in ex.map(lambda s: _safe_one(one, s), symbols):
                    if recs:
                        all_recs.extend(recs)
        except Exception:
            continue
        recs_exit = sorted(all_recs, key=lambda r: r["exit_time"])
        _c, s = _curve_and_stats(ag, recs_exit, start_balance, st)
        a = ana.compute(recs_exit, ag.RISK, ag.LEV, start_balance)
        rows.append({
            "agent": name, "trades": s["trades"], "return": s["total_return"],
            "win_rate": s["win_rate"], "max_dd": s["max_dd"],
            "profit_factor": s["profit_factor"],
            "sharpe": a["sharpe"] if a else None,
            "expectancy_r": a["expectancy_r"] if a else None,
        })

    rows.sort(key=lambda r: (r["sharpe"] is None, -(r["sharpe"] or 0)))
    return {"tf": tf, "symbols": [s.upper() for s in symbols],
            "start": start, "end": end, "rows": rows}


def _weekly_returns(curve: list[dict]) -> pd.Series:
    """Weekly returns from an equity curve (for correlation/Sharpe)."""
    if len(curve) < 3:
        return pd.Series(dtype=float)
    s = pd.Series([p["value"] for p in curve],
                  index=pd.to_datetime([p["time"] for p in curve], unit="s"))
    w = s.resample("W").last().ffill()
    return w.pct_change().dropna()


def combo(agent_names: list, symbols: list[str], tf: str, start: str, end: str,
          start_balance: float = 5000.0, funded: dict | None = None,
          risk_scale: float = 1.0) -> dict:
    """Strategy portfolio: 2-4 agents combined on an identical selection.

    Diversification is the only free lunch: uncorrelated strategies
    smooth the curve, same return with a smaller drawdown. Every trade
    keeps its agent's risk sizing; all trade the same account.

    Multi-TF / multi-universe: an entry may be "name@tf" (e.g.
    trend_pocket@8h) or a dict {agent, tf, symbols}; then the
    agent runs on ITS timeframe/universe instead of the request selection.
    Strategies live on different TFs and markets; a portfolio
    has to handle that. `risk_scale` scales all position sizes linearly
    (a risk dial without changing the strategy)."""
    specs = []
    seen = set()
    for entry in agent_names:
        if isinstance(entry, dict):
            base = str(entry.get("agent", ""))
            ag_tf = str(entry.get("tf") or tf)
            ag_syms = [s.upper() for s in (entry.get("symbols") or [])] or None
        else:
            base, _, ag_tf = str(entry).partition("@")
            ag_tf, ag_syms = ag_tf or tf, None
        label = f"{base}@{ag_tf}" + (f"×{len(ag_syms)}" if ag_syms else "")
        if not base or label in seen:
            continue
        seen.add(label)
        specs.append((base, ag_tf, ag_syms, label))
    specs = specs[:4]
    if len(specs) < 2:
        raise ValueError("mindestens 2 Agenten kombinieren")
    if tf not in TF_MS:
        raise ValueError(f"Timeframe {tf} not supported")
    start_ts, end_ts = _bounds(start, end)
    st = int(start_ts.timestamp())
    rs = max(0.1, min(float(risk_scale), 5.0))

    per_agent = []
    tagged: list[tuple] = []                    # (ag, rec) for the combined curve
    weekly: dict[str, pd.Series] = {}
    for base, ag_tf, ag_syms, label in specs:
        if ag_tf not in TF_MS:
            raise ValueError(f"Timeframe {ag_tf} (agent {base}) not supported")
        ag = load_agent(base)
        syms = ag_syms or symbols

        def one(sym: str, _ag=ag, _tf=ag_tf):
            _w, tr = _simulate_symbol(_ag, sym, _tf, start_ts, end_ts)
            return _records(tr, sym.upper())

        recs: list[dict] = []
        with ThreadPoolExecutor(max_workers=min(8, max(1, len(syms)))) as ex:
            for rr in ex.map(lambda s: _safe_one(one, s), syms):
                if rr:
                    recs.extend(rr)
        recs.sort(key=lambda r: r["exit_time"])
        curve, stats = _curve_and_stats(ag, recs, start_balance, st)
        a = ana.compute(recs, ag.RISK, ag.LEV, start_balance)
        weekly[label] = _weekly_returns(curve)
        per_agent.append({"agent": label, "trades": stats["trades"],
                          "return": stats["total_return"], "max_dd": stats["max_dd"],
                          "sharpe": a["sharpe"] if a else None})
        tagged.extend((ag, r) for r in recs)
    agent_labels = [s[3] for s in specs]

    # ---- combined curve (each trade with its agent's sizing) ----
    tagged.sort(key=lambda t: t[1]["exit_time"])
    equity = peak = start_balance
    maxdd = 0.0
    wins = 0
    curve = [{"time": st, "value": round(start_balance, 2)}]
    for ag, r in tagged:
        pos = min(ag.RISK * rs / max(r["risk_frac"], 1e-4), ag.LEV)
        equity *= (1 + pos * r["trade_ret"])
        peak = max(peak, equity)
        maxdd = min(maxdd, equity / peak - 1)
        if r["trade_ret"] > 0:
            wins += 1
        if curve[-1]["time"] == r["exit_time"]:
            curve[-1] = {"time": r["exit_time"], "value": round(equity, 2)}
        else:
            curve.append({"time": r["exit_time"], "value": round(equity, 2)})
    n = len(tagged)
    wk = _weekly_returns(curve)
    sharpe = round(float(wk.mean() / wk.std() * (52 ** 0.5)), 2) if len(wk) > 2 and wk.std() > 0 else None

    # ---- correlation matrix of weekly returns ----
    dfw = pd.DataFrame(weekly).dropna(how="all")
    corr = dfw.corr().round(2)
    corr_rows = [{"agent": a1, **{a2: (None if pd.isna(corr.loc[a1, a2]) else float(corr.loc[a1, a2]))
                                  for a2 in corr.columns}} for a1 in corr.index]

    out = {"agents": agent_labels, "tf": tf, "start": start, "end": end,
           "risk_scale": rs,
           "per_agent": per_agent, "equity": curve,
           "combined": {"trades": n, "win_rate": round(wins / n * 100, 1) if n else 0.0,
                        "return": round((equity / start_balance - 1) * 100, 2),
                        "max_dd": round(maxdd * 100, 2), "sharpe": sharpe},
           "correlation": corr_rows}
    if funded and tagged:
        # every trade carries its agent's risk; funded.evaluate reads r["risk"].
        recs = [{**r, "risk": ag.RISK * rs} for ag, r in tagged]
        out["funded"] = fnd.evaluate(recs, funded, 0.005)
        if funded.get("campaign"):
            out["funded"]["campaign"] = fnd.campaign(recs, funded, 0.005)
    return out
