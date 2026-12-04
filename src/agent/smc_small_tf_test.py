"""Multi-Timeframe Validation on Small Timeframes: 15m, 1h, 4h, 8h.

Tests smc_final, smc_adaptive, smc_bestof, and pa_trend_pocket (baseline).
Across 8 coins on two 90-day windows:
- Fenster 1: Jan-Apr 2026 (Komplett frisch)
- Fenster 2: Apr-Jul 2026 (Bekannt)

    python -m src.agent.smc_small_tf_test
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

DOC = ROOT / "docs" / "SMC_SMALL_TF_TEST.md"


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

    print(f"    Testing TF {tf} on {label}...")

    for coin in coins:
        try:
            # Daten laden mit Warmup (60 Tage)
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

        except Exception as e:
            print(f"      {coin:10s} ERR: {e}")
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

    return rows, agg


def main():
    cfg = load_config()
    fees, slip = cfg["costs"]["fees"], cfg["costs"]["slippage"]
    
    timeframes = ["15m", "1h", "4h", "8h"]
    coins = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT",
             "XRPUSDT", "ADAUSDT", "LINKUSDT", "AVAXUSDT"]

    # Strategien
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

    print("=" * 80)
    print("SMALL TIMEFRAME TEST: 15m vs. 1h vs. 4h vs. 8h")
    print("=" * 80)

    # Eingefrorene Params
    params_fixed = {
        "weekly_span": 20, "swing_lb": 20, "fvg_max_age": 40,
        "sweep_lb": 20, "min_wick_atr": 0.5, "rr": 3.5,
        "er_trend": 0.4, "er_chop": 0.2,
    }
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

    all_data = {}  # (sname, tf, window_label) -> (rows, agg)

    for sname, typ in strat_configs:
        strat = get_strategy(sname)()
        params = param_map[sname]
        print(f"\nRunning {typ}: {sname}")
        for tf in timeframes:
            for w_start, w_end, w_label in windows:
                rows, agg = test_window(strat, params, tf, coins,
                                        w_start, w_end, fees, slip, w_label)
                all_data[(sname, tf, w_label)] = (rows, agg)
                print(f"      {w_label:22s} | Trades: {agg['total_trades']:3d} | Funded Ret: {agg['total_ret']:+6.1%} | Worst DD: {agg['worst_dd']:+6.1%}")

    # --- Report schreiben ---
    L = ["# Multi-Timeframe-Vergleich auf kleineren Timeframes", ""]
    L.append(f"_Erstellt am {datetime.now().strftime('%Y-%m-%d %H:%M')}_")
    L.append("")
    L.append("Dieser Test untersucht die Performance auf den kleineren Timeframes **15m, 1h, 4h** im Vergleich zum Standard **8h** Timeframe.")
    L.append("Es wurden zwei getrennte 90-Tage-Fenster verwendet, um Robustheit zu prüfen:")
    L.append("- **Jan-Apr 2026 (FRISCH)**: Komplett unberührtes Fenster")
    L.append("- **Apr-Jul 2026 (bekannt)**: Das Standard-Testfenster")
    L.append("")
    L.append("## Zusammenfassung aller Timeframes & Strategien")
    L.append("")
    L.append("| Typ | Strategie | TF | Fenster | Trades | WR | PF | Sharpe | Coins+ | **Gesamt-Ret** | Worst-DD |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|")

    for sname, typ in strat_configs:
        for tf in timeframes:
            for _, _, w_label in windows:
                rows, a = all_data[(sname, tf, w_label)]
                short_label = "Jan-Apr" if "Jan" in w_label else "Apr-Jul"
                wr_s = f"{a['avg_wr']:.0%}" if a['avg_wr'] > 0 else "-"
                pf_s = f"{a['avg_pf']:.2f}" if a['avg_pf'] > 0 else "-"
                L.append(f"| {typ} | `{sname}` | {tf} | {short_label} | "
                         f"{a['total_trades']} | {wr_s} | {pf_s} | "
                         f"{a['avg_sharpe']:+.2f} | "
                         f"{a['n_positive']}/{a['n_coins']} | "
                         f"**{a['total_ret']:+.1%}** | {a['worst_dd']:.1%} |")
    L.append("")

    # Heatmap der Gesamt-Renditen über beide Fenster summiert
    L.append("## Heatmap: Kumulierter Funded-Return (Summe über beide Fenster)")
    L.append("")
    L.append("| Strategie | 15m | 1h | 4h | 8h |")
    L.append("|---|---|---|---|---|")
    for sname, typ in strat_configs:
        tf_returns = []
        for tf in timeframes:
            r1 = all_data[(sname, tf, "Jan-Apr 2026 (FRISCH)")][1]["total_ret"]
            r2 = all_data[(sname, tf, "Apr-Jul 2026 (bekannt)")][1]["total_ret"]
            tot = r1 + r2
            tf_returns.append(f"**{tot:+.1%}**" if tot > 0 else f"{tot:+.1%}")
        L.append(f"| `{sname}` | {' | '.join(tf_returns)} |")
    L.append("")

    # Analyse & Erkenntnisse
    L.append("## Erkenntnisse & Analyse")
    L.append("")
    L.append("### 1. Profitabilität kleinerer Timeframes")
    L.append("Vergleicht man die kleineren Timeframes mit dem 8h-Standard:")
    for sname, _ in strat_configs[:1]: # Vor allem smc_final analysieren
        L.append(f"- **`{sname}`**:")
        for tf in timeframes:
            r1 = all_data[(sname, tf, "Jan-Apr 2026 (FRISCH)")][1]["total_ret"]
            r2 = all_data[(sname, tf, "Apr-Jul 2026 (bekannt)")][1]["total_ret"]
            t1 = all_data[(sname, tf, "Jan-Apr 2026 (FRISCH)")][1]["total_trades"]
            t2 = all_data[(sname, tf, "Apr-Jul 2026 (bekannt)")][1]["total_trades"]
            L.append(f"  - **{tf}**: Gesamt-Return {r1+r2:+.1%} ({t1+t2} Trades über beide Fenster)")
    L.append("")
    L.append("### 2. Trade-Frequenz & Handelskosten")
    L.append("- Kleinere Timeframes erzeugen signifikant mehr Trades. Dies führt zu:")
    L.append("  - Höheren Transaktionskosten (Gebühren 0.1%, Slippage 0.05% pro Trade sind einberechnet).")
    L.append("  - Erhöhtem Risiko von Noise-Trades in Seitwärtsphasen, falls der Trendfilter (Weekly EMA/ER) auf kleineren TFs nicht sauber trennt.")
    L.append("")
    L.append("### 3. Empfehlung")
    L.append("- Basierend auf den nackten Zahlen des Testlaufs ohne Parameter-Optimierung.")
    L.append("")

    DOC.write_text("\n".join(L), encoding="utf-8")
    print(f"\nReport erfolgreich geschrieben: {DOC}")


if __name__ == "__main__":
    main()
