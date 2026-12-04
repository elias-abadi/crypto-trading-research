"""SMC-Strategie-Testbatterie — mit Vergleich zur bestehenden TrendPocket.

Phase 1 (Discovery): Alle SMC + Hybrid-Strategien auf BTC 4h + 8h,
         + bestehende TrendPocket/BearSlope als Baseline
Phase 2 (Cross-Asset): Überlebende auf frische Coins (0.5% Risk, Funded)
Phase 3 (Watchlist-Stresstest): Letzte 90 Tage, 12 Coins

    python -m src.agent.smc_test [--phase discovery|cross_asset|watchlist|all]
"""
import argparse
import sys
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from src.backtest.engine import PERIODS_PER_YEAR, run_backtest
from src.backtest.walkforward import walk_forward
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.data.splits import get_segment, split_bounds
from src.metrics.core import max_drawdown, sharpe
from src.metrics.trades import compute_trade_stats
from src.strategies.indicators import atr as atr_ind
from src.strategies.registry import get_family, get_strategy

DOC = ROOT / "docs" / "SMC_TEST.md"


# --- Funded-Simulation (standalone) ---

def _funded_equity(trades, risk_per_trade=0.005, account=5000.0,
                   max_dd_limit=0.06):
    """Minimale Funded-Simulation: Fixed-Risk-Sizing, DD-Check."""
    if len(trades) == 0:
        return {"n_trades": 0, "total_return": 0, "max_dd": 0,
                "outcome": "SKIP", "trades": [], "equity": account}

    equity = account
    peak = account
    results = []

    for _, t in trades.iterrows():
        trade_ret = float(t["return"])
        stop_dist = max(abs(trade_ret) if trade_ret < 0 else 0.03, 0.005)
        if "_stop_dist" in t and pd.notna(t["_stop_dist"]):
            stop_dist = max(float(t["_stop_dist"]), 0.005)
        pos_frac = min(risk_per_trade / stop_dist, 1.0)
        pnl = pos_frac * trade_ret * equity
        equity += pnl
        peak = max(peak, equity)
        dd = (equity - peak) / peak
        results.append({"pnl": pnl, "equity": equity, "dd": dd,
                        "trade_ret": trade_ret, "pos_frac": pos_frac})
        if dd <= -max_dd_limit:
            return {"n_trades": len(results), "total_return": (equity - account) / account,
                    "max_dd": dd, "outcome": "FAIL_DD",
                    "trades": results, "equity": equity}

    total_ret = (equity - account) / account
    if total_ret >= 0.05:
        outcome = "PASS"
    elif total_ret > 0:
        outcome = "OFFEN"
    else:
        outcome = "FAIL"
    return {"n_trades": len(results), "total_return": total_ret,
            "max_dd": min(r["dd"] for r in results),
            "outcome": outcome, "trades": results, "equity": equity}


# --- Einzelne Strategie testen (wiederverwendbar) ---

