"""One human-readable artifact per run: what was tested, how and why.

Written to runs/artifacts/<date>_<run_id>/:
  - report.md      complete, shareable documentation of the run
  - trials.csv     every tested parameter combination + metrics
  - oos_equity.csv out-of-sample equity curve (for dashboards/plots)

These artifacts are the raw material for the write-up. They are deliberately
written so that an outsider can follow the run without reading code.
"""
import csv
import json
from pathlib import Path

import pandas as pd

from src.config import ARTIFACT_DIR


def _fmt(v, pct=False, dp=2):
    if v is None:
        return "—"
    if isinstance(v, float):
        return f"{v:.{dp}%}" if pct else f"{v:.{dp}f}"
    return str(v)


def write_run_artifact(run: dict, wfo, final: dict, gates: list[dict],
                       val: dict | None, strategy) -> Path:
    date = run["timestamp"][:10]
    run_dir = ARTIFACT_DIR / f"{date}_{run['run_id']}"
    run_dir.mkdir(parents=True, exist_ok=True)

    # --- trials.csv: every tested combination ---
    with open(run_dir / "trials.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["parameter_set", "sharpe", "n_trades", "total_return", "max_drawdown"])
        for t in wfo.trials:
            w.writerow([json.dumps(t["parameter_set"]), _fmt(t["sharpe"]),
                        t["n_trades"], _fmt(t["total_return"], pct=True),
                        _fmt(t["max_drawdown"], pct=True)])

    # --- trades.csv: every single trade (what & when) ---
    trades = final.get("trades")
    if trades is not None and len(trades):
        trades.to_csv(run_dir / "trades.csv", index=False)

    # --- oos_equity.csv: OOS-Equity-Kurve ---
    equity = (1 + wfo.oos_returns.fillna(0)).cumprod()
    with open(run_dir / "oos_equity.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["timestamp", "equity"])
        for ts, eq in equity.items():
            w.writerow([ts.isoformat(), f"{eq:.6f}"])

    # --- report.md ---
    grid = strategy.grid()
    params = json.loads(run["parameter_set"])
    window = json.loads(run["data_window"])
    passed = run["status"] == "passed_validation"

    lines = []
    lines.append(f"# Run {run['run_id']} — {strategy.name}")
    lines.append("")
    verdict = "✅ PASSED VALIDATION" if passed else f"❌ {run['status'].upper()}"
    lines.append(f"**Verdict:** {verdict}  ")
    if run["rejection_reason"]:
        lines.append(f"**Reason:** {run['rejection_reason']}  ")
    lines.append(f"**Time:** {run['timestamp']}")
    lines.append("")

    # --- KPI block at a glance (trader's view) ---
    st = final.get("stats", {})
    sl_atr = params.get("sl_atr")
    tp_atr = params.get("tp_atr")
    trail = params.get("sl_trail")
    if sl_atr:
        sl_txt = f"{'Trailing-' if trail else ''}SL {sl_atr}×ATR"
        if tp_atr:
            risk = f"{sl_txt} · TP {tp_atr}×ATR · R:R 1:{tp_atr / sl_atr:.1f}"
        else:
            risk = f"{sl_txt} · no TP (let winners run)"
    elif params.get("sl_stop"):
        risk = f"SL {params['sl_stop']:.1%}" + (f" · TP {params.get('tp_stop', 0):.1%}" if params.get("tp_stop") else "")
    else:
        risk = "structural exit (no fixed SL/TP)"

    lines.append("## Key figures at a glance")
    lines.append("")
    lines.append("| Metric | Value |")
    lines.append("|---|---|")
    lines.append(f"| **Return (OOS)** | **{_fmt(run['total_return'], pct=True)}** |")
    lines.append(f"| Total trades | {st.get('n_trades', run['n_trades'])} |")
    lines.append(f"| of which green / red | {st.get('wins', '—')} / {st.get('losses', '—')} |")
    lines.append(f"| Hit rate | {_fmt(st.get('win_rate'), pct=True)} |")
    lines.append(f"| Reward-to-risk (avg win : avg loss) | {_fmt(st.get('rr'))} |")
    lines.append(f"| Profit factor | {_fmt(st.get('profit_factor'))} |")
    lines.append(f"| Avg result / trade (expectancy) | {_fmt(st.get('expectancy'), pct=True)} |")
    lines.append(f"| Avg win / avg loss | {_fmt(st.get('avg_win'), pct=True)} / {_fmt(st.get('avg_loss'), pct=True)} |")
    lines.append(f"| Best / worst trade | {_fmt(st.get('best_trade'), pct=True)} / {_fmt(st.get('worst_trade'), pct=True)} |")
    lines.append(f"| Max Drawdown | {_fmt(run['max_drawdown'], pct=True)} |")
    lines.append(f"| **Risk management** | **{risk}** |")
    lines.append("")

    lines.append("## 1. Hypothesis")
    lines.append(f"> {run['hypothesis']}")
    if run.get("notes_agent"):
        lines.append("")
        lines.append(f"_Agent note: {run['notes_agent']}_")
    lines.append("")

    lines.append("## 2. Setup: what was tested")
    lines.append("")
    lines.append("| | |")
    lines.append("|---|---|")
    lines.append(f"| Strategy | `{strategy.name}` (family: {run['strategy_family']}) |")
    lines.append(f"| Market | {run['symbol']} @ {run['timeframe']} |")
    lines.append(f"| Parameter combinations tested | {len(grid)} |")
    lines.append(f"| Walk-forward folds | {run['n_folds']} |")
    lines.append(f"| Train window | {window['train'][0][:10]} → {window['train'][1][:10]} |")
    lines.append(f"| Validation window | {window['validation'][0][:10]} → {window['validation'][1][:10]} |")
    lines.append(f"| Holdout (locked) | {window['holdout'][0][:10]} → {window['holdout'][1][:10]} |")
    lines.append("")
    lines.append("**Parameter grid:**")
    lines.append("")
    for k, vals in strategy.param_grid.items():
        lines.append(f"- `{k}`: {vals}")
    lines.append("")

    lines.append("## 3. Walk-forward: selection per fold")
    lines.append("")
    lines.append("For each fold the best combination (by Sharpe) is chosen on the train window "
                 "and its result is measured on the following, unseen "
                 "test window. Together the test windows form the "
                 "out-of-sample curve.")
    lines.append("")
    lines.append("| Fold end (train) | chosen parameters |")
    lines.append("|---|---|")
    for fold_end, p in wfo.fold_choices:
        lines.append(f"| {fold_end} | `{json.dumps(p)}` |")
    lines.append("")
    lines.append(f"**Most stable combination** (chosen most often across folds): "
                 f"`{json.dumps(params)}`")
    lines.append("")

    lines.append("## 4. Out-of-sample result (train segment)")
    lines.append("")
    lines.append("| Metric | Value |")
    lines.append("|---|---|")
    lines.append(f"| WFO OOS Sharpe (annualised) | {_fmt(run['sharpe'])} |")
    lines.append(f"| Max Drawdown | {_fmt(run['max_drawdown'], pct=True)} |")
    lines.append(f"| Total return (OOS) | {_fmt(run['total_return'], pct=True)} |")
    lines.append(f"| Trades | {run['n_trades']} |")
    lines.append(f"| Win rate | {_fmt(run['win_rate'], pct=True)} |")
    lines.append("")

    lines.append("## 5. Overfitting gates: why the verdict came out this way")
    lines.append("")
    lines.append("| Gate | Value | Threshold | Result |")
    lines.append("|---|---|---|---|")
    for g in gates:
        mark = "✅" if g["passed"] else "❌"
        skip = "— (skipped)" if g["passed"] is None else mark
        lines.append(f"| {g['name']} | {g['value']} | {g['threshold']} | {skip} |")
    lines.append("")

    # --- trade transparency: what was traded and when ---
    if trades is not None and len(trades):
        t = trades.copy()
        t["entry_time"] = pd.to_datetime(t["entry_time"])
        t["exit_time"] = pd.to_datetime(t["exit_time"])
        dur = (t["exit_time"] - t["entry_time"])
        lines.append("## 6. Trades: what & when (on the chosen combination)")
        lines.append("")
        lines.append(f"Period: {t['entry_time'].min().date()} → "
                     f"{t['exit_time'].max().date()} · "
                     f"Avg holding time: {dur.mean()} · "
                     f"Longs/Shorts: {(t['side'] == 'Long').sum()}/{(t['side'] == 'Short').sum()}")
        lines.append("")
        lines.append("First and last trades (the rest is in `trades.csv`):")
        lines.append("")
        lines.append("| # | Side | Entry | Exit | Entry price | Exit price | Return |")
        lines.append("|---|---|---|---|---|---|---|")
        sample = list(t.head(6).itertuples()) + (
            [None] + list(t.tail(4).itertuples()) if len(t) > 10 else [])
        for row in sample:
            if row is None:
                lines.append("| … | … | … | … | … | … | … |")
                continue
            lines.append(
                f"| {row.Index + 1} | {row.side} | "
                f"{row.entry_time:%Y-%m-%d %H:%M} | {row.exit_time:%Y-%m-%d %H:%M} | "
                f"{row.entry_price:,.2f} | {row.exit_price:,.2f} | "
                f"{row._6:+.2%} |")
        lines.append("")

    if val and val.get("n_trades") is not None:
        lines.append("## 7. Validation (exactly one pass, no re-optimisation)")
        lines.append("")
        lines.append("| Metric | Value |")
        lines.append("|---|---|")
        lines.append(f"| Validation Sharpe | {_fmt(val['sharpe'])} |")
        lines.append(f"| Validation trades | {val['n_trades']} |")
        lines.append(f"| Validation return | {_fmt(val['total_return'], pct=True)} |")
        lines.append("")

    lines.append("---")
    lines.append(f"_DSR basis: {run['n_trials_total']} cumulative trials across all runs at the "
                 f"time of this run. Artifacts: `trials.csv`, `oos_equity.csv`._")
    lines.append("")

    (run_dir / "report.md").write_text("\n".join(lines), encoding="utf-8")
    return run_dir
