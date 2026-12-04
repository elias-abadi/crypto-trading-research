"""Vergleich: neue Combo-Varianten vs. gefestigte Live-Strategie (sk_confluence).

Frisches Fenster Jan-Apr 2026 (nie zur Combo-Entwicklung genutzt). Alle Contestants
laufen durch DENSELBEN managed Simulator (harter Stop zuerst, BE/Teil/Trail) und
dasselbe Pooling (1%/Trade, harter 6%-Gesamt-DD-Cap) -> fair vergleichbar.

Incumbent = sk_confluence, live-fixierte Params aus forward_standalone.py
(min_score=2, sl_atr=2.0, rr=3.0), auf seinem Live-TF 4h + Kontroll-TF 8h.

    python -m src.agent.smc_vs_incumbent
"""
import warnings
warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd

from src.backtest.managed_sim import simulate_managed
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.strategies.smc import SmcCombo
from src.strategies.confluence import SkConfluence
from src.agent.smc_combo90 import (pooled_equity, BASE_P, ENTRY_VARIANTS,
                                    EXIT_VARIANTS, COINS)

DOC = ROOT / "docs" / "SMC_VS_INCUMBENT.md"

# Frisches Fenster (identisch zu smc_final_test.py Fenster 1)
WINDOW_START, WINDOW_END = "2026-01-05", "2026-04-04"

# Live-fixierte sk_confluence-Params (aus forward_standalone.py)
INCUMBENT_P = {"swing": 12, "ema_fast": 20, "sr_tol": 0.015, "poc_tol": 0.02,
               "poc_window": 120, "min_score": 2, "sl_atr": 2.0, "rr": 3.0,
               "atr_window": 14}

# Contestants: (Gruppe, Label, Strategie-Bau-Funktion, timeframe, exit-Variante)
def sk_sig(df):
    return SkConfluence().signals(df, INCUMBENT_P)

def combo_sig(use_struct, use_equi):
    def _f(df):
        return SmcCombo().signals(df, {**BASE_P, "use_struct": use_struct,
                                       "use_equi": use_equi})
    return _f

CONTESTANTS = [
    ("INCUMBENT", "sk_confluence @ 4h",        sk_sig,                 "4h",  "be"),
    ("INCUMBENT", "sk_confluence @ 8h",        sk_sig,                 "8h",  "be"),
    ("NEU #1",    "struct + BE @ 8h",          combo_sig(1, 0),        "8h",  "be"),
    ("NEU #2",    "struct + BE + Trail @ 8h",  combo_sig(1, 0),        "8h",  "be+trail"),
    ("NEU #3",    "struct + BE + Partial @ 8h", combo_sig(1, 0),       "8h",  "be+partial"),
    ("REFERENZ",  "smc_final base @ 8h",       combo_sig(0, 0),        "8h",  "be"),
]

DD_CAP = 0.06


def run_contestant(build_sig, tf, exit_name):
    exit_kw = EXIT_VARIANTS[exit_name]
    all_trades = []
    warm = (pd.Timestamp(WINDOW_START) - pd.Timedelta(days=130)).strftime("%Y-%m-%d")
    for coin in COINS:
        try:
            df = fetch_ohlcv(coin, tf, start=warm)
            seg = df.loc[WINDOW_START:WINDOW_END]
            if len(seg) < 30:
                continue
            sig = build_sig(seg)
            tr = simulate_managed(seg, sig, weekly_span=20, **exit_kw)
            if len(tr):
                tr["coin"] = coin
                all_trades.append(tr)
        except Exception as e:
            print(f"    {coin} {tf} FEHLER: {e}")
    pooled = pd.concat(all_trades) if all_trades else pd.DataFrame()
    return pooled_equity(pooled)


def main():
    load_config()
    print("=" * 82)
    print(f"VERGLEICH neu vs. Incumbent  |  FRISCH {WINDOW_START}..{WINDOW_END}  |  "
          f"1%/Trade  |  DD-Cap {DD_CAP:.0%}")
    print("=" * 82)

    rows = []
    for grp, label, build, tf, ex in CONTESTANTS:
        m = run_contestant(build, tf, ex)
        m.update({"grp": grp, "label": label, "tf": tf})
        m["dd_ok"] = m["dd"] >= -DD_CAP
        rows.append(m)
        flag = "OK " if m["dd_ok"] else "DD!"
        print(f"  {flag} {grp:10s} {label:28s} n={m['n']:3d} ret={m['ret']:+7.1%} "
              f"dd={m['dd']:+6.1%} wr={m['wr']:4.0%} pf={m['pf']:5.2f} "
              f"avgR={m['avg_r']:+.2f}")

    # Report
    L = ["# Frischer Vergleich: neue Combos vs. gefestigte Live-Strategie", ""]
    L.append(f"_Fenster **{WINDOW_START} bis {WINDOW_END}** (nie zur Combo-Entwicklung "
             f"genutzt), {len(COINS)} Coins, identischer managed Simulator + "
             f"1%/Trade + harter {DD_CAP:.0%}-DD-Cap, pooled auf 1 Konto._")
    L.append("")
    L.append("| Gruppe | Variante | TF | Trades | WR | PF | avg R | **Ret** | Gesamt-DD | DD-Cap |")
    L.append("|---|---|---|---|---|---|---|---|---|---|")
    for m in rows:
        dd_flag = "OK" if m["dd_ok"] else "**>6%**"
        L.append(f"| {m['grp']} | {m['label']} | {m['tf']} | {m['n']} | "
                 f"{m['wr']:.0%} | {m['pf']:.2f} | {m['avg_r']:+.2f} | "
                 f"**{m['ret']:+.1%}** | {m['dd']:.1%} | {dd_flag} |")
    L.append("")
    L.append("_Incumbent = sk_confluence mit live-fixierten Params (forward_standalone.py). "
             "Discovery-Fenster war Apr-Jul; dies ist das unabhaengige Kontroll-Fenster. "
             "Pooled-DD sequenziell genaehert (keine Parallel-Positionen)._")
    DOC.write_text("\n".join(L), encoding="utf-8")
    print(f"\nReport: {DOC}")
    return rows


if __name__ == "__main__":
    main()