def _test_strategy(strat_cls, tf, symbol, cfg, fees, slip, label_prefix=""):
    """Testet eine einzelne Strategie, gibt dict mit allen Metriken zurück."""
    strat = strat_cls()
    grid_size = len(strat.grid())
    label = f"{label_prefix}{strat.name} {tf}"

    df = fetch_ohlcv(symbol, tf, start=cfg["data_start"])
    train = get_segment(df, "train", cfg["splits"]["train"],
                        cfg["splits"]["validation"])
    bounds = split_bounds(df, cfg["splits"]["train"], cfg["splits"]["validation"])

    # WFO auf Train
    wfo = walk_forward(train, strat, tf,
                       cfg["walk_forward"]["train_days"],
                       cfg["walk_forward"]["test_days"],
                       fees, slip)
    params = wfo.selected_params

    # Backtest mit besten Params auf Train
    bt_train = run_backtest(train, strat, params, tf, fees, slip)
    st_train = bt_train["stats"]

    # Validation
    val = get_segment(df, "validation", cfg["splits"]["train"],
                      cfg["splits"]["validation"], warmup_days=220)
    val_start = bounds["validation"][0]
    bt_val = run_backtest(val, strat, params, tf, fees, slip)
    val_trades = bt_val["trades"].copy()
    val_trades["entry_time"] = pd.to_datetime(val_trades["entry_time"])
    val_trades = val_trades[val_trades["entry_time"] >= val_start]
    val_returns = bt_val["returns"].loc[val_start:]
    ppy = PERIODS_PER_YEAR[tf]
    val_sharpe = sharpe(val_returns, ppy)
    val_total = float((1 + val_returns.fillna(0)).prod() - 1)
    val_dd = max_drawdown(val_returns)
    st_val = compute_trade_stats(val_trades)

    # Funded-Sim auf Validation
    funded_val = _funded_equity(val_trades, risk_per_trade=0.005)

    # Sensitivität
    sens_sharpes = []
    for pert in strat.perturb(params):
        try:
            pb = run_backtest(train, strat, pert, tf, fees, slip)
            sens_sharpes.append(pb["sharpe"])
        except Exception:
            pass
    if sens_sharpes and wfo.oos_sharpe > 0:
        sens_ratio = float(np.median(sens_sharpes)) / wfo.oos_sharpe
    else:
        sens_ratio = 0

    return {
        "name": strat.name, "tf": tf, "grid_size": grid_size,
        "params": params,
        # Train (WFO OOS)
        "train_sharpe": wfo.oos_sharpe,
        "train_return": wfo.oos_total_return,
        "train_dd": wfo.oos_max_drawdown,
        "train_trades": st_train["n_trades"],
        "train_wr": st_train["win_rate"],
        "train_pf": st_train.get("profit_factor", np.nan),
        "train_rr": st_train.get("rr", np.nan),
        # Validation
        "val_sharpe": val_sharpe,
        "val_return": val_total,
        "val_dd": val_dd,
        "val_trades": st_val["n_trades"],
        "val_wr": st_val["win_rate"],
        # Funded (Validation)
        "funded_return": funded_val["total_return"],
        "funded_dd": funded_val["max_dd"],
        "funded_outcome": funded_val["outcome"],
        # Gates
        "sens_ratio": sens_ratio,
    }


# --- Phase 1: Discovery + Baseline-Vergleich ---

