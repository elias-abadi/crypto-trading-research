"""Best-Of Sequenz: 90 Tage, 6 Coins, fokussiert auf die Gewinner.

Testet:
- Baseline: pa_trend_pocket (Referenz)
- Bisherige Gewinner: smc_fvg_fill, smc_confluence
- Neue Best-Of: smc_bestof, smc_adaptive, smc_elite

    python -m src.agent.smc_bestof_test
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

DOC = ROOT / "docs" / "SMC_BESTOF.md"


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
        ("smc_fvg_fill",     "SMC-V1"),
        ("smc_confluence",   "SMC-V1"),
        ("smc_bestof",       "BEST-OF"),
        ("smc_adaptive",     "BEST-OF"),
        ("smc_elite",        "BEST-OF"),
    ]

    # Parameter auf BTC Train
    print("Parameter-Training auf BTC...")
    df_btc = fetch_ohlcv("BTCUSDT", tf, start=cfg["data_start"])
    train_btc = get_segment(df_btc, "train", cfg["splits"]["train"],
                            cfg["splits"]["validation"])

    param_cache = {}
    for sname, _ in strats:
        strat = get_strategy(sname)()
        grid = strat.grid()
        wfo = walk_forward(train_btc, strat, tf,
                           cfg["walk_forward"]["train_days"],
                           cfg["walk_forward"]["test_days"], fees, slip)
        param_cache[sname] = wfo.selected_params
        print(f"  {sname}: {len(grid)} combos -> {wfo.selected_params}")

    # Tests
    all_rows = []
    strat_agg = {}

    print(f"\n{'='*70}")
    print(f"90-Tage-Test ({tf}) ueber {len(coins)} Coins")
    print(f"{'='*70}\n")

    for sname, typ in strats:
        strat = get_strategy(sname)()
        params = param_cache[sname]
        total_trades = 0; total_ret = 0; worst_dd = 0; n_pos = 0
        all_wr = []; all_pf = []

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
                       "pf": pf_v, "rr": st.get("rr", np.nan),
                       "f_ret": f["ret"], "f_dd": f["dd"], "f_out": f["out"]}
                all_rows.append(row)

                total_trades += st["n_trades"]
                total_ret += f["ret"]
                if f["dd"] < worst_dd: worst_dd = f["dd"]
                if f["ret"] > 0: n_pos += 1
                if wr > 0: all_wr.append(wr)
                if not np.isnan(pf_v): all_pf.append(pf_v)

                wr_s = f"{wr:.0%}" if wr > 0 else "-"
                print(f"  {typ:8s} {sname:18s} {coin:10s} "
                      f"{st['n_trades']:3d}T WR {wr_s:>4s} "
                      f"Ret {bt['total_return']:+6.1%} DD {bt['max_drawdown']:+6.1%} "
                      f"F:{f['out']}")

            except Exception as e:
                print(f"  {typ:8s} {sname:18s} {coin:10s} ERR: {e}")
                all_rows.append({"strat": sname, "typ": typ, "coin": coin,
                                 "trades": 0, "wr": 0, "ret": 0, "dd": 0,
                                 "pf": 0, "rr": 0,
                                 "f_ret": 0, "f_dd": 0, "f_out": "ERR"})

        avg_wr = np.mean(all_wr) if all_wr else 0
        avg_pf = np.mean(all_pf) if all_pf else 0
        strat_agg[sname] = {
            "typ": typ, "total_trades": total_trades,
            "avg_ret": total_ret / len(coins),
            "total_ret": total_ret, "worst_dd": worst_dd,
            "n_positive": n_pos, "n_coins": len(coins),
            "avg_wr": avg_wr, "avg_pf": avg_pf,
        }
        print(f"  {'':8s} {'--- TOTAL ---':18s} {'':10s} "
              f"{total_trades:3d}T WR {avg_wr:.0%} "
              f"Ret {total_ret:+6.1%} DD {worst_dd:+6.1%} "
              f"{n_pos}/{len(coins)} pos\n")

    # --- Report ---
    end_d = datetime.utcnow().strftime("%Y-%m-%d")
    start_d = (datetime.utcnow() - timedelta(days=days)).strftime("%Y-%m-%d")

    L = ["# Best-Of Sequenz: SMC-Strategien im Vergleich", ""]
    L.append(f"_{tf}, {start_d} bis {end_d}, {len(coins)} Coins, "
             f"0.5% Risk/Trade._")
    L.append("")

    # Ranking-Tabelle
    L.append("## Ranking (nach Gesamt-Rendite)")
    L.append("")
    L.append("| # | Typ | Strategie | Trades | Avg WR | Avg PF | "
             "Coins+ | Gesamt-Ret | Avg/Coin | Worst-DD | Verdikt |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|")

    ranked = sorted(strat_agg.items(),
                    key=lambda x: x[1]["total_ret"], reverse=True)
    for i, (sname, a) in enumerate(ranked, 1):
        v = ("STARK" if a["total_ret"] > 0.10 and a["worst_dd"] > -0.06 else
             "GUT" if a["total_ret"] > 0 and a["worst_dd"] > -0.06 else
             "SCHWACH" if a["total_ret"] > 0 else
             "FLAT" if a["total_trades"] == 0 else "NEGATIV")
        wr_s = f"{a['avg_wr']:.0%}" if a['avg_wr'] > 0 else "-"
        pf_s = f"{a['avg_pf']:.2f}" if a['avg_pf'] > 0 else "-"
        L.append(f"| {i} | {a['typ']} | `{sname}` | {a['total_trades']} | "
                 f"{wr_s} | {pf_s} | "
                 f"{a['n_positive']}/{a['n_coins']} | "
                 f"**{a['total_ret']:+.1%}** | {a['avg_ret']:+.2%} | "
                 f"{a['worst_dd']:.1%} | **{v}** |")
    L.append("")

    # Detail pro Strategie
    L.append("## Detail pro Coin")
    L.append("")
    for sname, typ in strats:
        rows = [r for r in all_rows if r["strat"] == sname]
        a = strat_agg[sname]
        L.append(f"### {a['typ']}: `{sname}`")
        L.append("")
        L.append("| Coin | Trades | WR | Ret | DD | PF | Funded |")
        L.append("|---|---|---|---|---|---|---|")
        for r in rows:
            wr = f"{r['wr']:.0%}" if r['wr'] > 0 else "-"
            pf = f"{r['pf']:.2f}" if not np.isnan(r.get('pf', np.nan)) and r['pf'] != 0 else "-"
            L.append(f"| {r['coin']} | {r['trades']} | {wr} | "
                     f"{r['ret']:+.1%} | {r['dd']:.1%} | {pf} | "
                     f"**{r['f_out']}** |")
        L.append(f"| **GESAMT** | **{a['total_trades']}** | "
                 f"**{a['avg_wr']:.0%}** | "
                 f"**{a['total_ret']:+.1%}** | **{a['worst_dd']:.1%}** | "
                 f"**{a['avg_pf']:.2f}** | |")
        L.append("")

    L.append("_Fixierte BTC-Params, keine Nachoptimierung._")

    DOC.write_text("\n".join(L), encoding="utf-8")
    print(f"Report: {DOC}")


if __name__ == "__main__":
    main()
