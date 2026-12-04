"""Finale Validierung: smc_final auf ZWEI verschiedenen 90-Tage-Fenstern.

Fenster 1: Jan-Apr 2026 (KOMPLETT FRISCH, nie getestet)
Fenster 2: Apr-Jul 2026 (das bekannte Fenster, zur Kontrolle)

8 Coins, 8h Timeframe, 0.5% Risk.

    python -m src.agent.smc_final_test
"""
import warnings
warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
from datetime import datetime, timedelta

from src.backtest.engine import PERIODS_PER_YEAR, run_backtest
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.metrics.core import max_drawdown, sharpe
from src.metrics.trades import compute_trade_stats
from src.strategies.registry import get_strategy

DOC = ROOT / "docs" / "SMC_FINAL.md"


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


def test_window(strat, params, tf, coins, window_start, window_end,
                fees, slip, label):
    """Testet eine Strategie auf einem Zeitfenster ueber mehrere Coins."""
    ppy = PERIODS_PER_YEAR[tf]
    rows = []
    total_trades = 0; total_ret = 0; worst_dd = 0; n_pos = 0
    all_wr = []; all_pf = []; all_sharpes = []

    print(f"\n  {label}: {window_start} bis {window_end}")

    for coin in coins:
        try:
            # Daten laden mit Warmup
            warmup = pd.Timestamp(window_start) - pd.Timedelta(days=60)
            df = fetch_ohlcv(coin, tf, start=warmup.strftime("%Y-%m-%d"))
            seg = df.loc[window_start:window_end]

            if len(seg) < 10:
                rows.append({"coin": coin, "trades": 0, "wr": 0, "ret": 0,
                             "dd": 0, "pf": 0, "sharpe": 0,
                             "f_ret": 0, "f_dd": 0, "f_out": "NO_DATA"})
                continue

            bt = run_backtest(seg, strat, params, tf, fees, slip)
            st = bt["stats"]
            f = funded_eq(bt["trades"])
            s = sharpe(bt["returns"], ppy)

            wr = st["win_rate"] if not np.isnan(st.get("win_rate", np.nan)) else 0
            pf_v = st.get("profit_factor", np.nan)
            exp = st.get("expectancy", np.nan)

            row = {"coin": coin, "trades": st["n_trades"], "wr": wr,
                   "ret": bt["total_return"], "dd": bt["max_drawdown"],
                   "pf": pf_v, "sharpe": s, "exp": exp,
                   "f_ret": f["ret"], "f_dd": f["dd"], "f_out": f["out"]}
            rows.append(row)

            total_trades += st["n_trades"]
            total_ret += f["ret"]
            if f["dd"] < worst_dd: worst_dd = f["dd"]
            if f["ret"] > 0: n_pos += 1
            if wr > 0: all_wr.append(wr)
            if not np.isnan(pf_v) and pf_v != 0: all_pf.append(pf_v)
            if not np.isnan(s): all_sharpes.append(s)

            wr_s = f"{wr:.0%}" if wr > 0 else "-"
            print(f"    {coin:10s} {st['n_trades']:3d}T WR {wr_s:>4s} "
                  f"Ret {bt['total_return']:+6.1%} DD {bt['max_drawdown']:+6.1%} "
                  f"F:{f['out']}")

        except Exception as e:
            print(f"    {coin:10s} ERR: {e}")
            rows.append({"coin": coin, "trades": 0, "wr": 0, "ret": 0,
                         "dd": 0, "pf": 0, "sharpe": 0,
                         "f_ret": 0, "f_dd": 0, "f_out": "ERR"})

    avg_wr = np.mean(all_wr) if all_wr else 0
    avg_pf = np.mean(all_pf) if all_pf else 0
    avg_sharpe = np.mean(all_sharpes) if all_sharpes else 0

    agg = {"total_trades": total_trades, "total_ret": total_ret,
           "worst_dd": worst_dd, "n_positive": n_pos,
           "n_coins": len(coins), "avg_wr": avg_wr,
           "avg_pf": avg_pf, "avg_sharpe": avg_sharpe}

    print(f"    {'TOTAL':10s} {total_trades:3d}T WR {avg_wr:4.0%} "
          f"PF {avg_pf:5.2f} Sharpe {avg_sharpe:+5.2f} "
          f"Ret {total_ret:+6.1%} {n_pos}/{len(coins)} pos")

    return rows, agg


