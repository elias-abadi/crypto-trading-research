"""One run = one hypothesis × strategy family × timeframe, fully
tested and logged. Batch mode, not a continuous process.

Steps per strategy in the family:
1. Walk-forward on the train segment (selection per fold, stitch the OOS curve)
2. Gates: minimum trade count, OOS Sharpe > 0
3. Sensitivity check (±10% parameters) on train
4. Deflated Sharpe against the cumulative trial count from the DB
5. Only if everything passes: ONE pass on validation (no re-optimisation!)
6. Log everything, rejections included.

Usage:
    python -m src.agent.run --hypothesis "..." --family trend --timeframe 4h
"""
import argparse
import json
import uuid
from datetime import datetime, timezone

import pandas as pd

from src.backtest.engine import PERIODS_PER_YEAR, run_backtest
from src.backtest.walkforward import walk_forward
from src.agent.artifacts import write_run_artifact
from src.config import load_config
from src.data.fetch import fetch_ohlcv
from src.data.splits import get_segment, split_bounds
from src.logdb import runlog
from src.metrics.core import max_drawdown, sharpe
from src.metrics.deflated_sharpe import deflated_sharpe
from src.metrics.sensitivity import sensitivity_check
from src.metrics.trades import compute_trade_stats
from src.strategies.registry import get_family


def _slice_metrics(bt: dict, start, timeframe: str) -> dict:
    """Trim a backtest's metrics to the window starting at `start`
    (the warm-up before it is ignored)."""
    r = bt["returns"].loc[start:]
    t = bt["trades"][pd.to_datetime(bt["trades"]["entry_time"]) >= start]
    st = compute_trade_stats(t)
    return {
        "returns": r,
        "sharpe": sharpe(r, PERIODS_PER_YEAR[timeframe]),
        "max_drawdown": max_drawdown(r),
        "total_return": float((1 + r.fillna(0)).prod() - 1),
        "n_trades": st["n_trades"],
        "win_rate": st["win_rate"],
        "trades": t,
        "stats": st,
    }


