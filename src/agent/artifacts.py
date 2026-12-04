"""Pro Run ein menschenlesbares Artefakt: was wurde wie und warum getestet.

Erzeugt unter runs/artifacts/<datum>_<run_id>/:
  - report.md      vollständige, teilbare Doku des Runs
  - trials.csv     jede getestete Parameter-Kombination + Metriken
  - oos_equity.csv Out-of-Sample-Equity-Kurve (für Dashboard/Plots)

Diese Artefakte sind das Rohmaterial fürs Research-Paper. Sie sind bewusst
so geschrieben, dass ein Außenstehender den Run ohne Code nachvollziehen kann.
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

    # --- trials.csv: jede getestete Kombination ---
    with open(run_dir / "trials.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["parameter_set", "sharpe", "n_trades", "total_return", "max_drawdown"])
        for t in wfo.trials:
            w.writerow([json.dumps(t["parameter_set"]), _fmt(t["sharpe"]),
                        t["n_trades"], _fmt(t["total_return"], pct=True),
                        _fmt(t["max_drawdown"], pct=True)])

    # --- trades.csv: jeder Einzel-Trade (was & wann) ---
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
    lines.append(f"**Verdikt:** {verdict}  ")
    if run["rejection_reason"]:
        lines.append(f"**Grund:** {run['rejection_reason']}  ")
    lines.append(f"**Zeitpunkt:** {run['timestamp']}")
    lines.append("")

    # --- KPI-Block auf einen Blick (Trader-Sicht) ---
    st = final.get("stats", {})
    sl_atr = params.get("sl_atr")
    tp_atr = params.get("tp_atr")
    trail = params.get("sl_trail")
    if sl_atr:
        sl_txt = f"{'Trailing-' if trail else ''}SL {sl_atr}×ATR"
        if tp_atr:
            risk = f"{sl_txt} · TP {tp_atr}×ATR · CRV 1:{tp_atr / sl_atr:.1f}"
        else:
            risk = f"{sl_txt} · TP offen (Gewinner laufen lassen)"
    elif params.get("sl_stop"):
        risk = f"SL {params['sl_stop']:.1%}" + (f" · TP {params.get('tp_stop', 0):.1%}" if params.get("tp_stop") else "")
    else:
        risk = "struktureller Exit (kein fixer SL/TP)"

    lines.append("## Kennzahlen auf einen Blick")
    lines.append("")
    lines.append("| Kennzahl | Wert |")
    lines.append("|---|---|")
    lines.append(f"| **Rendite (OOS)** | **{_fmt(run['total_return'], pct=True)}** |")
    lines.append(f"| Trades gesamt | {st.get('n_trades', run['n_trades'])} |")
    lines.append(f"| davon grün / rot | {st.get('wins', '—')} / {st.get('losses', '—')} |")
    lines.append(f"| Trefferquote | {_fmt(st.get('win_rate'), pct=True)} |")
    lines.append(f"| CRV (Ø Gewinn : Ø Verlust) | {_fmt(st.get('rr'))} |")
    lines.append(f"| Profit-Faktor | {_fmt(st.get('profit_factor'))} |")
    lines.append(f"| Ø Ergebnis / Trade (Erwartungswert) | {_fmt(st.get('expectancy'), pct=True)} |")
    lines.append(f"| Ø Gewinn / Ø Verlust | {_fmt(st.get('avg_win'), pct=True)} / {_fmt(st.get('avg_loss'), pct=True)} |")
    lines.append(f"| Bester / schlechtester Trade | {_fmt(st.get('best_trade'), pct=True)} / {_fmt(st.get('worst_trade'), pct=True)} |")
    lines.append(f"| Max Drawdown | {_fmt(run['max_drawdown'], pct=True)} |")
    lines.append(f"| **Risikomanagement** | **{risk}** |")
    lines.append("")

    lines.append("## 1. Hypothese")
    lines.append(f"> {run['hypothesis']}")
    if run.get("notes_agent"):
        lines.append("")
        lines.append(f"_Notiz Agent: {run['notes_agent']}_")
    lines.append("")

    lines.append("## 2. Setup — was wurde getestet")
    lines.append("")
    lines.append("| | |")
    lines.append("|---|---|")
    lines.append(f"| Strategie | `{strategy.name}` (Familie: {run['strategy_family']}) |")
    lines.append(f"| Markt | {run['symbol']} @ {run['timeframe']} |")
    lines.append(f"| Getestete Parameter-Kombinationen | {len(grid)} |")
    lines.append(f"| Walk-Forward-Folds | {run['n_folds']} |")
    lines.append(f"| Train-Fenster | {window['train'][0][:10]} → {window['train'][1][:10]} |")
    lines.append(f"| Validation-Fenster | {window['validation'][0][:10]} → {window['validation'][1][:10]} |")
    lines.append(f"| Holdout (gesperrt) | {window['holdout'][0][:10]} → {window['holdout'][1][:10]} |")
    lines.append("")
    lines.append("**Parameter-Grid:**")
    lines.append("")
    for k, vals in strategy.param_grid.items():
        lines.append(f"- `{k}`: {vals}")
    lines.append("")

    lines.append("## 3. Walk-Forward — Auswahl je Fold")
    lines.append("")
    lines.append("Pro Fold wird auf dem Train-Fenster die beste Kombination (nach Sharpe) "
                 "gewählt und deren Ergebnis auf dem darauffolgenden, ungesehenen "
                 "Test-Fenster gemessen. Die Test-Fenster zusammen ergeben die "
                 "Out-of-Sample-Kurve.")
    lines.append("")
    lines.append("| Fold-Ende (Train) | gewählte Parameter |")
    lines.append("|---|---|")
    for fold_end, p in wfo.fold_choices:
        lines.append(f"| {fold_end} | `{json.dumps(p)}` |")
    lines.append("")
    lines.append(f"**Stabilste Kombination** (am häufigsten über Folds gewählt): "
                 f"`{json.dumps(params)}`")
    lines.append("")

    lines.append("## 4. Ergebnis Out-of-Sample (Train-Segment)")
    lines.append("")
    lines.append("| Metrik | Wert |")
    lines.append("|---|---|")
    lines.append(f"| WFO-OOS-Sharpe (annualisiert) | {_fmt(run['sharpe'])} |")
    lines.append(f"| Max Drawdown | {_fmt(run['max_drawdown'], pct=True)} |")
    lines.append(f"| Gesamt-Return (OOS) | {_fmt(run['total_return'], pct=True)} |")
    lines.append(f"| Trades | {run['n_trades']} |")
    lines.append(f"| Win-Rate | {_fmt(run['win_rate'], pct=True)} |")
    lines.append("")

    lines.append("## 5. Overfitting-Gates — warum das Urteil so ausfiel")
    lines.append("")
    lines.append("| Gate | Wert | Schwelle | Ergebnis |")
    lines.append("|---|---|---|---|")
    for g in gates:
        mark = "✅" if g["passed"] else "❌"
        skip = "— (übersprungen)" if g["passed"] is None else mark
        lines.append(f"| {g['name']} | {g['value']} | {g['threshold']} | {skip} |")
    lines.append("")

    # --- Trade-Transparenz: was & wann wurde gehandelt ---
    if trades is not None and len(trades):
        t = trades.copy()
        t["entry_time"] = pd.to_datetime(t["entry_time"])
        t["exit_time"] = pd.to_datetime(t["exit_time"])
        dur = (t["exit_time"] - t["entry_time"])
        lines.append("## 6. Trades — was & wann (auf der gewählten Kombination)")
        lines.append("")
        lines.append(f"Zeitraum: {t['entry_time'].min().date()} → "
                     f"{t['exit_time'].max().date()} · "
                     f"Ø Haltedauer: {dur.mean()} · "
                     f"Longs/Shorts: {(t['side'] == 'Long').sum()}/{(t['side'] == 'Short').sum()}")
        lines.append("")
        lines.append("Erste und letzte Trades (Rest in `trades.csv`):")
        lines.append("")
        lines.append("| # | Seite | Entry | Exit | Entry-Preis | Exit-Preis | Return |")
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
        lines.append("## 7. Validation (genau ein Durchlauf, keine Rück-Optimierung)")
        lines.append("")
        lines.append("| Metrik | Wert |")
        lines.append("|---|---|")
        lines.append(f"| Validation-Sharpe | {_fmt(val['sharpe'])} |")
        lines.append(f"| Validation-Trades | {val['n_trades']} |")
        lines.append(f"| Validation-Return | {_fmt(val['total_return'], pct=True)} |")
        lines.append("")

    lines.append("---")
    lines.append(f"_DSR-Basis: {run['n_trials_total']} kumulierte Trials über alle Runs zum "
                 f"Zeitpunkt dieses Runs. Artefakte: `trials.csv`, `oos_equity.csv`._")
    lines.append("")

    (run_dir / "report.md").write_text("\n".join(lines), encoding="utf-8")
    return run_dir
