"""Elias' Trade-Erkenntnisse als OVERLAY auf sk_confluence (die Strategie mit
echtem, gehaertetem Edge) — diszipliniert ueber ALLE 10 Fenster getestet, nicht
auf eines gefittet.

Baseline = sk_confluence 4h min_score2, be_at=None (aktueller Live-Stand:
fixes 3:1-Target, KEIN Breakeven -> genau Elias' Kritik "im Profit, dann SL").

Getestete Verbesserungen (Elias' Notes):
- Exit-Management: BE bei 1R, Trailing nach BE (Gewinne sichern statt 3:1 abwarten),
  Teilverkauf (kleinere Trades mitnehmen).
- Higher-Structure-Gate (Major-Swing 34): Long nur im uebergeordneten Aufwaerts-Leg,
  Short nur im Abwaerts-Leg -> "nicht gegen Higher Highs shorten".
- Equilibrium (0.5-Fib des Major-Swings): Long nur im Discount, Short nur im
  Premium -> keine Entries nach massivem Impuls.

Maszstab identisch zu confluence_test.py: Funded-Challenge (+5% vor -6% DD /
-4% Daily), 0,25% Risiko, Majors, 10 Fenster. Ranking nach PASS (mehr) / FAIL
(weniger) / Ø-Endrendite. Ein Overlay zaehlt nur, wenn es ROBUST ueber die
Fenster besser ist als die Baseline.

    python -m src.agent.sk_confluence_overlay
"""
import warnings
warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd

from src.backtest.managed_sim import simulate_managed
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.strategies.base import Signals
from src.strategies.confluence import SkConfluence
from src.strategies.indicators import confirmed_swings
from src.agent.confluence_test import BASE, MAJORS, WINDOWS, challenge

DOC = ROOT / "docs" / "SK_CONFLUENCE_OVERLAY.md"
TF = "4h"
MAJOR_SWING = 34

# Exit-Presets fuer simulate_managed
EX_BASE    = dict(be_at=None, partial_at=0.0, partial_frac=0.0, trail_r=0.0)
EX_BE      = dict(be_at=1.0,  partial_at=0.0, partial_frac=0.0, trail_r=0.0)
EX_BETRAIL = dict(be_at=1.0,  partial_at=0.0, partial_frac=0.0, trail_r=1.0)
EX_BEPART  = dict(be_at=1.0,  partial_at=1.5, partial_frac=0.5, trail_r=0.0)
EX_PARTTR  = dict(be_at=1.0,  partial_at=1.5, partial_frac=0.5, trail_r=1.0)

# (Label, use_struct, use_equi, exit_kw)
VARIANTS = [
    ("BASELINE (live: 3:1, kein BE)", 0, 0, EX_BASE),
    ("+BE@1R",                        0, 0, EX_BE),
    ("+BE+Trail",                     0, 0, EX_BETRAIL),
    ("+BE+Partial",                   0, 0, EX_BEPART),
    ("+Partial+Trail",                0, 0, EX_PARTTR),
    ("+Struct (kein HH-Short)",       1, 0, EX_BE),
    ("+Equilibrium",                  0, 1, EX_BE),
    ("+Struct+Equi",                  1, 1, EX_BE),
    ("+Struct +BE+Trail",             1, 0, EX_BETRAIL),
    ("+Struct+Equi +BE+Trail",        1, 1, EX_BETRAIL),
]


def apply_overlay(df, sig, use_struct, use_equi):
    if not (use_struct or use_equi):
        return sig
    sh, sl, up = confirmed_swings(df, MAJOR_SWING, MAJOR_SWING)
    e, s = sig.entries, sig.short_entries
    if use_struct:
        up = up.fillna(False)
        e = e & up
        s = s & (~up)
    if use_equi:
        eq = (sh + sl) / 2.0
        disc = (df["close"] <= eq).fillna(False)
        prem = (df["close"] >= eq).fillna(False)
        e = e & disc
        s = s & prem
    keep = e | s
    return Signals(entries=e, exits=sig.exits,
                   short_entries=s, short_exits=sig.short_exits,
                   sl_stop=sig.sl_stop.where(keep), tp_stop=sig.tp_stop.where(keep))


def trades_for_variant(params, use_struct, use_equi, exit_kw):
    strat = SkConfluence()
    per = {}
    for sym in MAJORS:
        df = fetch_ohlcv(sym, TF, start="2023-06-01")
        sig = strat.signals(df, params)
        sig = apply_overlay(df, sig, use_struct, use_equi)
        per[sym] = simulate_managed(df, sig, weekly_span=20, **exit_kw)
    return per


