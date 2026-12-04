"""Robustness lab: the platform's core question answered with data:

    "Does this strategy survive data it has never seen?"

Combines the mechanisms of the well-known references:
- Quantopian contest : strict in-sample/out-of-sample split + gates
- QuantConnect       : OOS tracking of published strategies
- PortfolioVisualizer: matrix comparisons across assets/configurations
- QuantStats/pyfolio : Monte Carlo resampling of the trade sequence

Own touch: ONE robustness score 0-100 per agent, from four sub-scores:
  breadth   (0-30): share of symbol×TF cells with a positive OOS return
  retention (0-30): how much IS Sharpe is left OOS (degradation = overfit)
  sample    (0-20): enough OOS trades for statistical significance
  dd_ctrl   (0-20): Monte Carlo P95 drawdown under control

Verdicts: ROBUST (>=70) · MIXED (45-69) · FRAGILE (<45)
          OVERFIT SUSPECTED if IS shines (Sharpe>1) and OOS is negative.
"""
from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

from . import analytics as ana
from . import backtest as bt
from .agents import list_agents, load_agent

MC_RUNS = 400          # Monte-Carlo-Pfade (Trade-Reihenfolge shuffeln)
MAX_AGENTS = 8         # protection against huge grids
MAX_CELLS = 120        # Agenten * Symbole * TFs


def _pnls(ag, recs: list[dict]) -> list[float]:
    return [min(ag.RISK / max(r["risk_frac"], 1e-4), ag.LEV) * r["trade_ret"]
            for r in recs]


def _seg_stats(ag, recs: list[dict], start_balance: float = 5000.0) -> dict:
    """Compact metrics of a trade segment (IS or OOS)."""
    recs = sorted(recs, key=lambda r: r["exit_time"])
    a = ana.compute(recs, ag.RISK, ag.LEV, start_balance)
    pnls = _pnls(ag, recs)
    eq = 1.0
    for p in pnls:
        eq *= (1 + p)
    return {
        "trades": len(recs),
        "return": round((eq - 1) * 100, 2),
        "sharpe": a["sharpe"] if a else None,
    }


def _mc_drawdown(pnls: list[float]) -> dict | None:
    """Shuffle the trade order MC_RUNS times -> drawdown distribution.
    The final result does not depend on order, the PATH (and so the DD) does."""
    if len(pnls) < 5:
        return None
    arr = np.asarray(pnls)
    rng = np.random.default_rng(42)          # deterministic = reproducible
    dds = np.empty(MC_RUNS)
    for i in range(MC_RUNS):
        path = np.cumprod(1 + rng.permutation(arr))
        peak = np.maximum.accumulate(path)
        dds[i] = (path / peak - 1).min()
    return {
        "p50": round(float(np.percentile(dds, 50)) * 100, 2),
        "p95": round(float(np.percentile(dds, 5)) * 100, 2),   # 5. Perzentil = schlimme Pfade
        "worst": round(float(dds.min()) * 100, 2),
    }


def _score(cells: list[dict], is_stats: dict, oos_stats: dict, mc: dict | None) -> dict:
    """Vier Sub-Scores -> Gesamt-Score 0-100 + Verdict."""
    # 1) breadth: share of cells with a positive OOS return
    with_oos = [c for c in cells if c["oos_trades"] > 0]
    breadth_frac = (sum(1 for c in with_oos if c["oos_return"] > 0) / len(with_oos)) if with_oos else 0.0
    s_breadth = 30 * breadth_frac

    # 2) retention: OOS Sharpe relative to IS Sharpe (degradation penalised)
    is_sh, oos_sh = is_stats.get("sharpe"), oos_stats.get("sharpe")
    if is_sh is None or oos_sh is None:
        retention = 0.0
    elif is_sh <= 0:
        retention = 0.5 if (oos_sh or 0) > 0 else 0.0   # IS already weak
    else:
        retention = max(0.0, min(oos_sh / is_sh, 1.0))
    s_retention = 30 * retention

    # 3) Stichprobe: genug OOS-Trades?
    s_sample = 20 * min(1.0, oos_stats.get("trades", 0) / 30)

    # 4) Drawdown-Kontrolle: MC-P95-DD, 25 % = 0 Punkte
    if mc is None:
        s_dd = 0.0
    else:
        s_dd = 20 * max(0.0, 1 - min(abs(mc["p95"]) / 25.0, 1.0))

    total = round(s_breadth + s_retention + s_sample + s_dd, 1)
    if (is_sh or 0) > 1 and (oos_sh is not None and oos_sh < 0):
        verdict = "OVERFIT-SUSPECT"
    elif total >= 70:
        verdict = "ROBUST"
    elif total >= 45:
        verdict = "MIXED"
    else:
        verdict = "FRAGILE"
    return {"total": total, "verdict": verdict,
            "breadth": round(s_breadth, 1), "retention": round(s_retention, 1),
            "sample": round(s_sample, 1), "dd_ctrl": round(s_dd, 1)}


