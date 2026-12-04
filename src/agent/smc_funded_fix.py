"""DD-Fix für smc_final: kann Sizing den DD unter 6% bringen?

Strategie UNVERÄNDERT (eingefroren). Nur die Positionsgröße wird konservativer:
- 0,25% Risiko/Trade (statt 0,5%)
- Leverage-Cap 1,0× (enge Stops dürfen die Position NICHT bis 2× hebeln)
- Nur Majors (die kleinen Alts hatten -32% DD durch Slippage)

Frage: Überlebt die 4/4-Positivität, während der DD ins 6%-Limit fällt?

    python -m src.agent.smc_funded_fix
"""
import warnings
warnings.filterwarnings("ignore")

import pandas as pd

from src.agent.holdout import build_ledger, funded_challenge
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.strategies.registry import get_strategy

DOC = ROOT / "docs" / "SMC_FUNDED_FIX.md"
STRAT, TF = "smc_final", "8h"
PARAMS = {"weekly_span": 20, "swing_lb": 20, "fvg_max_age": 40, "sweep_lb": 20,
          "min_wick_atr": 0.5, "rr": 3.5, "er_trend": 0.4, "er_chop": 0.2}
MAJORS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
          "LINKUSDT", "AVAXUSDT"]
WINDOWS = [("2025-07-05", "2025-10-03", "Jul-Okt 25"),
           ("2025-10-04", "2026-01-04", "Okt-Jan"),
           ("2026-01-05", "2026-04-04", "Jan-Apr 26"),
           ("2026-04-05", "2026-07-03", "Apr-Jul 26")]
CONFIGS = [("0,5% / 2× (alt)", 0.005, 2.0),
           ("0,25% / 1× (Fix)", 0.0025, 1.0)]


def portfolio(coins, w_start, w_end, cfg, risk, max_lev):
    strat = get_strategy(STRAT)()
    rows = []
    for sym in coins:
        try:
            df = fetch_ohlcv(sym, TF, start="2021-01-01")
            led = build_ledger(df.loc[:pd.Timestamp(w_end, tz="UTC")],
                               pd.Timestamp(w_start, tz="UTC"), strat, PARAMS, TF,
                               cfg, max_lev, risk_pct=risk)
            for t in led.itertuples():
                rows.append({"exit_time": t.exit_time, "pos_frac": t.pos_frac,
                             "trade_ret": t.trade_ret})
        except Exception:
            pass
    if not rows:
        return None
    allt = pd.DataFrame(rows).sort_values("exit_time")
    equity, peak, imp = 1.0, 1.0, []
    for t in allt.itertuples():
        equity *= (1 + t.pos_frac * t.trade_ret)
        peak = max(peak, equity)
        imp.append({"exit_time": t.exit_time, "acct_impact": t.pos_frac * t.trade_ret,
                    "dd": equity / peak - 1})
    ledp = pd.DataFrame(imp)
    ch = funded_challenge(ledp.assign(exit_time=pd.to_datetime(ledp["exit_time"])))
    return {"n": len(allt), "total": equity - 1, "maxdd": ledp["dd"].min(),
            "wr": float((allt["trade_ret"] > 0).mean()), "funded": ch["outcome"]}


def main():
    cfg = load_config()
    L = ["# smc_final — DD-Fix über Sizing (Strategie unverändert)", ""]
    L.append("_Nur Majors. Vergleich: altes Sizing (0,5%/2×) vs. Fix (0,25%/1×). "
             "Frage: DD unter 6%, Positivität erhalten?_")
    L.append("")
    for label, risk, lev in CONFIGS:
        L.append(f"## {label}")
        L.append("")
        L.append("| Fenster | Trades | Treffer | Rendite | Max-DD | 6%-Limit |")
        L.append("|---|---|---|---|---|---|")
        pos, lim = 0, 0
        for ws, we, wl in WINDOWS:
            r = portfolio(MAJORS, ws, we, cfg, risk, lev)
            if r is None:
                continue
            pos += r["total"] > 0
            lim += r["maxdd"] > -0.06
            ok = "✅" if r["maxdd"] > -0.06 else "❌"
            L.append(f"| {wl} | {r['n']} | {r['wr']:.0%} | **{r['total']:+.1%}** | "
                     f"{r['maxdd']:.1%} | {ok} |")
            print(f"{label} {wl}: {r['total']:+.1%} DD {r['maxdd']:.1%} "
                  f"{'in-limit' if r['maxdd'] > -0.06 else 'OVER'}")
        L.append("")
        L.append(f"**Bilanz:** {pos}/{len(WINDOWS)} positiv · {lim}/{len(WINDOWS)} DD im 6%-Limit.")
        L.append("")
    DOC.write_text("\n".join(L), encoding="utf-8")
    print("geschrieben:", DOC)


if __name__ == "__main__":
    main()
