"""90-Tage Multi-Coin Test: Kernstrategien im Vergleich.

Nur die relevanten Strategien:
- Baselines: pa_trend_pocket, pa_tp_bear_slope
- SMC: smc_fvg_fill, smc_confluence
- Hybrid: hybrid_smc_tp, hybrid_fvg_tp, hybrid_smc_all

    python -m src.agent.smc_multi90
"""
import warnings
warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
from datetime import datetime, timedelta

from src.backtest.engine import PERIODS_PER_YEAR, run_backtest
from src.backtest.walkforward import walk_forward
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.data.splits import get_segment
from src.metrics.core import max_drawdown, sharpe
from src.metrics.trades import compute_trade_stats
from src.strategies.registry import get_strategy

DOC = ROOT / "docs" / "SMC_MULTI90.md"


def funded_eq(trades, risk=0.005, account=5000.0, dd_limit=0.06):
    if len(trades) == 0:
        return {"n": 0, "ret": 0, "dd": 0, "out": "SKIP"}
    eq = account; peak = account; wdd = 0
    for _, t in trades.iterrows():
        tr = float(t["return"])
        sd = max(abs(tr) if tr < 0 else 0.03, 0.005)
        pf = min(risk / sd, 1.0)
        eq += pf * tr * eq
        peak = max(peak, eq)
        dd = (eq - peak) / peak
        if dd < wdd: wdd = dd
        if dd <= -dd_limit:
            return {"n": len(trades), "ret": (eq-account)/account, "dd": wdd, "out": "FAIL_DD"}
    ret = (eq - account) / account
    out = "PASS" if ret >= 0.05 else ("OFFEN" if ret > 0 else "FAIL")
    return {"n": len(trades), "ret": ret, "dd": wdd, "out": out}


