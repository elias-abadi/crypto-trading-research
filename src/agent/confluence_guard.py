"""sk_confluence 4h Score≥2 + Portfolio-DD-Wächter — eliminiert Blowups?

Regel: sobald der Portfolio-Drawdown −4% erreicht, keine NEUEN Trades mehr im
Fenster (offene laufen aus). Nie das Konto sprengen → Retry statt Verlust.
Test: konvertiert das die 3 FAILs in Survivals, ohne zu viele Passes zu kosten?

    python -m src.agent.confluence_guard
"""
import warnings
warnings.filterwarnings("ignore")

import pandas as pd

from src.backtest.managed_sim import simulate_from_signals
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.strategies.registry import get_strategy

DOC = ROOT / "docs" / "CONFLUENCE_GUARD.md"
RISK, LEV = 0.0025, 1.0
TARGET, MAXDD, DAILY_STOP = 0.05, 0.06, 0.03
PARAMS = {"swing": 12, "ema_fast": 20, "sr_tol": 0.015, "poc_tol": 0.02,
          "poc_window": 120, "min_score": 2, "sl_atr": 2.0, "rr": 3.0, "atr_window": 14}
MAJORS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
          "LINKUSDT", "AVAXUSDT"]
WINDOWS = [
    ("2024-01-10", "2024-04-08", "Jan-Apr24"), ("2024-04-09", "2024-07-07", "Apr-Jul24"),
    ("2024-07-08", "2024-10-06", "Jul-Okt24"), ("2024-10-07", "2025-01-05", "Okt-Jan24"),
    ("2025-01-06", "2025-04-05", "Jan-Apr25"), ("2025-04-06", "2025-07-04", "Apr-Jul25"),
    ("2025-07-05", "2025-10-03", "Jul-Okt25"), ("2025-10-04", "2026-01-04", "Okt-Jan25"),
    ("2026-01-05", "2026-04-04", "Jan-Apr26"), ("2026-04-05", "2026-07-03", "Apr-Jul26"),
]


def challenge(per, ws_, we_, dd_guard=None):
    ws = pd.Timestamp(ws_, tz="UTC"); we = pd.Timestamp(we_, tz="UTC")
    rows = []
    for sym, tr in per.items():
        sub = tr[(tr["entry_time"] >= ws) & (tr["entry_time"] < we)]
        for t in sub.itertuples():
            pos = min(RISK / max(t.risk_frac, 1e-4), LEV)
            rows.append({"exit_time": pd.Timestamp(t.exit_time), "impact": pos * t.trade_ret})
    if not rows:
        return {"out": "—", "maxdd": 0}
    allt = pd.DataFrame(rows).sort_values("exit_time")
    eq, peak, cur, dstart, blocked, maxdd, out = 1.0, 1.0, None, 1.0, False, 0.0, "OPEN"
    halted = False
    for t in allt.itertuples():
        d = t.exit_time.date()
        if d != cur:
            cur, dstart, blocked = d, eq, False
        if blocked or halted:
            continue
        eq *= (1 + t.impact); peak = max(peak, eq); maxdd = min(maxdd, eq / peak - 1)
        if eq / peak - 1 <= -MAXDD:
            out = "FAIL"; break
        if eq - 1 >= TARGET:
            out = "PASS"; break
        if dd_guard is not None and eq / peak - 1 <= -dd_guard:
            halted = True                       # DD-Wächter: keine neuen Trades mehr
        if eq <= dstart * (1 - DAILY_STOP):
            blocked = True
    return {"out": out, "maxdd": maxdd}


def main():
    load_config()
    strat = get_strategy("sk_confluence")()
    per = {}
    for sym in MAJORS:
        df = fetch_ohlcv(sym, "4h", start="2023-06-01")
        per[sym] = simulate_from_signals(df, strat.signals(df, PARAMS), be_at=None)

    L = ["# sk_confluence 4h Score≥2 — mit/ohne Portfolio-DD-Wächter (−4%)", ""]
    L.append("| Fenster | ohne Wächter | mit Wächter (−4%) |")
    L.append("|---|---|---|")
    tally = {False: [0, 0], True: [0, 0]}
    for ws, we, wl in WINDOWS:
        r0 = challenge(per, ws, we, None)
        r1 = challenge(per, ws, we, 0.04)
        tally[False][0] += r0["out"] == "PASS"; tally[False][1] += r0["out"] == "FAIL"
        tally[True][0] += r1["out"] == "PASS"; tally[True][1] += r1["out"] == "FAIL"
        L.append(f"| {wl} | {r0['out']} ({r0['maxdd']:.1%}) | {r1['out']} ({r1['maxdd']:.1%}) |")
        print(f"{wl}: ohne {r0['out']} | mit {r1['out']}")
    L.append("")
    L.append(f"**Ohne Wächter: {tally[False][0]}/10 PASS, {tally[False][1]}/10 FAIL.**")
    L.append(f"**Mit Wächter −4%: {tally[True][0]}/10 PASS, {tally[True][1]}/10 FAIL.**")
    L.append("")
    L.append("_Ziel: FAILs (Konto-Blowups) auf 0 drücken. Bei Prop-Firms mit Retries ist "
             "„nie sprengen, in der Hälfte bestehen\" die beste realistische Kombination._")
    DOC.write_text("\n".join(L), encoding="utf-8")
    print("geschrieben:", DOC)


if __name__ == "__main__":
    main()
