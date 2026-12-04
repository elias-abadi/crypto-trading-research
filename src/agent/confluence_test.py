"""sk_confluence über ALLE 10 Fenster (2024-01 bis 2026-07) — ehrlicher Breit-Test.

Confluence-Scoring (Fib GP + Multi-TF-EMA + S/R + POC), min_score 2 vs 3, auf
1h & 4h. Funded-Pass, Majors, 0,25%. Ziel: 3–10 Trades/Woche, höhere Pass-Quote
und weniger FAILs als smc_final (dort: 4/10 PASS, 4/10 FAIL).

    python -m src.agent.confluence_test
"""
import warnings
warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd

from src.backtest.managed_sim import simulate_from_signals
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.strategies.registry import get_strategy

DOC = ROOT / "docs" / "CONFLUENCE_TEST.md"
RISK, LEV = 0.0025, 1.0
TARGET, MAXDD, DAILY_LIM, DAILY_STOP = 0.05, 0.06, 0.04, 0.03
BASE = {"swing": 12, "ema_fast": 20, "sr_tol": 0.015, "poc_tol": 0.02,
        "poc_window": 120, "sl_atr": 2.0, "rr": 3.0, "atr_window": 14}
MAJORS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
          "LINKUSDT", "AVAXUSDT"]
WINDOWS = [
    ("2024-01-10", "2024-04-08"), ("2024-04-09", "2024-07-07"),
    ("2024-07-08", "2024-10-06"), ("2024-10-07", "2025-01-05"),
    ("2025-01-06", "2025-04-05"), ("2025-04-06", "2025-07-04"),
    ("2025-07-05", "2025-10-03"), ("2025-10-04", "2026-01-04"),
    ("2026-01-05", "2026-04-04"), ("2026-04-05", "2026-07-03"),
]


def trades_for(tf, params):
    strat = get_strategy("sk_confluence")()
    per = {}
    for sym in MAJORS:
        df = fetch_ohlcv(sym, tf, start="2023-06-01")
        sig = strat.signals(df, params)
        per[sym] = simulate_from_signals(df, sig, be_at=None)
    return per


def challenge(per, ws_, we_):
    ws = pd.Timestamp(ws_, tz="UTC"); we = pd.Timestamp(we_, tz="UTC")
    rows = []
    for sym, tr in per.items():
        sub = tr[(tr["entry_time"] >= ws) & (tr["entry_time"] < we)]
        for t in sub.itertuples():
            pos = min(RISK / max(t.risk_frac, 1e-4), LEV)
            rows.append({"exit_time": pd.Timestamp(t.exit_time), "impact": pos * t.trade_ret,
                         "win": t.trade_ret > 0})
    if not rows:
        return {"n": 0, "out": "—", "maxdd": 0, "final": 0}
    allt = pd.DataFrame(rows).sort_values("exit_time")
    eq, peak, cur, dstart, blocked, maxdd, out = 1.0, 1.0, None, 1.0, False, 0.0, "OPEN"
    for t in allt.itertuples():
        d = t.exit_time.date()
        if d != cur:
            cur, dstart, blocked = d, eq, False
        if blocked:
            continue
        eq *= (1 + t.impact); peak = max(peak, eq); maxdd = min(maxdd, eq / peak - 1)
        if eq / dstart - 1 <= -DAILY_LIM:
            out = "FAIL"; break
        if eq / peak - 1 <= -MAXDD:
            out = "FAIL"; break
        if eq - 1 >= TARGET:
            out = "PASS"; break
        if eq <= dstart * (1 - DAILY_STOP):
            blocked = True
    return {"n": len(allt), "out": out, "maxdd": maxdd, "final": eq - 1}


def main():
    load_config()
    L = ["# Confluence-Scoring — sk_confluence über 10 Fenster (2024–2026)", ""]
    L.append("_Fib GP + Multi-TF-EMA + S/R + POC. Funded-Pass, Majors, 0,25%. "
             "Vergleich smc_final: 4/10 PASS, 4/10 FAIL._")
    L.append("")
    for tf in ["1h", "4h"]:
        for ms in [2, 3]:
            params = {**BASE, "min_score": ms}
            per = trades_for(tf, params)
            npass = nfail = tot = 0
            cells = []
            for ws, we in WINDOWS:
                r = challenge(per, ws, we)
                npass += r["out"] == "PASS"; nfail += r["out"] == "FAIL"; tot += r["n"]
                cells.append(r["out"][0] if r["out"] != "—" else "-")
            freq = tot / len(WINDOWS) / 13
            L.append(f"## {tf} · min_score {ms}")
            L.append("")
            L.append(f"- **{npass}/10 PASS · {nfail}/10 FAIL** · ~{freq:.1f} Trades/Woche")
            L.append(f"- Fenster (P=Pass/F=Fail/O=Open): {' '.join(cells)}")
            L.append("")
            print(f"{tf} ms{ms}: {npass}/10 PASS, {nfail}/10 FAIL, ~{freq:.1f}/Wo")
    DOC.write_text("\n".join(L), encoding="utf-8")
    print("geschrieben:", DOC)


if __name__ == "__main__":
    main()
