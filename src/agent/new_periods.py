"""Neue, frühere 90-Tage-Fenster (2024-01 bis 2025-07) — noch nie getestet.

smc_final (fix, ungefittet), gefixte Engine, Funded-Pass. 8h + 4h, Majors, 0,25%.
Erweitert die OOS-Historie rückwärts → hält die 2/4-Pass-Quote über mehr Regime?

    python -m src.agent.new_periods
"""
import warnings
warnings.filterwarnings("ignore")

import pandas as pd

from src.backtest.managed_sim import simulate_from_signals
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.strategies.registry import get_strategy

DOC = ROOT / "docs" / "NEW_PERIODS.md"
RISK, LEV = 0.0025, 1.0
TARGET, MAXDD, DAILY_LIM, DAILY_STOP = 0.05, 0.06, 0.04, 0.03
PARAMS = {"weekly_span": 20, "swing_lb": 20, "fvg_max_age": 40, "sweep_lb": 20,
          "min_wick_atr": 0.5, "rr": 3.5, "er_trend": 0.4, "er_chop": 0.2}
MAJORS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
          "LINKUSDT", "AVAXUSDT"]
NEW_WINDOWS = [
    ("2024-01-10", "2024-04-08", "Jan-Apr 24"),
    ("2024-04-09", "2024-07-07", "Apr-Jul 24"),
    ("2024-07-08", "2024-10-06", "Jul-Okt 24"),
    ("2024-10-07", "2025-01-05", "Okt-Jan 24/25"),
    ("2025-01-06", "2025-04-05", "Jan-Apr 25"),
    ("2025-04-06", "2025-07-04", "Apr-Jul 25"),
]


def trades_for(tf):
    strat = get_strategy("smc_final")()
    per = {}
    for sym in MAJORS:
        df = fetch_ohlcv(sym, tf, start="2023-06-01")
        sig = strat.signals(df, PARAMS)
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
    L = ["# Neue frühere 90-Tage-Fenster (2024-01 bis 2025-07) — smc_final", ""]
    L.append("_Noch nie getestet, fixe ungefittete Params, gefixte Engine, Funded-Pass "
             "(+5% vor −6%-DD). Majors, 0,25% Risiko._")
    L.append("")
    tally = {}
    for tf in ["8h", "4h"]:
        per = trades_for(tf)
        L.append(f"## {tf}")
        L.append("")
        L.append("| Fenster | Trades | Treffer | Rendite | Max-DD | Challenge |")
        L.append("|---|---|---|---|---|---|")
        npass = nfail = 0
        for ws, we, wl in NEW_WINDOWS:
            r = challenge(per, ws, we)
            npass += r["out"] == "PASS"
            nfail += r["out"].startswith("FAIL")
            L.append(f"| {wl} | {r['n']} | {r['wr']:.0%} | {r['final']:+.1%} | "
                     f"{r['maxdd']:.1%} | **{r['out']}** |")
            print(f"{tf} {wl}: {r['n']}T {r['final']:+.1%} DD {r['maxdd']:.1%} {r['out']}")
        tally[tf] = (npass, nfail)
        L.append("")
        L.append(f"**{tf}: {npass}/6 PASS · {nfail}/6 FAIL**")
        L.append("")
    L.append("## Einordnung")
    L.append("")
    L.append(f"- Neue Fenster: 8h {tally['8h'][0]}/6 PASS, {tally['8h'][1]}/6 FAIL · "
             f"4h {tally['4h'][0]}/6 PASS, {tally['4h'][1]}/6 FAIL.")
    L.append("- Kombiniert mit den 4 zuvor getesteten (2025-07 bis 2026-07): "
             f"8h gesamt {tally['8h'][0]+2}/10 PASS.")
    L.append("- Ehrlicher Maßstab: hält sich die ~Hälfte-Pass-Quote über einen längeren, "
             "ungesehenen Zeitraum — oder war sie fensterspezifisch?")
    DOC.write_text("\n".join(L), encoding="utf-8")
    print("geschrieben:", DOC)


if __name__ == "__main__":
    main()
