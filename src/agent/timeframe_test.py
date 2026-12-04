"""smc_final auf kleineren Timeframes (15m/1h/4h vs 8h) — gefixte Engine.

Frage: Sind kleinere TFs profitabel/funded-tauglich (schneller ans +5%-Target)?
Echte Funded-Pass-Bewertung (+5% VOR −6%-DD/−4%-Tag), Majors, 0,25% Risiko.

    python -m src.agent.timeframe_test
"""
import warnings
warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd

from src.backtest.managed_sim import simulate_from_signals
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.strategies.registry import get_strategy

DOC = ROOT / "docs" / "TIMEFRAME_TEST.md"
RISK, LEV = 0.0025, 1.0
TARGET, MAXDD, DAILY_LIM, DAILY_STOP = 0.05, 0.06, 0.04, 0.03
PARAMS = {"weekly_span": 20, "swing_lb": 20, "fvg_max_age": 40, "sweep_lb": 20,
          "min_wick_atr": 0.5, "rr": 3.5, "er_trend": 0.4, "er_chop": 0.2}
MAJORS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
          "LINKUSDT", "AVAXUSDT"]
TFS = ["15m", "1h", "4h", "8h"]
DATA_START = "2025-01-01"     # genug Warmup für die Jul-2025-Fenster
WINDOWS = [("2025-07-05", "2025-10-03", "Jul-Okt"),
           ("2025-10-04", "2026-01-04", "Okt-Jan"),
           ("2026-01-05", "2026-04-04", "Jan-Apr"),
           ("2026-04-05", "2026-07-03", "Apr-Jul")]


def trades_for(tf):
    strat = get_strategy("smc_final")()
    per = {}
    for sym in MAJORS:
        try:
            df = fetch_ohlcv(sym, tf, start=DATA_START)
            sig = strat.signals(df, PARAMS)
            per[sym] = simulate_from_signals(df, sig, be_at=None)
        except Exception as e:
            print(f"  {sym} {tf}: ERR {str(e)[:40]}")
    return per


def challenge(per, w_start, w_end):
    ws = pd.Timestamp(w_start, tz="UTC"); we = pd.Timestamp(w_end, tz="UTC")
    rows = []
    for sym, tr in per.items():
        sub = tr[(tr["entry_time"] >= ws) & (tr["entry_time"] < we)]
        for t in sub.itertuples():
            pos = min(RISK / max(t.risk_frac, 1e-4), LEV)
            rows.append({"exit_time": pd.Timestamp(t.exit_time), "impact": pos * t.trade_ret,
                         "win": t.trade_ret > 0})
    if not rows:
        return None
    allt = pd.DataFrame(rows).sort_values("exit_time")
    equity, peak, cur, dstart, blocked, maxdd, out = 1.0, 1.0, None, 1.0, False, 0.0, "OPEN"
    for t in allt.itertuples():
        d = t.exit_time.date()
        if d != cur:
            cur, dstart, blocked = d, equity, False
        if blocked:
            continue
        equity *= (1 + t.impact)
        peak = max(peak, equity)
        maxdd = min(maxdd, equity / peak - 1)
        if equity / dstart - 1 <= -DAILY_LIM:
            out = "FAIL(D)"; break
        if equity / peak - 1 <= -MAXDD:
            out = "FAIL(DD)"; break
        if equity - 1 >= TARGET:
            out = "PASS"; break
        if equity <= dstart * (1 - DAILY_STOP):
            blocked = True
    return {"n": len(allt), "final": equity - 1, "maxdd": maxdd,
            "wr": float(allt["win"].mean()), "out": out}


def main():
    load_config()
    L = ["# Timeframe-Vergleich — smc_final, gefixte Engine, Funded-Pass", ""]
    L.append(f"_Majors, {RISK:.2%} Risiko, +5% vor −6%-DD. Frage: schneller ans Target "
             f"auf kleineren TFs — oder fressen Kosten/Noise den Edge?_")
    L.append("")
    summary = []
    for tf in TFS:
        per = trades_for(tf)
        L.append(f"## {tf}")
        L.append("")
        L.append("| Fenster | Trades | Treffer | End-Rendite | Max-DD | Challenge |")
        L.append("|---|---|---|---|---|---|")
        n_pass = 0; total_trades = 0; rets = []
        for ws, we, wl in WINDOWS:
            r = challenge(per, ws, we)
            if r is None:
                L.append(f"| {wl} | 0 | — | — | — | — |"); continue
            n_pass += r["out"] == "PASS"; total_trades += r["n"]; rets.append(r["final"])
            L.append(f"| {wl} | {r['n']} | {r['wr']:.0%} | {r['final']:+.1%} | "
                     f"{r['maxdd']:.1%} | **{r['out']}** |")
            print(f"{tf} {wl}: {r['n']}T {r['final']:+.1%} DD {r['maxdd']:.1%} {r['out']}")
        avg_tr = total_trades / len(WINDOWS)
        L.append("")
        L.append(f"**{tf}: {n_pass}/4 PASS · Ø {avg_tr:.0f} Trades/Fenster (~{avg_tr/13:.1f}/Woche) · "
                 f"Ø Rendite {np.mean(rets) if rets else 0:+.1%}**")
        L.append("")
        summary.append((tf, n_pass, avg_tr, np.mean(rets) if rets else 0))

    L.append("## Gesamtvergleich")
    L.append("")
    L.append("| TF | Funded-PASS | Ø Trades/Woche | Ø Rendite/Fenster |")
    L.append("|---|---|---|---|")
    for tf, np_, avgtr, avgret in summary:
        L.append(f"| {tf} | {np_}/4 | {avgtr/13:.1f} | {avgret:+.1%} |")
    L.append("")
    L.append("_Mehr Trades/Woche = schneller ans Target, ABER kleinere TFs haben engere "
             "Stops (Kosten ~1R) und mehr Noise. Der Vergleich zeigt den Trade-off ehrlich._")
    DOC.write_text("\n".join(L), encoding="utf-8")
    print("geschrieben:", DOC)


if __name__ == "__main__":
    main()
