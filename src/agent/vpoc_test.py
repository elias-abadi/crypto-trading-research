"""smc_vpoc (POC-Confluence) vs smc_final auf 4h & 8h — Funded-Pass.

Frage: Hebt die Volume-Profile-POC-Confluence die Qualität (mehr PASS, weniger
FAIL)? Majors, gefixte Engine, 0,25% Risiko.

    python -m src.agent.vpoc_test
"""
import warnings
warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd

from src.backtest.managed_sim import simulate_from_signals
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.strategies.registry import get_strategy

DOC = ROOT / "docs" / "VPOC_TEST.md"
RISK, LEV = 0.0025, 1.0
TARGET, MAXDD, DAILY_LIM, DAILY_STOP = 0.05, 0.06, 0.04, 0.03
BASE = {"weekly_span": 20, "swing_lb": 20, "fvg_max_age": 40, "sweep_lb": 20,
        "min_wick_atr": 0.5, "rr": 3.5, "er_trend": 0.4, "er_chop": 0.2}
VPOC = {**BASE, "poc_window": 120, "poc_tol": 0.02}
MAJORS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
          "LINKUSDT", "AVAXUSDT"]
WINDOWS = [("2025-07-05", "2025-10-03", "Jul-Okt"),
           ("2025-10-04", "2026-01-04", "Okt-Jan"),
           ("2026-01-05", "2026-04-04", "Jan-Apr"),
           ("2026-04-05", "2026-07-03", "Apr-Jul")]


def trades_for(strat_name, params, tf):
    strat = get_strategy(strat_name)()
    per = {}
    for sym in MAJORS:
        df = fetch_ohlcv(sym, tf, start="2025-01-01")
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
        return {"n": 0, "final": 0, "maxdd": 0, "wr": 0, "out": "—"}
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
            out = "FAIL(D)"; break
        if eq / peak - 1 <= -MAXDD:
            out = "FAIL(DD)"; break
        if eq - 1 >= TARGET:
            out = "PASS"; break
        if eq <= dstart * (1 - DAILY_STOP):
            blocked = True
    return {"n": len(allt), "final": eq - 1, "maxdd": maxdd,
            "wr": float(allt["win"].mean()), "out": out}


def main():
    load_config()
    L = ["# Volume-POC-Confluence — smc_vpoc vs smc_final", ""]
    L.append("_Majors, gefixte Engine, 0,25% Risiko, Funded-Pass (+5% vor −6%-DD). "
             "POC = volumen-stärkstes Preislevel als S/R-Filter._")
    L.append("")
    for tf in ["4h", "8h"]:
        L.append(f"## Timeframe {tf}")
        L.append("")
        for sname, params, label in [("smc_final", BASE, "smc_final (Basis)"),
                                     ("smc_vpoc", VPOC, "smc_vpoc (+POC)")]:
            per = trades_for(sname, params, tf)
            L.append(f"### {label}")
            L.append("")
            L.append("| Fenster | Trades | Treffer | Rendite | Max-DD | Challenge |")
            L.append("|---|---|---|---|---|---|")
            npass = 0
            for ws, we, wl in WINDOWS:
                r = challenge(per, ws, we)
                npass += r["out"] == "PASS"
                L.append(f"| {wl} | {r['n']} | {r['wr']:.0%} | {r['final']:+.1%} | "
                         f"{r['maxdd']:.1%} | **{r['out']}** |")
                print(f"{tf} {label[:10]} {wl}: {r['n']}T {r['final']:+.1%} {r['out']}")
            L.append("")
            L.append(f"**{label}: {npass}/4 PASS**")
            L.append("")
    DOC.write_text("\n".join(L), encoding="utf-8")
    print("geschrieben:", DOC)


if __name__ == "__main__":
    main()