def run_matrix(agent_names: list[str], symbols: list[str], tfs: list[str],
               start: str, end: str, oos_frac: float = 0.3) -> dict:
    """Agent × symbol × TF grid with an IS/OOS split. -> score per agent + cells."""
    if not agent_names or agent_names == ["all"]:
        agent_names = [a["name"] for a in list_agents()]
    agent_names = agent_names[:MAX_AGENTS]
    tfs = [t for t in tfs if t in bt.TF_MS][:4] or ["4h"]
    symbols = symbols[:8] or ["BTCUSDT"]
    if len(agent_names) * len(symbols) * len(tfs) > MAX_CELLS:
        raise ValueError(f"Grid too large (max {MAX_CELLS} cells): use fewer agents/symbols/TFs")

    start_ts, end_ts = bt._bounds(start, end)
    span = end_ts - start_ts
    split_ts = start_ts + span * (1 - oos_frac)       # davor = IS, danach = OOS
    oos_frac = max(0.1, min(oos_frac, 0.5))

    results = []
    for name in agent_names:
        try:
            ag = load_agent(name)
        except Exception:
            continue

        cells: list[dict] = []
        all_is: list[dict] = []
        all_oos: list[dict] = []

        def one(job, _ag=ag):
            sym, tf = job
            _w, trades = bt._simulate_symbol(_ag, sym, tf, start_ts, end_ts)
            return sym, tf, bt._records(trades, sym.upper())

        jobs = [(s, t) for s in symbols for t in tfs]
        with ThreadPoolExecutor(max_workers=8) as ex:
            for res in ex.map(lambda j: bt._safe_one(one, j), jobs):
                if res is None:
                    continue
                sym, tf, recs = res
                split_s = int(split_ts.timestamp())
                is_recs = [r for r in recs if r["entry_time"] < split_s]
                oos_recs = [r for r in recs if r["entry_time"] >= split_s]
                iseg = _seg_stats(ag, is_recs)
                oseg = _seg_stats(ag, oos_recs)
                cells.append({"symbol": sym.upper(), "tf": tf,
                              "is_trades": iseg["trades"], "is_return": iseg["return"],
                              "oos_trades": oseg["trades"], "oos_return": oseg["return"],
                              "oos_sharpe": oseg["sharpe"]})
                all_is.extend(is_recs)
                all_oos.extend(oos_recs)

        is_stats = _seg_stats(ag, all_is)
        oos_stats = _seg_stats(ag, all_oos)
        mc = _mc_drawdown(_pnls(ag, sorted(all_is + all_oos, key=lambda r: r["exit_time"])))
        score = _score(cells, is_stats, oos_stats, mc)
        results.append({"agent": name, "score": score, "is": is_stats, "oos": oos_stats,
                        "mc_dd": mc, "cells": cells})

    results.sort(key=lambda r: -r["score"]["total"])
    return {"start": start, "end": end, "split": str(split_ts.date()),
            "oos_frac": oos_frac, "symbols": [s.upper() for s in symbols],
            "tfs": tfs, "results": results}
