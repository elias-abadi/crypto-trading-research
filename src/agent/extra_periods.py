"""Drei weitere frühere 90-Tage-Fenster (2021–2023) — verschiedene Regime.

Gefestigte Strategie: sk_confluence · 4h · Score≥2 · 0,25% · DD-Wächter −4%.
Majors, Funded-Pass. Erweitert den OOS-Track-Record rückwärts über Bull/Bär/Erholung.

    python -m src.agent.extra_periods
"""
import warnings
warnings.filterwarnings("ignore")

import pandas as pd

from src.backtest.managed_sim import simulate_from_signals
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.strategies.registry import get_strategy

DOC = ROOT / "docs" / "EXTRA_PERIODS.md"
RISK, LEV = 0.0025, 1.0
TARGET, MAXDD, DAILY_STOP, GUARD = 0.05, 0.06, 0.03, 0.04
P = {"swing": 12, "ema_fast": 20, "sr_tol": 0.015, "poc_tol": 0.02,
     "poc_window": 120, "min_score": 2, "sl_atr": 2.0, "rr": 3.0, "atr_window": 14}
MAJORS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
          "LINKUSDT", "AVAXUSDT"]
WINDOWS = [
    ("2021-02-01", "2021-05-02", "2021 Bull-Run"),
    ("2022-05-01", "2022-07-30", "2022 Bärenmarkt (LUNA/Deep-Bear)"),
    ("2023-03-01", "2023-05-30", "2023 Erholung"),
]


def main():
    load_config()
    strat = get_strategy("sk_confluence")()
    per = {}
    for sym in MAJORS:
        df = fetch_ohlcv(sym, "4h", start="2020-10-01")
        per[sym] = simulate_from_signals(df, strat.signals(df, P), be_at=None)

    L = ["# Drei weitere Fenster (2021–2023) — sk_confluence 4h", ""]
    L.append("_Score≥2, 0,25% Risiko, DD-Wächter −4%, Majors, Funded-Pass "
             "(+5% vor −6%-DD). Verschiedene Regime._")
    L.append("")
    L.append("| Fenster | Regime | Trades | Treffer | Rendite | Max-DD | Challenge |")
    L.append("|---|---|---|---|---|---|---|")
    npass = nfail = 0
    for ws_, we_, label in WINDOWS:
        ws = pd.Timestamp(ws_, tz="UTC"); we = pd.Timestamp(we_, tz="UTC")
        rows = []
        for sym, tr in per.items():
            sub = tr[(tr["entry_time"] >= ws) & (tr["entry_time"] < we)]
            for t in sub.itertuples():
                pos = min(RISK / max(t.risk_frac, 1e-4), LEV)
                rows.append((pd.Timestamp(t.exit_time), pos * t.trade_ret, t.trade_ret > 0))
        if not rows:
            L.append(f"| {ws_[:7]} | {label} | 0 | — | — | — | — |"); continue
        rows.sort()
        eq, peak, cur, dstart, blocked, halted, maxdd, out = 1.0, 1.0, None, 1.0, False, False, 0.0, "OPEN"
        wins = 0
        for ts, imp, win in rows:
            wins += win
            d = ts.date()
            if d != cur:
                cur, dstart, blocked = d, eq, False
            if blocked or halted:
                continue
            eq *= (1 + imp); peak = max(peak, eq); maxdd = min(maxdd, eq / peak - 1)
            if eq / peak - 1 <= -MAXDD:
                out = "FAIL"; break
            if eq - 1 >= TARGET:
                out = "PASS"; break
            if eq / peak - 1 <= -GUARD:
                halted = True
            if eq <= dstart * (1 - DAILY_STOP):
                blocked = True
        npass += out == "PASS"; nfail += out == "FAIL"
        L.append(f"| {ws_[:7]} | {label} | {len(rows)} | {wins/len(rows):.0%} | "
                 f"{eq-1:+.1%} | {maxdd:.1%} | **{out}** |")
        print(f"{label}: {len(rows)}T {eq-1:+.1%} DD {maxdd:.1%} {out}")
    L.append("")
    L.append(f"**{npass}/3 PASS, {nfail}/3 FAIL.** Kombiniert mit den 10 zuvor: "
             f"{npass}+5 PASS, {nfail}+0 FAIL über 13 Fenster (2021–2026).")
    DOC.write_text("\n".join(L), encoding="utf-8")
    print("geschrieben:", DOC)


if __name__ == "__main__":
    main()
