"""Härtungs-Tests für sk_confluence 4h Score≥2 + DD-Wächter −4%.

(A) Frische Coins (Generalisierung)  (B) Parameter-Sensitivität (Overfitting)
(C) DD-Wächter-Level (nicht gepickt)  (D) Kosten-Puffer (doppelte Slippage)

Maßstab je Config: PASS/FAIL über 10 Fenster (2024–2026), Funded, 0,25%.

    python -m src.agent.harden
"""
import warnings
warnings.filterwarnings("ignore")

import pandas as pd

from src.backtest.managed_sim import simulate_from_signals
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.strategies.registry import get_strategy

DOC = ROOT / "docs" / "HARDEN.md"
RISK, LEV, TF = 0.0025, 1.0, "4h"
TARGET, MAXDD, DAILY_STOP = 0.05, 0.06, 0.03
BASE = {"swing": 12, "ema_fast": 20, "sr_tol": 0.015, "poc_tol": 0.02,
        "poc_window": 120, "min_score": 2, "sl_atr": 2.0, "rr": 3.0, "atr_window": 14}
MAJORS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
          "LINKUSDT", "AVAXUSDT"]
FRESH = ["DOGEUSDT", "DOTUSDT", "ATOMUSDT", "NEARUSDT", "LTCUSDT",
         "TRXUSDT", "UNIUSDT", "FILUSDT", "INJUSDT"]
WINDOWS = [("2024-01-10", "2024-04-08"), ("2024-04-09", "2024-07-07"),
           ("2024-07-08", "2024-10-06"), ("2024-10-07", "2025-01-05"),
           ("2025-01-06", "2025-04-05"), ("2025-04-06", "2025-07-04"),
           ("2025-07-05", "2025-10-03"), ("2025-10-04", "2026-01-04"),
           ("2026-01-05", "2026-04-04"), ("2026-04-05", "2026-07-03")]


def trades_for(params, coins, cost=0.003):
    strat = get_strategy("sk_confluence")()
    per = {}
    for sym in coins:
        try:
            df = fetch_ohlcv(sym, TF, start="2023-06-01")
            per[sym] = simulate_from_signals(df, strat.signals(df, params), be_at=None, cost=cost)
        except Exception:
            pass
    return per


def tally(per, dd_guard=0.04):
    npass = nfail = 0
    for ws_, we_ in WINDOWS:
        ws = pd.Timestamp(ws_, tz="UTC"); we = pd.Timestamp(we_, tz="UTC")
        rows = []
        for sym, tr in per.items():
            sub = tr[(tr["entry_time"] >= ws) & (tr["entry_time"] < we)]
            for t in sub.itertuples():
                pos = min(RISK / max(t.risk_frac, 1e-4), LEV)
                rows.append((pd.Timestamp(t.exit_time), pos * t.trade_ret))
        if not rows:
            continue
        rows.sort()
        eq, peak, cur, dstart, blocked, halted, out = 1.0, 1.0, None, 1.0, False, False, "OPEN"
        for ts, imp in rows:
            d = ts.date()
            if d != cur:
                cur, dstart, blocked = d, eq, False
            if blocked or halted:
                continue
            eq *= (1 + imp); peak = max(peak, eq)
            if eq / peak - 1 <= -MAXDD:
                out = "FAIL"; break
            if eq - 1 >= TARGET:
                out = "PASS"; break
            if dd_guard and eq / peak - 1 <= -dd_guard:
                halted = True
            if eq <= dstart * (1 - DAILY_STOP):
                blocked = True
        npass += out == "PASS"; nfail += out == "FAIL"
    return npass, nfail


def main():
    load_config()
    L = ["# Härtung — sk_confluence 4h Score≥2 + DD-Wächter −4%", ""]
    L.append("_Referenz (Majors): 5/10 PASS, 0/10 FAIL. Robust = ähnliche Werte, "
             "kein FAIL-Ausbruch._")
    L.append("")

    # A) Frische Coins
    p, f = tally(trades_for(BASE, FRESH))
    L.append("## A) Frische Coins (Generalisierung)")
    L.append(f"- 9 nie-getunte Coins: **{p}/10 PASS, {f}/10 FAIL**")
    print(f"A Fresh: {p}P {f}F")
    L.append("")

    # B) Parameter-Sensitivität
    L.append("## B) Parameter-Sensitivität (je ein Parameter variiert)")
    L.append("")
    L.append("| Variante | PASS | FAIL |")
    L.append("|---|---|---|")
    variants = [("Basis", BASE)]
    for k, vals in [("swing", [10, 14]), ("sl_atr", [1.5, 2.5]),
                    ("rr", [2.5, 3.5]), ("sr_tol", [0.01, 0.02])]:
        for v in vals:
            variants.append((f"{k}={v}", {**BASE, k: v}))
    for label, params in variants:
        p, f = tally(trades_for(params, MAJORS))
        L.append(f"| {label} | {p} | {f} |")
        print(f"B {label}: {p}P {f}F")
    L.append("")

    # C) DD-Wächter-Level
    L.append("## C) DD-Wächter-Level (Majors)")
    L.append("")
    L.append("| Wächter | PASS | FAIL |")
    L.append("|---|---|---|")
    per_maj = trades_for(BASE, MAJORS)
    for g in [0.03, 0.04, 0.05, None]:
        p, f = tally(per_maj, g)
        L.append(f"| {'kein' if g is None else f'−{g:.0%}'} | {p} | {f} |")
        print(f"C guard {g}: {p}P {f}F")
    L.append("")

    # D) Kosten-Puffer
    L.append("## D) Kosten-Puffer (Majors, DD-Wächter −4%)")
    L.append("")
    L.append("| Kosten/Round-Trip | PASS | FAIL |")
    L.append("|---|---|---|")
    for c in [0.003, 0.006]:
        p, f = tally(trades_for(BASE, MAJORS, cost=c))
        L.append(f"| {c:.1%} | {p} | {f} |")
        print(f"D cost {c}: {p}P {f}F")
    L.append("")
    L.append("_Härtung bestanden, wenn: frische Coins ähnlich, Parameter-Varianten stabil "
             "(kein Kollaps), FAIL bleibt 0 über Wächter-Level, und doppelte Kosten nicht "
             "tödlich._")
    DOC.write_text("\n".join(L), encoding="utf-8")
    print("geschrieben:", DOC)


if __name__ == "__main__":
    main()
