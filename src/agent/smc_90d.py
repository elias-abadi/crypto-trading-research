"""90-Tage-Vergleichstest: alle SMC + Hybrid + Baseline auf BTC.

Einfach, schnell, uebersichtlich. Letzte 90 Tage, 0.5% Risk, Funded-Metriken.

    python -m src.agent.smc_90d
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
from src.strategies.registry import get_family, get_strategy

DOC = ROOT / "docs" / "SMC_90D_TEST.md"


def funded_equity(trades, risk_per_trade=0.005, account=5000.0, max_dd_limit=0.06):
    if len(trades) == 0:
        return {"n": 0, "ret": 0, "dd": 0, "outcome": "SKIP"}
    equity = account; peak = account; worst_dd = 0
    for _, t in trades.iterrows():
        tr = float(t["return"])
        sd = max(abs(tr) if tr < 0 else 0.03, 0.005)
        pf = min(risk_per_trade / sd, 1.0)
        equity += pf * tr * equity
        peak = max(peak, equity)
        dd = (equity - peak) / peak
        if dd < worst_dd: worst_dd = dd
        if dd <= -max_dd_limit:
            return {"n": len(trades), "ret": (equity-account)/account,
                    "dd": worst_dd, "outcome": "FAIL_DD"}
    ret = (equity - account) / account
    outcome = "PASS" if ret >= 0.05 else ("OFFEN" if ret > 0 else "FAIL")
    return {"n": len(trades), "ret": ret, "dd": worst_dd, "outcome": outcome}


def main():
    cfg = load_config()
    fees, slip = cfg["costs"]["fees"], cfg["costs"]["slippage"]
    symbol = "BTCUSDT"
    tf = "8h"

    # Alle Strategien die wir testen wollen
    test_configs = [
        # Baselines
        ("pa_trend_pocket", "BASELINE"),
        ("pa_tp_bear_slope", "BASELINE"),
        # SMC
        ("smc_ob_trend", "SMC"),
        ("smc_fvg_fill", "SMC"),
        ("smc_sweep_reclaim", "SMC"),
        ("smc_confluence", "SMC"),
        # Hybrid
        ("hybrid_smc_tp", "HYBRID"),
        ("hybrid_fvg_tp", "HYBRID"),
        ("hybrid_smc_all", "HYBRID"),
    ]

    # WFO auf Train fuer Parameter-Selektion
    print("Lade Daten und trainiere...")
    df_full = fetch_ohlcv(symbol, tf, start=cfg["data_start"])
    train = get_segment(df_full, "train", cfg["splits"]["train"],
                        cfg["splits"]["validation"])

    # Letzte 90 Tage als Test-Segment (komplett OOS)
    days = 90
    cutoff = df_full.index[-1] - pd.Timedelta(days=days)
    test_seg = df_full.loc[cutoff:]
    test_start = test_seg.index[0].strftime("%Y-%m-%d")
    test_end = test_seg.index[-1].strftime("%Y-%m-%d")
    ppy = PERIODS_PER_YEAR[tf]

    results = []
    print(f"\nTest-Fenster: {test_start} bis {test_end} ({days} Tage)\n")

    for strat_name, typ in test_configs:
        try:
            strat = get_strategy(strat_name)()
            grid_size = len(strat.grid())
            print(f"  {typ:8s} {strat_name:25s} ({grid_size:2d} combos)...", end=" ")

            # WFO auf Train
            wfo = walk_forward(train, strat, tf,
                               cfg["walk_forward"]["train_days"],
                               cfg["walk_forward"]["test_days"], fees, slip)
            params = wfo.selected_params

            # Train-Metriken
            bt_train = run_backtest(train, strat, params, tf, fees, slip)
            st_train = bt_train["stats"]

            # 90-Tage OOS Test
            bt_test = run_backtest(test_seg, strat, params, tf, fees, slip)
            st_test = bt_test["stats"]
            test_returns = bt_test["returns"]
            test_sharpe = sharpe(test_returns, ppy)
            test_dd = max_drawdown(test_returns)
            test_total = bt_test["total_return"]

            # Funded
            funded = funded_equity(bt_test["trades"])

            r = {
                "typ": typ, "name": strat_name,
                # Train
                "t_sharpe": wfo.oos_sharpe, "t_ret": wfo.oos_total_return,
                "t_trades": st_train["n_trades"], "t_wr": st_train["win_rate"],
                "t_pf": st_train.get("profit_factor", np.nan),
                # 90d OOS
                "oos_sharpe": test_sharpe, "oos_ret": test_total,
                "oos_dd": test_dd, "oos_trades": st_test["n_trades"],
                "oos_wr": st_test["win_rate"],
                "oos_pf": st_test.get("profit_factor", np.nan),
                "oos_exp": st_test.get("expectancy", np.nan),
                # Funded
                "f_ret": funded["ret"], "f_dd": funded["dd"],
                "f_outcome": funded["outcome"],
            }
            results.append(r)

            wr = f"{st_test['win_rate']:.0%}" if not np.isnan(st_test.get('win_rate', np.nan)) else "-"
            print(f"OOS Sharpe {test_sharpe:+.2f}, {st_test['n_trades']:3d} trades, "
                  f"WR {wr}, Ret {test_total:+.1%}, DD {test_dd:.1%}, "
                  f"Funded {funded['outcome']}")

        except Exception as e:
            print(f"FEHLER: {e}")
            results.append({"typ": typ, "name": strat_name,
                            "t_sharpe": 0, "t_ret": 0, "t_trades": 0,
                            "t_wr": 0, "t_pf": 0,
                            "oos_sharpe": 0, "oos_ret": 0, "oos_dd": 0,
                            "oos_trades": 0, "oos_wr": 0, "oos_pf": 0,
                            "oos_exp": 0,
                            "f_ret": 0, "f_dd": 0, "f_outcome": f"ERR: {e}"})

    # --- Report ---
    L = ["# 90-Tage-Vergleichstest: SMC vs. Baseline", ""]
    L.append(f"_BTC 8h, letzte {days} Tage ({test_start} - {test_end}), "
             f"0.5% Risk/Trade, Funded-Regeln._")
    L.append("")

    # Haupt-Tabelle
    L.append("## Ergebnisse (nach 90d-OOS-Sharpe sortiert)")
    L.append("")
    L.append("| # | Typ | Strategie | Train Sharpe | "
             "**OOS Sharpe** | OOS Ret | OOS DD | Trades | WR | PF | "
             "Funded Ret | Funded DD | Funded |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|")

    ranked = sorted(results, key=lambda x: x.get("oos_sharpe", -99), reverse=True)
    for i, r in enumerate(ranked, 1):
        wr = f"{r['oos_wr']:.0%}" if not np.isnan(r.get('oos_wr', np.nan)) else "-"
        pf = f"{r['oos_pf']:.2f}" if not np.isnan(r.get('oos_pf', np.nan)) else "-"
        L.append(
            f"| {i} | {r['typ']} | `{r['name']}` | "
            f"{r['t_sharpe']:.2f} | "
            f"**{r['oos_sharpe']:+.2f}** | "
            f"{r['oos_ret']:+.1%} | {r['oos_dd']:.1%} | "
            f"{r['oos_trades']} | {wr} | {pf} | "
            f"{r['f_ret']:+.1%} | {r['f_dd']:.1%} | "
            f"**{r['f_outcome']}** |")

    L.append("")

    # Analyse
    baselines = [r for r in results if r["typ"] == "BASELINE"]
    smcs = [r for r in results if r["typ"] in ("SMC", "HYBRID")]
    best_bl = max(baselines, key=lambda x: x.get("oos_sharpe", -99), default=None)
    best_smc = max(smcs, key=lambda x: x.get("oos_sharpe", -99), default=None)

    L.append("## Analyse")
    L.append("")
    if best_bl and best_smc:
        if best_smc["oos_sharpe"] > best_bl["oos_sharpe"]:
            delta = best_smc["oos_sharpe"] - best_bl["oos_sharpe"]
            L.append(f"**SMC/Hybrid schlaegt Baseline um +{delta:.2f} Sharpe.**")
            L.append(f"- Bester SMC: `{best_smc['name']}` "
                     f"(OOS Sharpe {best_smc['oos_sharpe']:+.2f}, "
                     f"Ret {best_smc['oos_ret']:+.1%})")
            L.append(f"- Beste Baseline: `{best_bl['name']}` "
                     f"(OOS Sharpe {best_bl['oos_sharpe']:+.2f}, "
                     f"Ret {best_bl['oos_ret']:+.1%})")
        else:
            L.append(f"**Baseline bleibt vorne.**")
            L.append(f"- Beste Baseline: `{best_bl['name']}` "
                     f"(OOS Sharpe {best_bl['oos_sharpe']:+.2f})")
            L.append(f"- Bester SMC: `{best_smc['name']}` "
                     f"(OOS Sharpe {best_smc['oos_sharpe']:+.2f})")

    # Wer hat positive OOS-Rendite?
    positive = [r for r in results if r.get("oos_ret", 0) > 0]
    L.append("")
    L.append(f"**Positiv (90d OOS):** {len(positive)}/{len(results)} Strategien")
    for r in sorted(positive, key=lambda x: x["oos_ret"], reverse=True):
        L.append(f"- `{r['name']}`: {r['oos_ret']:+.1%}")

    L.append("")
    L.append("_Keine nachtraegliche Anpassung. Fixierte Params aus Train-WFO._")

    DOC.write_text("\n".join(L), encoding="utf-8")
    print(f"\nReport: {DOC}")


if __name__ == "__main__":
    main()
