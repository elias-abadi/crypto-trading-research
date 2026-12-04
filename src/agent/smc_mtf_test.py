"""Multi-Timeframe Deep-Test: Top 3 SMC-Strategien.

smc_bestof, smc_adaptive, smc_elite auf 4h, 8h, 12h, 1d
ueber 6 Coins, 90 Tage.

    python -m src.agent.smc_mtf_test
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

DOC = ROOT / "docs" / "SMC_MTF_DEEP.md"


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
    days = 90

    coins = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT"]
    timeframes = ["4h", "8h", "12h", "1d"]
    strat_names = ["smc_bestof", "smc_adaptive", "smc_elite"]

    # Parameter-Training auf BTC pro TF
    print("Parameter-Training auf BTC pro Timeframe...")
    param_cache = {}  # (sname, tf) -> params
    for tf in timeframes:
        df_btc = fetch_ohlcv("BTCUSDT", tf, start=cfg["data_start"])
        train = get_segment(df_btc, "train", cfg["splits"]["train"],
                            cfg["splits"]["validation"])
        for sname in strat_names:
            strat = get_strategy(sname)()
            grid = strat.grid()
            wfo = walk_forward(train, strat, tf,
                               cfg["walk_forward"]["train_days"],
                               cfg["walk_forward"]["test_days"], fees, slip)
            param_cache[(sname, tf)] = wfo.selected_params
            print(f"  {sname} {tf}: {len(grid)} combos -> done")

    # Tests
    all_rows = []
    combo_agg = {}  # (sname, tf) -> aggregierte Metriken

    print(f"\n{'='*75}")
    print(f"90-Tage Multi-TF Test ueber {len(coins)} Coins")
    print(f"{'='*75}\n")

    for sname in strat_names:
        for tf in timeframes:
            strat = get_strategy(sname)()
            params = param_cache[(sname, tf)]
            ppy = PERIODS_PER_YEAR[tf]
            total_trades = 0; total_ret = 0; worst_dd = 0; n_pos = 0
            all_wr = []; all_pf = []; all_sharpes = []

            for coin in coins:
                try:
                    df = fetch_ohlcv(coin, tf, start="2025-01-01")
                    cutoff = df.index[-1] - pd.Timedelta(days=days)
                    seg = df.loc[cutoff:]

                    bt = run_backtest(seg, strat, params, tf, fees, slip)
                    st = bt["stats"]
                    f = funded_eq(bt["trades"])
                    s = sharpe(bt["returns"], ppy)

                    wr = st["win_rate"] if not np.isnan(st.get("win_rate", np.nan)) else 0
                    pf_v = st.get("profit_factor", np.nan)

                    row = {"strat": sname, "tf": tf, "coin": coin,
                           "trades": st["n_trades"], "wr": wr,
                           "ret": bt["total_return"], "dd": bt["max_drawdown"],
                           "pf": pf_v, "sharpe": s,
                           "f_ret": f["ret"], "f_dd": f["dd"], "f_out": f["out"]}
                    all_rows.append(row)

                    total_trades += st["n_trades"]
                    total_ret += f["ret"]
                    if f["dd"] < worst_dd: worst_dd = f["dd"]
                    if f["ret"] > 0: n_pos += 1
                    if wr > 0: all_wr.append(wr)
                    if not np.isnan(pf_v) and pf_v != 0: all_pf.append(pf_v)
                    if not np.isnan(s): all_sharpes.append(s)

                except Exception as e:
                    all_rows.append({"strat": sname, "tf": tf, "coin": coin,
                                     "trades": 0, "wr": 0, "ret": 0, "dd": 0,
                                     "pf": 0, "sharpe": 0,
                                     "f_ret": 0, "f_dd": 0, "f_out": "ERR"})

            avg_wr = np.mean(all_wr) if all_wr else 0
            avg_pf = np.mean(all_pf) if all_pf else 0
            avg_sharpe = np.mean(all_sharpes) if all_sharpes else 0
            combo_agg[(sname, tf)] = {
                "total_trades": total_trades, "avg_ret": total_ret / len(coins),
                "total_ret": total_ret, "worst_dd": worst_dd,
                "n_positive": n_pos, "n_coins": len(coins),
                "avg_wr": avg_wr, "avg_pf": avg_pf, "avg_sharpe": avg_sharpe,
            }
            print(f"  {sname:16s} {tf:3s}  {total_trades:3d}T "
                  f"WR {avg_wr:4.0%}  PF {avg_pf:5.2f}  "
                  f"Sharpe {avg_sharpe:+5.2f}  "
                  f"Ret {total_ret:+6.1%}  DD {worst_dd:+6.1%}  "
                  f"{n_pos}/{len(coins)} pos")
        print()

    # --- Report ---
    end_d = datetime.utcnow().strftime("%Y-%m-%d")
    start_d = (datetime.utcnow() - timedelta(days=days)).strftime("%Y-%m-%d")

    L = ["# Multi-Timeframe Deep-Test: Top 3 SMC-Strategien", ""]
    L.append(f"_{start_d} bis {end_d}, {len(coins)} Coins, "
             f"4 Timeframes, 0.5% Risk/Trade._")
    L.append("")

    # Haupttabelle: alle Kombis
    L.append("## Alle Kombinationen (nach Gesamt-Rendite)")
    L.append("")
    L.append("| # | Strategie | TF | Trades | WR | PF | Sharpe | "
             "Coins+ | Gesamt-Ret | Avg/Coin | Worst-DD |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|")

    ranked = sorted(combo_agg.items(),
                    key=lambda x: x[1]["total_ret"], reverse=True)
    for i, ((sname, tf), a) in enumerate(ranked, 1):
        wr_s = f"{a['avg_wr']:.0%}" if a['avg_wr'] > 0 else "-"
        pf_s = f"{a['avg_pf']:.2f}" if a['avg_pf'] > 0 else "-"
        L.append(f"| {i} | `{sname}` | {tf} | {a['total_trades']} | "
                 f"{wr_s} | {pf_s} | {a['avg_sharpe']:+.2f} | "
                 f"{a['n_positive']}/{a['n_coins']} | "
                 f"**{a['total_ret']:+.1%}** | {a['avg_ret']:+.2%} | "
                 f"{a['worst_dd']:.1%} |")
    L.append("")

    # Beste Kombi pro Strategie
    L.append("## Bester Timeframe pro Strategie")
    L.append("")
    for sname in strat_names:
        combos = [(tf, combo_agg[(sname, tf)]) for tf in timeframes]
        best_tf, best_a = max(combos, key=lambda x: x[1]["total_ret"])
        L.append(f"- **`{sname}`**: bester TF = **{best_tf}** "
                 f"(Ret {best_a['total_ret']:+.1%}, "
                 f"{best_a['n_positive']}/{best_a['n_coins']} positiv, "
                 f"PF {best_a['avg_pf']:.2f}, "
                 f"Sharpe {best_a['avg_sharpe']:+.2f})")
    L.append("")

    # Detail: Top 3 Kombis
    top3 = ranked[:3]
    L.append("## Detail: Top 3 Kombinationen")
    L.append("")
    for rank, ((sname, tf), a) in enumerate(top3, 1):
        rows = [r for r in all_rows if r["strat"] == sname and r["tf"] == tf]
        L.append(f"### #{rank}: `{sname}` {tf}")
        L.append("")
        L.append("| Coin | Trades | WR | Ret | DD | PF | Sharpe | Funded |")
        L.append("|---|---|---|---|---|---|---|---|")
        for r in sorted(rows, key=lambda x: x["ret"], reverse=True):
            wr = f"{r['wr']:.0%}" if r['wr'] > 0 else "-"
            pf = f"{r['pf']:.2f}" if not np.isnan(r.get('pf', np.nan)) and r['pf'] != 0 else "-"
            sh = f"{r['sharpe']:+.2f}" if not np.isnan(r.get('sharpe', np.nan)) else "-"
            L.append(f"| {r['coin']} | {r['trades']} | {wr} | "
                     f"{r['ret']:+.1%} | {r['dd']:.1%} | {pf} | {sh} | "
                     f"**{r['f_out']}** |")
        L.append(f"| **GESAMT** | **{a['total_trades']}** | "
                 f"**{a['avg_wr']:.0%}** | "
                 f"**{a['total_ret']:+.1%}** | **{a['worst_dd']:.1%}** | "
                 f"**{a['avg_pf']:.2f}** | **{a['avg_sharpe']:+.2f}** | |")
        L.append("")

    # TF-Heatmap
    L.append("## Timeframe-Heatmap (Gesamt-Rendite)")
    L.append("")
    L.append("| Strategie | 4h | 8h | 12h | 1d |")
    L.append("|---|---|---|---|---|")
    for sname in strat_names:
        vals = []
        for tf in timeframes:
            r = combo_agg[(sname, tf)]["total_ret"]
            vals.append(f"**{r:+.1%}**" if r > 0.05 else f"{r:+.1%}")
        L.append(f"| `{sname}` | {' | '.join(vals)} |")
    L.append("")

    L.append("_Fixierte BTC-Params pro TF, keine Nachoptimierung._")

    DOC.write_text("\n".join(L), encoding="utf-8")
    print(f"\nReport: {DOC}")


if __name__ == "__main__":
    main()
