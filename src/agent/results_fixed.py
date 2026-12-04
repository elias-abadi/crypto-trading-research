"""smc_final mit GEFIXTER Engine (harter Stop) — Verluste auf 1R gedeckelt.

Vergleicht die alte (vectorbt, Stop nicht erzwungen) vs. neue Engine, und testet
0,25% UND 0,5% Risiko — denn wenn Verluste jetzt wirklich 1R sind, wird 0,5%
handelbar (Elias' Vermutung). Voller Stack: Majors, Daily-Stop -3%.

    python -m src.agent.results_fixed
"""
import warnings
warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd

from src.backtest.managed_sim import simulate_from_signals
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.strategies.registry import get_strategy

DOC = ROOT / "docs" / "RESULTS_FIXED.md"
TF, DAILY = "8h", 0.03
PARAMS = {"weekly_span": 20, "swing_lb": 20, "fvg_max_age": 40, "sweep_lb": 20,
          "min_wick_atr": 0.5, "rr": 3.5, "er_trend": 0.4, "er_chop": 0.2}
MAJORS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
          "LINKUSDT", "AVAXUSDT"]
WINDOWS = [("2025-07-05", "2025-10-03", "Jul-Okt 25"),
           ("2025-10-04", "2026-01-04", "Okt-Jan"),
           ("2026-01-05", "2026-04-04", "Jan-Apr 26"),
           ("2026-04-05", "2026-07-03", "Apr-Jul 26")]


def all_trades(cfg):
    """Alle Trades je Coin (gefixte Engine), einmal berechnet."""
    strat = get_strategy("smc_final")()
    per = {}
    for sym in MAJORS:
        df = fetch_ohlcv(sym, TF, start="2021-01-01")
        sig = strat.signals(df, PARAMS)
        tr = simulate_from_signals(df, sig, be_at=None)  # reiner Bug-Fix, kein BE
        tr["symbol"] = sym
        per[sym] = tr
    return per


def window_portfolio(per, w_start, w_end, risk, lev=1.0):
    ws = pd.Timestamp(w_start, tz="UTC"); we = pd.Timestamp(w_end, tz="UTC")
    rows = []
    for sym, tr in per.items():
        sub = tr[(tr["entry_time"] >= ws) & (tr["entry_time"] < we)]
        for t in sub.itertuples():
            pos = min(risk / max(t.risk_frac, 1e-4), lev)
            rows.append({"exit_time": t.exit_time, "impact": pos * t.trade_ret,
                         "r": t.r_multiple, "win": t.trade_ret > 0})
    if not rows:
        return None
    allt = pd.DataFrame(rows).sort_values("exit_time")
    equity, peak, cur, dstart, blocked, dds = 1.0, 1.0, None, 1.0, False, []
    for t in allt.itertuples():
        d = pd.Timestamp(t.exit_time).date()
        if d != cur:
            cur, dstart, blocked = d, equity, False
        if blocked:
            continue
        equity *= (1 + t.impact)
        peak = max(peak, equity)
        dds.append(equity / peak - 1)
        if equity <= dstart * (1 - DAILY):
            blocked = True
    return {"n": len(allt), "total": equity - 1, "maxdd": min(dds) if dds else 0.0,
            "wr": float(allt["win"].mean()), "worst_r": allt["r"].min()}


def main():
    cfg = load_config()
    per = all_trades(cfg)
    # Sanity: schlimmstes R-Vielfache jetzt?
    worst = min(tr["r_multiple"].min() for tr in per.values() if len(tr))
    print(f"Schlimmstes R-Vielfache über alle Trades (gefixt): {worst:.2f}R")

    L = ["# smc_final mit gefixter Engine (harter Stop)", ""]
    L.append(f"_Bug behoben: Verluste jetzt auf ~1R gedeckelt (vorher bis −10,7R). "
             f"Schlimmster Verlust-Trade nun **{worst:.1f}R**. Majors, Daily-Stop −3%._")
    L.append("")
    for risk in [0.0025, 0.005]:
        L.append(f"## Risiko {risk:.2%} pro Trade")
        L.append("")
        L.append("| Fenster | Trades | Treffer | Rendite | Max-DD | 6%-Limit |")
        L.append("|---|---|---|---|---|---|")
        pos, lim, rets = 0, 0, []
        for ws, we, wl in WINDOWS:
            r = window_portfolio(per, ws, we, risk)
            if r is None:
                continue
            pos += r["total"] > 0; lim += r["maxdd"] > -0.06
            rets.append(r["total"])
            ok = "OK" if r["maxdd"] > -0.06 else "UEBER"
            L.append(f"| {wl} | {r['n']} | {r['wr']:.0%} | **{r['total']:+.1%}** | "
                     f"{r['maxdd']:.1%} | {ok} |")
            print(f"  {risk:.2%} {wl}: {r['total']:+.1%} DD {r['maxdd']:.1%} {ok}")
        L.append("")
        L.append(f"**Bilanz:** {pos}/4 positiv · {lim}/4 DD im 6%-Limit · "
                 f"Ø {np.mean(rets):+.1%}/90T.")
        L.append("")
    DOC.write_text("\n".join(L), encoding="utf-8")
    print("geschrieben:", DOC)


if __name__ == "__main__":
    main()
