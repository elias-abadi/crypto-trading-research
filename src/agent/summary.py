"""Teilbare Ergebnis-Doku aus der DB: docs/RESULTS.md.

Ein Leaderboard aller Runs mit Links zu den Einzel-Artefakten. Das ist die
Datei, die man Außenstehenden zeigt: was wurde getestet, was überlebte, was
nicht — und warum.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from src.config import ROOT
from src.logdb import runlog

RESULTS = ROOT / "docs" / "RESULTS.md"


def _artifact_link(run) -> str:
    date = run["timestamp"][:10]
    rel = f"../runs/artifacts/{date}_{run['run_id']}/report.md"
    return f"[report]({rel})"


def write_results_doc() -> Path:
    conn = runlog.connect()
    df = pd.read_sql("SELECT * FROM runs ORDER BY timestamp DESC", conn)
    n_trials = runlog.total_trials(conn)
    conn.close()

    lines = ["# Research-Ergebnisse", ""]
    lines.append(f"_Stand: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} · "
                 f"{len(df)} Runs · {n_trials} getestete Parameter-Kombinationen (DSR-Basis)_")
    lines.append("")

    if df.empty:
        lines.append("Noch keine Runs.")
        RESULTS.write_text("\n".join(lines), encoding="utf-8")
        return RESULTS

    passed = df[df["status"] == "passed_validation"]
    lines.append("## Kernaussage")
    lines.append("")
    if passed.empty:
        lines.append(f"**Von {len(df)} getesteten Strategie-Runs hat bisher keiner alle "
                     f"Overfitting-Gates überlebt.** Das ist kein Fehlschlag, sondern das "
                     f"erwartete Ergebnis eines ehrlichen Tests: Die meisten Backtests, die "
                     f"gut aussehen, sind Zufall. Genau das dokumentiert dieses Projekt.")
    else:
        lines.append(f"**{len(passed)} von {len(df)} Runs haben Train + Validation überlebt.** "
                     f"Kandidaten für den Forward-Test (Phase B) — Holdout bleibt bis dahin gesperrt.")
    lines.append("")

    # --- Leaderboard: Trader-Kennzahlen, nach Rendite sortiert ---
    def g(r, col):
        return "—" if col not in r or pd.isna(r[col]) else r[col]

    lines.append("## Leaderboard (nach Rendite)")
    lines.append("")
    lines.append("| # | Strategie | Markt | Rendite | Trades | Grün/Rot | Treffer | CRV | "
                 "Profit-Faktor | MaxDD | Status | Doku |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
    df_sorted = df.sort_values("total_return", ascending=False, na_position="last")
    for i, (_, r) in enumerate(df_sorted.iterrows(), 1):
        icon = {"passed_validation": "✅ Kandidat", "passed_train": "🟡 Train ok"}.get(
            r["status"], "❌")
        ret = "—" if pd.isna(r["total_return"]) else f"{r['total_return']:+.0%}"
        wr = "—" if pd.isna(r["win_rate"]) else f"{r['win_rate']:.0%}"
        crv = "—" if pd.isna(g(r, "rr")) or g(r, "rr") == "—" else f"{r['rr']:.2f}"
        pf = "—" if pd.isna(g(r, "profit_factor")) or g(r, "profit_factor") == "—" else f"{r['profit_factor']:.2f}"
        mdd = "—" if pd.isna(r["max_drawdown"]) else f"{r['max_drawdown']:.0%}"
        wl = f"{g(r, 'wins')}/{g(r, 'losses')}"
        lines.append(f"| {i} | `{r['strategy_name']}` | {r['symbol']} {r['timeframe']} | "
                     f"{ret} | {r['n_trades']} | {wl} | {wr} | {crv} | {pf} | {mdd} | "
                     f"{icon} | {_artifact_link(r)} |")
    lines.append("")
    lines.append("_Rendite = Out-of-Sample-Kurve des Walk-Forward (echte, ungesehene Daten). "
                 "Ein ❌ heißt: an einem Overfitting-Gate gescheitert (Grund im Einzel-Report). "
                 "CRV = Ø Gewinn : Ø Verlust, Profit-Faktor > 1 = profitabel._")
    lines.append("")

    # --- Warum Rejections wertvoll sind ---
    lines.append("## Wie gelesen wird")
    lines.append("")
    lines.append("- **✅ passed_validation** — hat Walk-Forward, Sensitivität, Deflated Sharpe "
                 "UND einen separaten Validation-Durchlauf überlebt. Kandidat für Forward-Test.")
    lines.append("- **🟡 passed_train** — Train-Gates bestanden, an Validation gescheitert.")
    lines.append("- **❌ rejected** — an einem Gate gescheitert. Der Grund steht in der Tabelle; "
                 "die volle Kette in der verlinkten Doku.")
    lines.append("")
    lines.append("Jeder ❌ erhöht die Latte für alle folgenden Runs: Die Deflated Sharpe Ratio "
                 "korrigiert für die Gesamtzahl der Versuche. Deshalb werden auch gescheiterte "
                 "Runs vollständig gezählt und dokumentiert.")
    lines.append("")

    RESULTS.write_text("\n".join(lines), encoding="utf-8")
    return RESULTS


if __name__ == "__main__":
    print("geschrieben:", write_results_doc())