def run_discovery(L: list):
    """Alle SMC + Hybrid-Strategien + Baseline (TrendPocket) auf BTC 4h + 8h."""
    cfg = load_config()
    fees, slip = cfg["costs"]["fees"], cfg["costs"]["slippage"]
    symbol = "BTCUSDT"
    timeframes = ["4h", "8h"]

    # SMC-Strategien
    smc_strats = get_family("smc")

    # Baseline: die bestehenden besten Strategien
    baseline_names = ["pa_trend_pocket", "pa_tp_bear_slope"]
    baseline_strats = [get_strategy(n) for n in baseline_names]

    L.append("## Phase 1 — Discovery + Baseline-Vergleich (BTC)")
    L.append("")
    L.append("### Übersicht")
    L.append("")
    L.append("| Typ | Strategie | TF | Train Sharpe | Train Ret | Train DD | "
             "Trades | WR | Sens | Val Sharpe | Val Ret | Val DD | "
             "Funded Ret | Funded DD | Funded |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")

    all_results = []

    # --- Baselines ---
    for strat_cls in baseline_strats:
        for tf in timeframes:
            print(f"  BASELINE {strat_cls.name} {tf}...", end=" ", flush=True)
            try:
                r = _test_strategy(strat_cls, tf, symbol, cfg, fees, slip,
                                   label_prefix="⬜ ")
                r["typ"] = "BASELINE"
                all_results.append(r)

                wr = f"{r['train_wr']:.0%}" if not np.isnan(r['train_wr']) else "—"
                pf = f"{r['train_pf']:.2f}" if not np.isnan(r.get('train_pf', np.nan)) else "—"
                L.append(
                    f"| ⬜ BASELINE | {r['name']} | {tf} | "
                    f"{r['train_sharpe']:.2f} | {r['train_return']:+.0%} | "
                    f"{r['train_dd']:.0%} | {r['train_trades']} | {wr} | "
                    f"{r['sens_ratio']:.2f} | "
                    f"{r['val_sharpe']:.2f} | {r['val_return']:+.0%} | "
                    f"{r['val_dd']:.0%} | "
                    f"{r['funded_return']:+.1%} | {r['funded_dd']:.1%} | "
                    f"**{r['funded_outcome']}** |")
                print(f"Train {r['train_sharpe']:.2f}, Val {r['val_sharpe']:.2f}, "
                      f"Funded {r['funded_outcome']}")

            except Exception as e:
                print(f"FEHLER: {e}")
                L.append(f"| ⬜ BASELINE | {strat_cls.name} | {tf} | "
                         f"FEHLER | — | — | — | — | — | — | — | — | — | — | {e} |")

    # --- SMC + Hybride ---
    for strat_cls in smc_strats:
        for tf in timeframes:
            print(f"  SMC {strat_cls.name} {tf} "
                  f"({len(strat_cls().grid())} combos)...", end=" ", flush=True)
            try:
                r = _test_strategy(strat_cls, tf, symbol, cfg, fees, slip,
                                   label_prefix="🟢 ")
                is_hybrid = r["name"].startswith("hybrid_")
                r["typ"] = "HYBRID" if is_hybrid else "SMC"
                all_results.append(r)

                wr = f"{r['train_wr']:.0%}" if not np.isnan(r['train_wr']) else "—"
                tag = "🔵 HYBRID" if is_hybrid else "🟢 SMC"
                L.append(
                    f"| {tag} | {r['name']} | {tf} | "
                    f"{r['train_sharpe']:.2f} | {r['train_return']:+.0%} | "
                    f"{r['train_dd']:.0%} | {r['train_trades']} | {wr} | "
                    f"{r['sens_ratio']:.2f} | "
                    f"{r['val_sharpe']:.2f} | {r['val_return']:+.0%} | "
                    f"{r['val_dd']:.0%} | "
                    f"{r['funded_return']:+.1%} | {r['funded_dd']:.1%} | "
                    f"**{r['funded_outcome']}** |")
                print(f"Train {r['train_sharpe']:.2f}, Val {r['val_sharpe']:.2f}, "
                      f"Funded {r['funded_outcome']}")

            except Exception as e:
                print(f"FEHLER: {e}")
                L.append(f"| 🟢 SMC | {strat_cls.name} | {tf} | "
                         f"FEHLER | — | — | — | — | — | — | — | — | — | — | {e} |")

    L.append("")

    # --- Ranking ---
    L.append("### Ranking (nach Validation-Sharpe)")
    L.append("")
    ranked = sorted(all_results, key=lambda x: x.get("val_sharpe", -99), reverse=True)
    L.append("| # | Typ | Strategie | TF | Val Sharpe | Val Ret | Funded | Train Sharpe |")
    L.append("|---|---|---|---|---|---|---|---|")
    for i, r in enumerate(ranked[:15], 1):
        L.append(f"| {i} | {r['typ']} | {r['name']} | {r['tf']} | "
                 f"{r.get('val_sharpe', 0):.2f} | "
                 f"{r.get('val_return', 0):+.0%} | "
                 f"**{r.get('funded_outcome', '—')}** | "
                 f"{r.get('train_sharpe', 0):.2f} |")
    L.append("")

    # --- Welche sind besser als die Baseline? ---
    baselines = [r for r in all_results if r["typ"] == "BASELINE"]
    best_baseline_val = max((r["val_sharpe"] for r in baselines), default=-99)
    better = [r for r in all_results
              if r["typ"] in ("SMC", "HYBRID")
              and r.get("val_sharpe", -99) > best_baseline_val]

    L.append("### Vergleich zur Baseline")
    L.append("")
    if better:
        L.append(f"**{len(better)} Strategien** schlagen die beste Baseline "
                 f"(Val-Sharpe > {best_baseline_val:.2f}):")
        for r in sorted(better, key=lambda x: x["val_sharpe"], reverse=True):
            L.append(f"- `{r['name']}` {r['tf']}: Val-Sharpe {r['val_sharpe']:.2f} "
                     f"(+{r['val_sharpe'] - best_baseline_val:.2f})")
    else:
        L.append(f"**Keine SMC/Hybrid-Strategie** schlägt die Baseline "
                 f"(beste Baseline Val-Sharpe: {best_baseline_val:.2f}).")
    L.append("")

    # Survivors: positive Validation + positiver Funded-Return
    survivors = [r for r in all_results
                 if r.get("val_sharpe", -99) > 0
                 and r.get("funded_return", -99) > 0
                 and r.get("train_trades", 0) >= 15]
    return survivors, all_results


# --- Phase 2: Cross-Asset ---