def main():
    cfg = load_config()
    fees, slip = cfg["costs"]["fees"], cfg["costs"]["slippage"]
    tf = "8h"

    coins = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT",
             "XRPUSDT", "ADAUSDT", "LINKUSDT", "AVAXUSDT"]

    # Finale Strategie + Vergleich
    strat_configs = [
        ("smc_final",    "FINAL"),
        ("smc_adaptive", "TOP-3"),
        ("smc_bestof",   "TOP-3"),
        ("pa_trend_pocket", "BASELINE"),
    ]

    # Zwei 90-Tage-Fenster
    windows = [
        ("2026-01-05", "2026-04-04", "Jan-Apr 2026 (FRISCH)"),
        ("2026-04-05", "2026-07-03", "Apr-Jul 2026 (bekannt)"),
    ]

    print("=" * 70)
    print("FINALE VALIDIERUNG: smc_final vs. Top-3 vs. Baseline")
    print("=" * 70)

    # Eingefrorene Params (1 Grid-Punkt)
    params_fixed = {
        "weekly_span": 20, "swing_lb": 20, "fvg_max_age": 40,
        "sweep_lb": 20, "min_wick_atr": 0.5, "rr": 3.5,
        "er_trend": 0.4, "er_chop": 0.2,
    }
    # Fuer adaptive/bestof: beste Params aus WFO (aus vorherigem Test)
    params_adaptive = {
        "weekly_span": 20, "swing_lb": 20, "fvg_max_age": 40,
        "sweep_lb": 20, "min_wick_atr": 0.5, "rr": 3.5,
        "er_trend": 0.4, "er_chop": 0.2,
    }
    params_bestof = {
        "weekly_span": 20, "swing_lb": 20, "fvg_max_age": 40,
        "sweep_lb": 20, "min_wick_atr": 0.5, "rr": 3.5, "er_min": 0.2,
    }
    params_baseline = {
        "atr_window": 14, "daily_span": 20, "sl_atr": 3.0,
        "sl_trail": True, "weekly_span": 20,
    }

    param_map = {
        "smc_final": params_fixed,
        "smc_adaptive": params_adaptive,
        "smc_bestof": params_bestof,
        "pa_trend_pocket": params_baseline,
    }

    all_data = {}  # (sname, window_label) -> (rows, agg)

    for sname, typ in strat_configs:
        strat = get_strategy(sname)()
        params = param_map[sname]
        print(f"\n{'='*70}")
        print(f"{typ}: {sname}")

        for w_start, w_end, w_label in windows:
            rows, agg = test_window(strat, params, tf, coins,
                                    w_start, w_end, fees, slip, w_label)
            all_data[(sname, w_label)] = (rows, agg)

    # --- Report ---
    L = ["# Finale Validierung: smc_final", ""]
    L.append(f"_8h, 8 Coins, 0.5% Risk/Trade, eingefrorene Params._")
    L.append("")
    L.append("> **Fenster 1** (Jan-Apr 2026): KOMPLETT FRISCH, nie zuvor getestet.")
    L.append("> **Fenster 2** (Apr-Jul 2026): das bekannte Fenster zur Kontrolle.")
    L.append("")

    # Haupttabelle
    L.append("## Vergleich ueber beide Fenster")
    L.append("")
    L.append("| Typ | Strategie | Fenster | Trades | WR | PF | Sharpe | "
             "Coins+ | **Gesamt-Ret** | Worst-DD |")
    L.append("|---|---|---|---|---|---|---|---|---|---|")

    for sname, typ in strat_configs:
        for _, _, w_label in windows:
            rows, a = all_data[(sname, w_label)]
            short_label = "Jan-Apr" if "Jan" in w_label else "Apr-Jul"
            wr_s = f"{a['avg_wr']:.0%}" if a['avg_wr'] > 0 else "-"
            pf_s = f"{a['avg_pf']:.2f}" if a['avg_pf'] > 0 else "-"
            L.append(f"| {typ} | `{sname}` | {short_label} | "
                     f"{a['total_trades']} | {wr_s} | {pf_s} | "
                     f"{a['avg_sharpe']:+.2f} | "
                     f"{a['n_positive']}/{a['n_coins']} | "
                     f"**{a['total_ret']:+.1%}** | {a['worst_dd']:.1%} |")
    L.append("")

    # Detail smc_final
    L.append("## Detail: `smc_final`")
    L.append("")
    for _, _, w_label in windows:
        rows, a = all_data[("smc_final", w_label)]
        short_label = "Jan-Apr" if "Jan" in w_label else "Apr-Jul"
        L.append(f"### {short_label} 2026")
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

    # Fazit
    L.append("## Fazit")
    L.append("")
    f1 = all_data.get(("smc_final", "Jan-Apr 2026 (FRISCH)"))
    f2 = all_data.get(("smc_final", "Apr-Jul 2026 (bekannt)"))
    b1 = all_data.get(("pa_trend_pocket", "Jan-Apr 2026 (FRISCH)"))
    b2 = all_data.get(("pa_trend_pocket", "Apr-Jul 2026 (bekannt)"))
    if f1 and f2 and b1 and b2:
        f1_ret = f1[1]["total_ret"]; f2_ret = f2[1]["total_ret"]
        b1_ret = b1[1]["total_ret"]; b2_ret = b2[1]["total_ret"]
        L.append(f"| Metrik | smc_final | Baseline |")
        L.append(f"|---|---|---|")
        L.append(f"| Jan-Apr (frisch) | **{f1_ret:+.1%}** | {b1_ret:+.1%} |")
        L.append(f"| Apr-Jul (bekannt) | **{f2_ret:+.1%}** | {b2_ret:+.1%} |")
        L.append(f"| Summe | **{f1_ret+f2_ret:+.1%}** | {b1_ret+b2_ret:+.1%} |")
    L.append("")
    L.append("_Eingefrorene Params, keine Nachoptimierung, zwei unabhaengige Fenster._")

    DOC.write_text("\n".join(L), encoding="utf-8")
    print(f"\nReport: {DOC}")


if __name__ == "__main__":
    main()