def main():
    cfg = load_config()
    fees, slip = cfg["costs"]["fees"], cfg["costs"]["slippage"]
    tf = "8h"
    days = 90
    ppy = PERIODS_PER_YEAR[tf]

    coins = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT"]

    strats = [
        ("pa_trend_pocket",  "BASELINE"),
        ("pa_tp_bear_slope", "BASELINE"),
        ("smc_fvg_fill",     "SMC"),
        ("smc_confluence",   "SMC"),
        ("hybrid_smc_tp",    "HYBRID"),
        ("hybrid_fvg_tp",    "HYBRID"),
        ("hybrid_smc_all",   "HYBRID"),
    ]

    # WFO auf BTC Train fuer Parameter
    print("Parameter-Training auf BTC...")
    df_btc = fetch_ohlcv("BTCUSDT", tf, start=cfg["data_start"])
    train_btc = get_segment(df_btc, "train", cfg["splits"]["train"],
                            cfg["splits"]["validation"])

    param_cache = {}
    for sname, _ in strats:
        strat = get_strategy(sname)()
        wfo = walk_forward(train_btc, strat, tf,
                           cfg["walk_forward"]["train_days"],
                           cfg["walk_forward"]["test_days"], fees, slip)
        param_cache[sname] = wfo.selected_params
        print(f"  {sname}: params={wfo.selected_params}")

    # Ergebnis-Sammlung
    all_rows = []   # (strat, typ, coin, trades, wr, ret, dd, pf, funded_out)
    strat_agg = {}  # strat -> aggregierte Metriken

    print(f"\n90-Tage-Test ({tf}) ueber {len(coins)} Coins\n")

    for sname, typ in strats:
        strat = get_strategy(sname)()
        params = param_cache[sname]
        total_trades = 0
        total_ret = 0
        worst_dd = 0
        n_pos = 0
        coin_results = []

        for coin in coins:
            try:
                df = fetch_ohlcv(coin, tf, start="2025-01-01")
                cutoff = df.index[-1] - pd.Timedelta(days=days)
                seg = df.loc[cutoff:]

                bt = run_backtest(seg, strat, params, tf, fees, slip)
                st = bt["stats"]
                f = funded_eq(bt["trades"])

                wr = st["win_rate"] if not np.isnan(st.get("win_rate", np.nan)) else 0
                pf_v = st.get("profit_factor", np.nan)

                row = {"strat": sname, "typ": typ, "coin": coin,
                       "trades": st["n_trades"], "wr": wr,
                       "ret": bt["total_return"], "dd": bt["max_drawdown"],
                       "pf": pf_v,
                       "f_ret": f["ret"], "f_dd": f["dd"], "f_out": f["out"]}
                all_rows.append(row)
                coin_results.append(row)

                total_trades += st["n_trades"]
                total_ret += f["ret"]
                if f["dd"] < worst_dd: worst_dd = f["dd"]
                if f["ret"] > 0: n_pos += 1

                wr_s = f"{wr:.0%}" if wr > 0 else "-"
                print(f"  {typ:8s} {sname:22s} {coin:10s} "
                      f"{st['n_trades']:3d} trades, WR {wr_s:>4s}, "
                      f"Ret {bt['total_return']:+6.1%}, DD {bt['max_drawdown']:+6.1%}, "
                      f"Funded {f['out']}")

            except Exception as e:
                print(f"  {typ:8s} {sname:22s} {coin:10s} FEHLER: {e}")
                all_rows.append({"strat": sname, "typ": typ, "coin": coin,
                                 "trades": 0, "wr": 0, "ret": 0, "dd": 0,
                                 "pf": 0, "f_ret": 0, "f_dd": 0, "f_out": "ERR"})

        strat_agg[sname] = {
            "typ": typ, "total_trades": total_trades,
            "avg_ret": total_ret / len(coins),
            "total_ret": total_ret,
            "worst_dd": worst_dd,
            "n_positive": n_pos,
            "n_coins": len(coins),
        }
        print(f"  {'':8s} {'GESAMT':22s} {'':10s} "
              f"{total_trades:3d} trades, {n_pos}/{len(coins)} positiv, "
              f"Summe {total_ret:+.1%}, Worst-DD {worst_dd:.1%}")
        print()

    # --- Report schreiben ---
    end_d = datetime.utcnow().strftime("%Y-%m-%d")
    start_d = (datetime.utcnow() - timedelta(days=days)).strftime("%Y-%m-%d")

    L = ["# Multi-Coin 90-Tage-Vergleich: SMC vs. Baseline", ""]
    L.append(f"_{tf}, {start_d} bis {end_d}, {len(coins)} Coins, "
             f"0.5% Risk/Trade, eingefrorene BTC-Params._")
    L.append("")

    # Aggregierte Uebersicht
    L.append("## Aggregierte Uebersicht (nach Gesamt-Rendite)")
    L.append("")
    L.append("| # | Typ | Strategie | Trades | Coins positiv | "
             "Gesamt-Ret | Avg-Ret/Coin | Worst-DD | Verdikt |")
    L.append("|---|---|---|---|---|---|---|---|---|")

    ranked_agg = sorted(strat_agg.items(),
                        key=lambda x: x[1]["total_ret"], reverse=True)
    for i, (sname, a) in enumerate(ranked_agg, 1):
        verdict = "STARK" if a["total_ret"] > 0.05 and a["worst_dd"] > -0.06 else \
                  "GUT" if a["total_ret"] > 0 and a["worst_dd"] > -0.06 else \
                  "SCHWACH" if a["total_ret"] > 0 else \
                  "FLAT" if a["total_trades"] == 0 else "NEGATIV"
        L.append(f"| {i} | {a['typ']} | `{sname}` | {a['total_trades']} | "
                 f"{a['n_positive']}/{a['n_coins']} | "
                 f"{a['total_ret']:+.1%} | {a['avg_ret']:+.2%} | "
                 f"{a['worst_dd']:.1%} | **{verdict}** |")
    L.append("")

    # Detail pro Strategie
    L.append("## Detail pro Coin")
    L.append("")
    for sname, _ in strats:
        typ = strat_agg[sname]["typ"]
        rows = [r for r in all_rows if r["strat"] == sname]
        L.append(f"### {typ}: `{sname}`")
        L.append("")
        L.append("| Coin | Trades | WR | Rendite | DD | PF | Funded |")
        L.append("|---|---|---|---|---|---|---|")
        for r in rows:
            wr = f"{r['wr']:.0%}" if r['wr'] > 0 else "-"
            pf = f"{r['pf']:.2f}" if not np.isnan(r.get('pf', np.nan)) and r['pf'] != 0 else "-"
            L.append(f"| {r['coin']} | {r['trades']} | {wr} | "
                     f"{r['ret']:+.1%} | {r['dd']:.1%} | {pf} | "
                     f"**{r['f_out']}** |")
        a = strat_agg[sname]
        L.append(f"| **GESAMT** | **{a['total_trades']}** | | "
                 f"**{a['total_ret']:+.1%}** | **{a['worst_dd']:.1%}** | | |")
        L.append("")

    # Fazit
    L.append("## Fazit")
    L.append("")
    best = ranked_agg[0] if ranked_agg else None
    if best:
        sn, a = best
        L.append(f"**Bester Ansatz: `{sn}` ({a['typ']})** mit {a['total_ret']:+.1%} "
                 f"Gesamt-Rendite ueber {a['n_coins']} Coins, "
                 f"{a['n_positive']}/{a['n_coins']} positiv, "
                 f"Worst-DD {a['worst_dd']:.1%}.")
    L.append("")
    L.append("_Fixierte BTC-Params, keine Nachoptimierung._")

    DOC.write_text("\n".join(L), encoding="utf-8")
    print(f"\nReport: {DOC}")


if __name__ == "__main__":
    main()