def run_cross_asset(survivors: list, L: list):
    """Überlebende auf DOT/ATOM/NEAR (frisch), 0.5% Risk, 180 Tage."""
    if not survivors:
        L.append("## Phase 2 — Cross-Asset")
        L.append("")
        L.append("_Keine Überlebenden mit positiver Validation → übersprungen._")
        L.append("")
        return []

    cfg = load_config()
    fees, slip = cfg["costs"]["fees"], cfg["costs"]["slippage"]
    fresh_coins = ["DOTUSDT", "ATOMUSDT", "NEARUSDT"]
    days = 180
    end_date = datetime.utcnow()
    start_date = end_date - timedelta(days=days + 60)  # +60 für Warmup

    L.append("## Phase 2 — Cross-Asset (DOT/ATOM/NEAR, 180 Tage, 0.5% Risk)")
    L.append("")
    L.append("| Typ | Strategie | TF | Coin | Trades | WR | Rendite | Max-DD | Funded |")
    L.append("|---|---|---|---|---|---|---|---|---|")

    phase2_pass = []

    for surv in survivors[:6]:  # Top 6
        strat_cls = get_strategy(surv["name"])
        strat = strat_cls()
        params = surv["params"]
        tf = surv["tf"]
        all_pass = True

        for coin in fresh_coins:
            print(f"  {surv['name']} {tf} {coin}...", end=" ", flush=True)
            try:
                df = fetch_ohlcv(coin, tf, start=start_date.strftime("%Y-%m-%d"))
                cutoff = df.index[-1] - pd.Timedelta(days=days)
                seg = df.loc[cutoff:]

                bt = run_backtest(seg, strat, params, tf, fees, slip)
                st = bt["stats"]
                funded = _funded_equity(bt["trades"], risk_per_trade=0.005)

                wr = f"{st['win_rate']:.0%}" if not np.isnan(st.get('win_rate', np.nan)) else "—"
                L.append(f"| {surv['typ']} | {surv['name']} | {tf} | {coin} | "
                         f"{funded['n_trades']} | {wr} | "
                         f"{funded['total_return']:+.1%} | "
                         f"{funded['max_dd']:.1%} | **{funded['outcome']}** |")
                print(f"{funded['outcome']}: {funded['total_return']:+.1%}")

                if funded["max_dd"] < -0.06:
                    all_pass = False

            except Exception as e:
                L.append(f"| {surv['typ']} | {surv['name']} | {tf} | {coin} | "
                         f"— | — | — | — | FEHLER: {e} |")
                print(f"FEHLER: {e}")
                all_pass = False

        if all_pass:
            phase2_pass.append(surv)

    L.append("")
    return phase2_pass


# --- Phase 3: Watchlist-Stresstest ---

def run_watchlist(survivors: list, L: list):
    """Letzte 90 Tage, 12 Coins — das choppy Regime das alles getötet hat."""
    # Auch Baselines testen, als ehrlichen Vergleich
    candidates = survivors if survivors else []

    cfg = load_config()
    fees, slip = cfg["costs"]["fees"], cfg["costs"]["slippage"]
    coins = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT",
             "ADAUSDT", "LINKUSDT", "AVAXUSDT", "DOGEUSDT", "LTCUSDT",
             "DOTUSDT", "ATOMUSDT"]
    days = 90
    end_date = datetime.utcnow()
    start_date = end_date - timedelta(days=days + 60)

    L.append("## Phase 3 — Watchlist-Stresstest (90 Tage, 12 Coins)")
    L.append("")

    if not candidates:
        L.append("_Keine Kandidaten für Phase 3._")
        L.append("")
        return

    for surv in candidates[:4]:
        strat_cls = get_strategy(surv["name"])
        strat = strat_cls()
        params = surv["params"]
        tf = surv["tf"]

        L.append(f"### {surv['typ']}: `{surv['name']}` ({tf})")
        L.append("")
        L.append("| Coin | Trades | WR | Rendite | Max-DD |")
        L.append("|---|---|---|---|---|")

        total_trades = 0
        total_return_sum = 0
        worst_dd = 0
        n_positive = 0

        for coin in coins:
            try:
                df = fetch_ohlcv(coin, tf, start=start_date.strftime("%Y-%m-%d"))
                cutoff = df.index[-1] - pd.Timedelta(days=days)
                seg = df.loc[cutoff:]

                bt = run_backtest(seg, strat, params, tf, fees, slip)
                st = bt["stats"]
                funded = _funded_equity(bt["trades"], risk_per_trade=0.005)
                wr = f"{st['win_rate']:.0%}" if not np.isnan(st.get('win_rate', np.nan)) else "—"

                L.append(f"| {coin} | {funded['n_trades']} | {wr} | "
                         f"{funded['total_return']:+.1%} | {funded['max_dd']:.1%} |")

                total_trades += funded["n_trades"]
                total_return_sum += funded["total_return"]
                if funded["max_dd"] < worst_dd:
                    worst_dd = funded["max_dd"]
                if funded["total_return"] > 0:
                    n_positive += 1

            except Exception as e:
                L.append(f"| {coin} | — | — | — | FEHLER |")

        L.append("")
        L.append(f"**Aggregiert:** {total_trades} Trades, "
                 f"{n_positive}/{len(coins)} positiv, "
                 f"Gesamt {total_return_sum:+.1%}, "
                 f"Worst-DD {worst_dd:.1%}")
        L.append("")


