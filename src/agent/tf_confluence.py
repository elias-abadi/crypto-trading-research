"""sk_confluence (Score≥2 + DD-Wächter −4%) über ALLE TFs: 15m/1h/4h/8h/12h.

Schließt die Lücke: die feste Strategie war nur auf 1h/4h getestet.
10 Fenster (2024–2026), Funded-Pass, Majors, 0,25%.

    python -m src.agent.tf_confluence
"""
import warnings
warnings.filterwarnings("ignore")

import pandas as pd

from src.backtest.managed_sim import simulate_from_signals
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.strategies.registry import get_strategy

DOC = ROOT / "docs" / "TF_CONFLUENCE.md"
RISK, LEV = 0.0025, 1.0
TARGET, MAXDD, DAILY_STOP, GUARD = 0.05, 0.06, 0.03, 0.04
BASE = {"swing": 12, "ema_fast": 20, "sr_tol": 0.015, "poc_tol": 0.02,
        "poc_window": 120, "min_score": 2, "sl_atr": 2.0, "rr": 3.0, "atr_window": 14}
MAJORS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
          "LINKUSDT", "AVAXUSDT"]
TFS = ["15m", "1h", "4h", "8h", "12h"]
DATA_START = {"15m": "2023-08-01", "1h": "2023-06-01", "4h": "2023-06-01",
              "8h": "2023-06-01", "12h": "2023-06-01"}
WINDOWS = [("2024-01-10", "2024-04-08"), ("2024-04-09", "2024-07-07"),
           ("2024-07-08", "2024-10-06"), ("2024-10-07", "2025-01-05"),
           ("2025-01-06", "2025-04-05"), ("2025-04-06", "2025-07-04"),
           ("2025-07-05", "2025-10-03"), ("2025-10-04", "2026-01-04"),
           ("2026-01-05", "2026-04-04"), ("2026-04-05", "2026-07-03")]


def trades_for(tf):
    strat = get_strategy("sk_confluence")()
    per = {}
    for sym in MAJORS:
        df = fetch_ohlcv(sym, tf, start=DATA_START[tf])
        per[sym] = simulate_from_signals(df, strat.signals(df, BASE), be_at=None)
    return per


def tally(per):
    npass = nfail = tot = 0
    for ws_, we_ in WINDOWS:
        ws = pd.Timestamp(ws_, tz="UTC"); we = pd.Timestamp(we_, tz="UTC")
        rows = []
        for sym, tr in per.items():
            sub = tr[(tr["entry_time"] >= ws) & (tr["entry_time"] < we)]
            for t in sub.itertuples():
                pos = min(RISK / max(t.risk_frac, 1e-4), LEV)
                rows.append((pd.Timestamp(t.exit_time), pos * t.trade_ret))
        tot += len(rows)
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
            if eq / peak - 1 <= -GUARD:
                halted = True
            if eq <= dstart * (1 - DAILY_STOP):
                blocked = True
        npass += out == "PASS"; nfail += out == "FAIL"
    return npass, nfail, tot / len(WINDOWS) / 13


def main():
    load_config()
    L = ["# sk_confluence über alle Timeframes (Score≥2 + DD-Wächter −4%)", ""]
    L.append("_Majors, 0,25%, 10 Fenster 2024–2026, Funded-Pass. Die feste Strategie "
             "auf jedem TF._")
    L.append("")
    L.append("| TF | PASS | FAIL | Trades/Woche |")
    L.append("|---|---|---|---|")
    rows = []
    for tf in TFS:
        p, f, freq = tally(trades_for(tf))
        rows.append((tf, p, f, freq))
        L.append(f"| {tf} | {p}/10 | {f}/10 | {freq:.1f} |")
        print(f"{tf}: {p}P {f}F {freq:.1f}/Wo")
    L.append("")
    best = max(rows, key=lambda r: (r[1], -r[2]))
    L.append(f"**Bester TF: {best[0]} ({best[1]}/10 PASS, {best[2]}/10 FAIL, "
             f"{best[3]:.1f} Trades/Woche).**")
    L.append("")
    L.append("_Erwartung: kleine TFs (15m) durch Kosten/Noise schwach; DD-Wächter hält "
             "FAIL niedrig; höhere TFs weniger, aber sauberere Setups._")
    DOC.write_text("\n".join(L), encoding="utf-8")
    print("geschrieben:", DOC)


if __name__ == "__main__":
    main()
