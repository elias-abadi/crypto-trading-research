"""Sauberer Test von smc_final auf NEUEN Daten — ehrliche Portfolio-Buchhaltung.

Behebt die zwei Schönungs-Fehler des Original-Harness:
1. Eine gemeinsame Equity-Kurve (Portfolio), NICHT Summe der Einzel-Coins.
2. Positionsgröße aus dem ENTRY-Stop (build_ledger), nicht aus dem Ergebnis.

Getestet auf einem FRISCHEN Coin-Basket (nicht im smc_final-8-Set) über mehrere
90-Tage-Fenster. 0,5% Risiko/Trade.

    python -m src.agent.smc_clean_test
"""
import warnings
warnings.filterwarnings("ignore")

import pandas as pd

from src.agent.holdout import build_ledger, funded_challenge
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.strategies.registry import get_strategy

DOC = ROOT / "docs" / "SMC_CLEAN.md"
STRAT = "smc_final"
TF = "8h"
RISK = 0.005
ACCOUNT = 5000.0
PARAMS = {"weekly_span": 20, "swing_lb": 20, "fvg_max_age": 40, "sweep_lb": 20,
          "min_wick_atr": 0.5, "rr": 3.5, "er_trend": 0.4, "er_chop": 0.2}
FRESH = ["DOGEUSDT", "DOTUSDT", "ATOMUSDT", "NEARUSDT", "LTCUSDT",
         "TRXUSDT", "UNIUSDT", "FILUSDT", "INJUSDT"]
ORIG = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
        "LINKUSDT", "AVAXUSDT"]
WINDOWS = [
    ("2025-07-05", "2025-10-03", "Jul-Okt 25"),
    ("2025-10-04", "2026-01-04", "Okt-Jan 25/26"),
    ("2026-01-05", "2026-04-04", "Jan-Apr 26"),
    ("2026-04-05", "2026-07-03", "Apr-Jul 26"),
]


def portfolio(coins, w_start, w_end, cfg):
    strat = get_strategy(STRAT)()
    rows = []
    for sym in coins:
        try:
            df = fetch_ohlcv(sym, TF, start="2021-01-01")
            if df.index[-1] < pd.Timestamp(w_start, tz="UTC"):
                continue
            wstart_ts = pd.Timestamp(w_start, tz="UTC")
            led = build_ledger(df.loc[:pd.Timestamp(w_end, tz="UTC")], wstart_ts,
                               strat, PARAMS, TF, cfg, 2.0, risk_pct=RISK)
            for t in led.itertuples():
                rows.append({"exit_time": t.exit_time, "symbol": sym, "side": t.side,
                             "pos_frac": t.pos_frac, "trade_ret": t.trade_ret})
        except Exception as e:
            print(f"    {sym}: ERR {e}")
    if not rows:
        return None
    allt = pd.DataFrame(rows).sort_values("exit_time").reset_index(drop=True)
    equity, peak, imp = 1.0, 1.0, []
    for t in allt.itertuples():
        impact = t.pos_frac * t.trade_ret
        equity *= (1 + impact)
        peak = max(peak, equity)
        imp.append({"exit_time": t.exit_time, "acct_impact": impact, "dd": equity / peak - 1})
    ledp = pd.DataFrame(imp)
    ch = funded_challenge(ledp.assign(exit_time=pd.to_datetime(ledp["exit_time"])))
    days = (pd.Timestamp(w_end) - pd.Timestamp(w_start)).days
    return {"n": len(allt), "wins": int((allt["trade_ret"] > 0).sum()),
            "total": equity - 1, "maxdd": ledp["dd"].min(),
            "freq": len(allt) / days * 7, "funded": ch["outcome"],
            "wr": float((allt["trade_ret"] > 0).mean())}


def main():
    cfg = load_config()
    L = ["# smc_final — sauberer Portfolio-Test auf neuen Daten", ""]
    L.append("_Echte Portfolio-Equity (nicht Summe der Coins), Positionsgröße aus dem "
             f"Entry-Stop, {RISK:.1%} Risiko/Trade. {TF}, eingefrorene Params._")
    L.append("")

    for name, coins in [("FRISCHER Basket (9 neue Coins)", FRESH),
                        ("Original-8 (korrigierte Buchhaltung)", ORIG)]:
        L.append(f"## {name}")
        L.append("")
        L.append("| Fenster | Trades | Freq/Wo | Treffer | Portfolio-Rendite | Max-DD | 6%-Limit | Funded |")
        L.append("|---|---|---|---|---|---|---|---|")
        pos, lim = 0, 0
        for w_start, w_end, wl in WINDOWS:
            r = portfolio(coins, w_start, w_end, cfg)
            if r is None:
                L.append(f"| {wl} | 0 | — | — | — | — | — | — |")
                continue
            pos += r["total"] > 0
            lim += r["maxdd"] > -0.06
            ok = "✅" if r["maxdd"] > -0.06 else "❌"
            L.append(f"| {wl} | {r['n']} | {r['freq']:.1f} | {r['wr']:.0%} | "
                     f"**{r['total']:+.1%}** | {r['maxdd']:.1%} | {ok} | {r['funded']} |")
            print(f"{name[:12]} {wl}: {r['n']}T {r['total']:+.1%} DD {r['maxdd']:.1%} {r['funded']}")
        L.append("")
        L.append(f"**Bilanz:** {pos}/{len(WINDOWS)} Fenster positiv · {lim}/{len(WINDOWS)} DD im Limit.")
        L.append("")

    L.append("_Portfolio-Rendite = gemeinsame Equity-Kurve bei 0,5% Risiko/Trade (realistisch), "
             "nicht die Summe der Einzel-Coins. Das ist die ehrliche Zahl._")
    DOC.write_text("\n".join(L), encoding="utf-8")
    print("geschrieben:", DOC)


if __name__ == "__main__":
    main()