# --- Main ---

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", default="all",
                        choices=["discovery", "cross_asset", "watchlist", "all"])
    args = parser.parse_args()

    L = ["# SMC vs. Baseline — Vergleichstest", ""]
    L.append(f"_Lauf: {datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC. "
             "7 neue Strategien (4 SMC + 3 Hybrid) gegen 2 Baselines "
             "(TrendPocket, BearSlope)._")
    L.append("")
    L.append("**Legende:** ⬜ BASELINE = bestehende Strategie, "
             "🟢 SMC = reine SMC-Entries, 🔵 HYBRID = SMC-Entry + TrendPocket-Bias")
    L.append("")

    survivors = []
    all_results = []

    if args.phase in ("discovery", "all"):
        print("=" * 60)
        print("Phase 1: Discovery + Baseline-Vergleich (BTC 4h + 8h)")
        print("=" * 60)
        survivors, all_results = run_discovery(L)
        print(f"\n→ {len(survivors)} Kandidaten mit positiver Validation")

    if args.phase in ("cross_asset", "all") and survivors:
        print("\n" + "=" * 60)
        print("Phase 2: Cross-Asset (DOT/ATOM/NEAR)")
        print("=" * 60)
        phase2 = run_cross_asset(survivors, L)
        print(f"\n→ {len(phase2)} bestehen Phase 2")
        survivors = phase2 if phase2 else survivors[:3]

    if args.phase in ("watchlist", "all"):
        print("\n" + "=" * 60)
        print("Phase 3: Watchlist-Stresstest (90 Tage, 12 Coins)")
        print("=" * 60)
        run_watchlist(survivors[:4], L)

    # --- Fazit ---
    L.append("## Fazit")
    L.append("")

    baselines = [r for r in all_results if r.get("typ") == "BASELINE"]
    smcs = [r for r in all_results if r.get("typ") in ("SMC", "HYBRID")]
    best_baseline = max(baselines, key=lambda x: x.get("val_sharpe", -99), default=None)
    best_smc = max(smcs, key=lambda x: x.get("val_sharpe", -99), default=None)

    if best_baseline and best_smc:
        if best_smc.get("val_sharpe", -99) > best_baseline.get("val_sharpe", -99):
            L.append(f"**SMC/Hybrid schlägt Baseline.** Bester SMC: "
                     f"`{best_smc['name']}` {best_smc['tf']} "
                     f"(Val {best_smc['val_sharpe']:.2f}) vs. Baseline: "
                     f"`{best_baseline['name']}` {best_baseline['tf']} "
                     f"(Val {best_baseline['val_sharpe']:.2f})")
        else:
            L.append(f"**Baseline bleibt vorne.** Beste Baseline: "
                     f"`{best_baseline['name']}` {best_baseline['tf']} "
                     f"(Val {best_baseline['val_sharpe']:.2f}), bester SMC: "
                     f"`{best_smc['name']}` {best_smc['tf']} "
                     f"(Val {best_smc['val_sharpe']:.2f})")

    L.append("")
    L.append("_Vollständiger Report. Keine nachträgliche Anpassung._")

    DOC.write_text("\n".join(L), encoding="utf-8")
    print(f"\n{'=' * 60}")
    print(f"Report geschrieben: {DOC}")


if __name__ == "__main__":
    main()