def eval_variant(use_struct, use_equi, exit_kw):
    params = {**BASE, "min_score": 2}
    per = trades_for_variant(params, use_struct, use_equi, exit_kw)
    npass = nfail = nopen = tot = 0
    finals = []
    worst_dd = 0.0
    cells = []
    for ws, we in WINDOWS:
        r = challenge(per, ws, we)
        cells.append(r["out"][0] if r["out"] != "—" else "-")
        tot += r["n"]
        finals.append(r["final"])
        worst_dd = min(worst_dd, r["maxdd"])
        if r["out"] == "PASS": npass += 1
        elif r["out"] == "FAIL": nfail += 1
        elif r["out"] == "OPEN": nopen += 1
    return {"pass": npass, "fail": nfail, "open": nopen, "trades": tot,
            "avg_final": float(np.mean(finals)), "worst_dd": worst_dd,
            "cells": " ".join(cells)}


def main():
    load_config()
    print("=" * 90)
    print(f"SK_CONFLUENCE + ELIAS-OVERLAYS  |  {TF} ms2  |  10 Fenster 2024-26  |  "
          f"0,25%  |  Funded +5%/-6%")
    print("=" * 90)

    rows = []
    for label, us, ue, ex in VARIANTS:
        m = eval_variant(us, ue, ex)
        m["label"] = label
        rows.append(m)
        print(f"  {label:32s} {m['pass']:2d}P {m['fail']:2d}F {m['open']:2d}O  "
              f"Ø{m['avg_final']:+6.1%}  wDD{m['worst_dd']:+5.1%}  "
              f"{m['trades']:4d}T  [{m['cells']}]")

    base = rows[0]
    # Ranking: mehr PASS, dann weniger FAIL, dann hoehere Ø-Rendite
    ranked = sorted(rows, key=lambda r: (r["pass"], -r["fail"], r["avg_final"]),
                    reverse=True)

    print("\n" + "=" * 90)
    print(f"BASELINE: {base['pass']}P/{base['fail']}F/{base['open']}O, "
          f"Ø{base['avg_final']:+.1%}")
    print("Verbessert die Baseline ROBUST (>=PASS und <=FAIL und >=Ø-Ret)?")
    winners = [r for r in ranked
               if r["label"] != base["label"]
               and r["pass"] >= base["pass"] and r["fail"] <= base["fail"]
               and r["avg_final"] >= base["avg_final"]]
    if winners:
        for r in winners:
            print(f"  JA  {r['label']:32s} {r['pass']}P/{r['fail']}F/{r['open']}O "
                  f"Ø{r['avg_final']:+.1%}")
    else:
        print("  KEIN Overlay schlaegt die Baseline robust auf allen 3 Kriterien.")

    # Report
    L = ["# sk_confluence + Elias' Trade-Overlays (10-Fenster-Robustheit)", ""]
    L.append(f"_{TF} min_score2, Majors, 0,25% Risiko, Funded-Challenge (+5% vor "
             f"-6% DD / -4% Daily), 10 Fenster 2024-2026. Higher-Structure + "
             f"Equilibrium auf Major-Swing {MAJOR_SWING}._")
    L.append("")
    L.append("| Variante | PASS | FAIL | OPEN | Ø-Ret | Worst-DD | Trades | Fenster (P/F/O) |")
    L.append("|---|---|---|---|---|---|---|---|")
    for r in rows:
        L.append(f"| {r['label']} | {r['pass']} | {r['fail']} | {r['open']} | "
                 f"{r['avg_final']:+.1%} | {r['worst_dd']:.1%} | {r['trades']} | "
                 f"{r['cells']} |")
    L.append("")
    L.append(f"**Baseline:** {base['pass']}P/{base['fail']}F/{base['open']}O, "
             f"Ø {base['avg_final']:+.1%}.")
    L.append("")
    if winners:
        L.append("**Robuste Verbesserungen** (>= PASS, <= FAIL, >= Ø-Rendite "
                 "gegenueber Baseline):")
        for r in winners:
            L.append(f"- `{r['label']}` — {r['pass']}P/{r['fail']}F, "
                     f"Ø {r['avg_final']:+.1%}")
    else:
        L.append("**Kein Overlay** schlaegt die Baseline robust ueber alle 10 "
                 "Fenster. Einzelfenster-Verbesserungen = Overfitting-Verdacht.")
    L.append("")
    L.append("_Robustheit ueber 10 Fenster statt Einzelfenster — verhindert die "
             "Overfitting-Falle des smc_final-Combo-Sweeps._")
    DOC.write_text("\n".join(L), encoding="utf-8")
    print(f"\nReport: {DOC}")
    return rows


if __name__ == "__main__":
    main()