def execute_run(hypothesis: str, family: str, timeframe: str,
                symbol: str = "BTCUSDT", notes: str = "",
                strategy_filter: str | None = None) -> list[dict]:
    cfg = load_config()
    assert timeframe in cfg["timeframes"], f"Timeframe {timeframe} not in the search space"
    assert symbol in cfg["symbols"], f"Symbol {symbol} not in the search space"

    fees, slip = cfg["costs"]["fees"], cfg["costs"]["slippage"]
    thr = cfg["thresholds"]
    splits = cfg["splits"]

    df = fetch_ohlcv(symbol, timeframe, start=cfg["data_start"])
    bounds = split_bounds(df, splits["train"], splits["validation"])
    train_df = get_segment(df, "train", splits["train"], splits["validation"])
    # Validation with a correct warm-up: extended by 220 days of lead-in so that long
    # lookbacks (200-day SMA) are right at the start. Metrics only from val_start.
    val_start = bounds["validation"][0]
    val_df = get_segment(df, "validation", splits["train"], splits["validation"],
                         warmup_days=220)

    conn = runlog.connect()
    summaries = []

    fam = get_family(family)
    if strategy_filter:
        wanted = {s.strip() for s in strategy_filter.split(",")}
        fam = [s for s in fam if s.name in wanted]
        if not fam:
            raise KeyError(f"No strategy {wanted} in family '{family}'")

    for strategy_cls in fam:
        strategy = strategy_cls()
        run_id = uuid.uuid4().hex[:12]
        status, reason = "rejected", None
        val_metrics = {"sharpe": None, "n_trades": None}
        dsr = None
        sens = {"passed": None}

        wfo = walk_forward(train_df, strategy, timeframe,
                           cfg["walk_forward"]["train_days"],
                           cfg["walk_forward"]["test_days"], fees, slip)
        runlog.log_trials(conn, run_id, strategy.name, "train", wfo.trials)

        # trade count of the final selection over the train segment
        final = run_backtest(train_df, strategy, wfo.selected_params,
                             timeframe, fees, slip)

        # Gates are recorded in a structured way so that the run artifact shows
        # every decision (value vs. threshold) traceably.
        gates = []
        n_total = runlog.total_trials(conn)

        g_trades = final["n_trades"] >= thr["min_trades"]
        gates.append({"name": "Min. Trade-Count", "value": final["n_trades"],
                      "threshold": f">= {thr['min_trades']}", "passed": g_trades})
        g_sharpe = wfo.oos_sharpe > 0
        gates.append({"name": "WFO-OOS-Sharpe > 0", "value": f"{wfo.oos_sharpe:.2f}",
                      "threshold": "> 0", "passed": g_sharpe})

        if not g_trades:
            reason = f"n_trades {final['n_trades']} < min {thr['min_trades']}"
            gates.append({"name": "Sensitivity ±10%", "value": None, "threshold": f">= {thr['sensitivity_factor']}× base", "passed": None})
            gates.append({"name": "Deflated Sharpe", "value": None, "threshold": f">= {thr['dsr_min']}", "passed": None})
        elif not g_sharpe:
            reason = f"WFO-OOS-Sharpe {wfo.oos_sharpe:.2f} <= 0"
            gates.append({"name": "Sensitivity ±10%", "value": None, "threshold": f">= {thr['sensitivity_factor']}× base", "passed": None})
            gates.append({"name": "Deflated Sharpe", "value": None, "threshold": f">= {thr['dsr_min']}", "passed": None})
        else:
            sens = sensitivity_check(train_df, strategy, wfo.selected_params,
                                     timeframe, fees, slip,
                                     thr["sensitivity_factor"])
            trial_srs = [(t["sharpe"] or 0) for t in wfo.trials]
            # per-bar Sharpes for the variance: annualised / sqrt(ppy)
            from src.backtest.engine import PERIODS_PER_YEAR
            per_bar = [s / PERIODS_PER_YEAR[timeframe] ** 0.5 for s in trial_srs]
            dsr = deflated_sharpe(wfo.oos_returns, n_total, per_bar)

            gates.append({"name": "Sensitivity ±10% (median Sharpe)",
                          "value": f"{sens['median_perturbed']:.2f} (base {sens['base_sharpe']:.2f})",
                          "threshold": f">= {thr['sensitivity_factor']}× base", "passed": sens["passed"]})
            g_dsr = dsr >= thr["dsr_min"]
            gates.append({"name": f"Deflated Sharpe (n_trials={n_total})",
                          "value": f"{dsr:.3f}", "threshold": f">= {thr['dsr_min']}", "passed": g_dsr})

            if not sens["passed"]:
                reason = (f"Sensitivity: median_perturbed {sens['median_perturbed']:.2f} "
                          f"< {thr['sensitivity_factor']} * base {sens['base_sharpe']:.2f}")
            elif not g_dsr:
                reason = f"Deflated Sharpe {dsr:.3f} < {thr['dsr_min']} (n_trials={n_total})"
            else:
                status = "passed_train"
                # Exactly ONE validation pass, no re-optimisation.
                # Backtest on the warm-up-extended segment, metrics only from val_start.
                v = run_backtest(val_df, strategy, wfo.selected_params,
                                 timeframe, fees, slip)
                v = _slice_metrics(v, val_start, timeframe)
                val_metrics = v
                g_val = v["sharpe"] > 0 and v["n_trades"] >= thr["min_trades"] // 3
                gates.append({"name": "Validation pass (1×, no re-optimisation)",
                              "value": f"Sharpe {v['sharpe']:.2f}, {v['n_trades']} Trades",
                              "threshold": f"Sharpe > 0 & >= {thr['min_trades'] // 3} Trades",
                              "passed": g_val})
                if g_val:
                    status = "passed_validation"
                else:
                    status = "rejected"
                    reason = (f"Validation: sharpe {v['sharpe']:.2f}, "
                              f"n_trades {v['n_trades']}")

        run = {
            "run_id": run_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "hypothesis": hypothesis,
            "strategy_family": family,
            "strategy_name": strategy.name,
            "symbol": symbol,
            "timeframe": timeframe,
            "parameter_set": json.dumps(wfo.selected_params),
            "data_window": json.dumps({k: [str(a), str(b)] for k, (a, b) in bounds.items()}),
            "n_folds": wfo.n_folds,
            "n_trades": final["n_trades"],
            "wins": final["stats"]["wins"],
            "losses": final["stats"]["losses"],
            "win_rate": final["win_rate"],
            "rr": final["stats"]["rr"],
            "profit_factor": final["stats"]["profit_factor"],
            "expectancy": final["stats"]["expectancy"],
            "sharpe": wfo.oos_sharpe,
            "max_drawdown": wfo.oos_max_drawdown,
            "total_return": wfo.oos_total_return,
            "val_sharpe": val_metrics["sharpe"],
            "val_n_trades": val_metrics["n_trades"],
            "deflated_sharpe": dsr,
            "n_trials_total": runlog.total_trials(conn),
            "sensitivity_passed": sens["passed"],
            "status": status,
            "rejection_reason": reason,
            "notes_agent": notes,
            "notes_elias": None,
        }
        runlog.log_run(conn, run)
        summaries.append(run)

        artifact_dir = write_run_artifact(run, wfo, final, gates, val_metrics, strategy)

        flag = "PASS" if status == "passed_validation" else status.upper()
        print(f"[{flag}] {strategy.name} {symbol} {timeframe} | "
              f"WFO-Sharpe {wfo.oos_sharpe:.2f} | DD {wfo.oos_max_drawdown:.1%} | "
              f"Trades {final['n_trades']} | DSR {dsr if dsr is None else f'{dsr:.3f}'} | "
              f"{reason or 'all gates passed'}")
        print(f"        -> {artifact_dir.relative_to(artifact_dir.parents[2])}\\report.md")

    conn.close()
    return summaries


def main():
    p = argparse.ArgumentParser(description="One research run: hypothesis × family × timeframe")
    p.add_argument("--hypothesis", required=True)
    p.add_argument("--family", required=True,
                   choices=["trend", "meanrev", "breakout", "volatility",
                            "composite", "priceaction", "candidate", "reversal",
                            "unified", "mtf", "confluence", "sk", "smc"])
    p.add_argument("--timeframe", required=True,
                   choices=["15m", "30m", "1h", "4h", "8h", "12h", "1d"])
    p.add_argument("--symbol", default="BTCUSDT")
    p.add_argument("--notes", default="")
    p.add_argument("--strategy", default=None,
                   help="Test only these strategies of the family (comma-separated). "
                        "For isolated A/B tests instead of the whole family.")
    args = p.parse_args()
    execute_run(args.hypothesis, args.family, args.timeframe, args.symbol,
                args.notes, args.strategy)


if __name__ == "__main__":
    main()
