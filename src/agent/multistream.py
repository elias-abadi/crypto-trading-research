"""Multi-Asset / Multi-Timeframe Signal-Stream-Analyse.

Testet die gehärtete TrendPocket über mehrere Coins × Timeframes, aggregiert
die Trade-Frequenz und bewertet, ob der kombinierte Signal-Stream genug
Frequenz für einen Funded Account liefert.

    python -m src.agent.multistream
"""
import numpy as np
import pandas as pd

from src.backtest.engine import PERIODS_PER_YEAR, run_backtest
from src.backtest.walkforward import walk_forward
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.data.splits import get_segment, split_bounds
from src.metrics.core import max_drawdown, sharpe
from src.metrics.trades import compute_trade_stats
from src.prop.rules import BREAKOUT_5K_STEP1, evaluate, to_daily
from src.strategies.registry import get_strategy

DOC = ROOT / "docs" / "SIGNAL_STREAM.md"


def _run_leg(strat_name: str, symbol: str, tf: str, cfg: dict,
             segment: str = "train"):
    """Ein Strategie-Leg: WFO auf Train, dann Backtest auf gewünschtem Segment."""
    df = fetch_ohlcv(symbol, tf, start=cfg["data_start"])
    bounds = split_bounds(df, cfg["splits"]["train"], cfg["splits"]["validation"])
    train = get_segment(df, "train", cfg["splits"]["train"], cfg["splits"]["validation"])
    strat = get_strategy(strat_name)()
    wfo = walk_forward(train, strat, tf, cfg["walk_forward"]["train_days"],
                       cfg["walk_forward"]["test_days"],
                       cfg["costs"]["fees"], cfg["costs"]["slippage"])
    params = wfo.selected_params

    if segment == "train":
        bt = run_backtest(train, strat, params, tf,
                          cfg["costs"]["fees"], cfg["costs"]["slippage"])
        seg_start = train.index[0]
        seg_end = train.index[-1]
    elif segment == "validation":
        val = get_segment(df, "validation", cfg["splits"]["train"],
                          cfg["splits"]["validation"], warmup_days=220)
        val_start = bounds["validation"][0]
        bt = run_backtest(val, strat, params, tf,
                          cfg["costs"]["fees"], cfg["costs"]["slippage"])
        # Metriken auf echtes Validation-Segment beschneiden
        r = bt["returns"].loc[val_start:]
        t = bt["trades"].copy()
        t["entry_time"] = pd.to_datetime(t["entry_time"])
        t = t[t["entry_time"] >= val_start]
        st = compute_trade_stats(t)
        seg_start = val_start
        seg_end = bounds["validation"][1]
        return {
            "strategy": strat_name, "symbol": symbol, "timeframe": tf,
            "params": params, "segment": segment,
            "returns": r, "trades": t,
            "total_return": float((1 + r.fillna(0)).prod() - 1),
            "sharpe": sharpe(r, PERIODS_PER_YEAR[tf]),
            "max_drawdown": max_drawdown(r),
            "n_trades": st["n_trades"], "win_rate": st["win_rate"],
            "stats": st,
            "seg_start": seg_start, "seg_end": seg_end,
            "days": (seg_end - seg_start).days,
        }

    trades = bt["trades"].copy()
    trades["entry_time"] = pd.to_datetime(trades["entry_time"])
    trades["exit_time"] = pd.to_datetime(trades["exit_time"])
    st = bt["stats"]
    return {
        "strategy": strat_name, "symbol": symbol, "timeframe": tf,
        "params": params, "segment": segment,
        "returns": bt["returns"], "trades": trades,
        "total_return": bt["total_return"],
        "sharpe": bt["sharpe"],
        "max_drawdown": bt["max_drawdown"],
        "n_trades": st["n_trades"], "win_rate": st["win_rate"],
        "stats": st,
        "seg_start": seg_start, "seg_end": seg_end,
        "days": (seg_end - seg_start).days,
    }


def _long_short_split(trades: pd.DataFrame):
    """Teile Trades in Long/Short und liefere Stats für beide."""
    if "side" not in trades.columns or len(trades) == 0:
        return {"Long": compute_trade_stats(trades),
                "Short": compute_trade_stats(pd.DataFrame())}
    longs = trades[trades["side"] == "Long"]
    shorts = trades[trades["side"] == "Short"]
    return {
        "Long": compute_trade_stats(longs),
        "Short": compute_trade_stats(shorts),
    }


def evaluate_stream(configs: list[tuple[str, str, str]],
                    segment: str = "train") -> dict:
    """Teste mehrere (Strategie, Symbol, TF)-Kombinationen.

    Aggregiert: Trades/Woche, Portfolio-Returns (gleichgewichtet), Portfolio-DD.
    """
    cfg = load_config()
    legs = []
    for strat_name, symbol, tf in configs:
        print(f"  {strat_name} {symbol} {tf} ({segment})...", end=" ", flush=True)
        try:
            leg = _run_leg(strat_name, symbol, tf, cfg, segment)
            legs.append(leg)
            print(f"OK — {leg['n_trades']} trades, "
                  f"Sharpe {leg['sharpe']:.2f}, {leg['total_return']:+.0%}")
        except Exception as e:
            print(f"FEHLER: {e}")

    if not legs:
        return {"legs": [], "portfolio": None}

    # Portfolio: gleichgewichtet, alle Legs zusammen
    all_trades = []
    for leg in legs:
        t = leg["trades"].copy()
        t["_source"] = f"{leg['symbol']}_{leg['timeframe']}"
        all_trades.append(t)
    combined_trades = pd.concat(all_trades, ignore_index=True) if all_trades else pd.DataFrame()

    # Trades/Woche
    total_days = max(leg["days"] for leg in legs) if legs else 1
    total_trades = sum(leg["n_trades"] for leg in legs)
    trades_per_week = total_trades / (total_days / 7)

    # Long/Short Split
    ls_split = _long_short_split(combined_trades)

    # Portfolio-Returns: gleichgewichtet
    all_returns = pd.DataFrame({
        f"{leg['symbol']}_{leg['timeframe']}": leg["returns"]
        for leg in legs
    })
    portfolio_returns = all_returns.mean(axis=1).dropna()
    ppy = max(PERIODS_PER_YEAR[leg["timeframe"]] for leg in legs)

    return {
        "legs": legs,
        "combined_trades": combined_trades,
        "total_trades": total_trades,
        "trades_per_week": trades_per_week,
        "ls_split": ls_split,
        "portfolio_returns": portfolio_returns,
        "portfolio_sharpe": sharpe(portfolio_returns, ppy),
        "portfolio_max_dd": max_drawdown(portfolio_returns),
        "portfolio_total_return": float((1 + portfolio_returns.fillna(0)).prod() - 1),
        "total_days": total_days,
    }


def write_report(results_train: dict, results_val: dict, strat_name: str):
    """Schreibt docs/SIGNAL_STREAM.md mit Train- und Validation-Ergebnissen."""
    L = []
    L.append("# Signal-Stream-Analyse: Multi-Asset / Multi-TF")
    L.append("")
    L.append(f"_Strategie: `{strat_name}`. Ziel: genug Trade-Frequenz für "
             "einen Funded Account (≥ 1 Signal/Woche im Schnitt). "
             "Reproduzierbar: `python -m src.agent.multistream`._")
    L.append("")

    for label, res in [("Train", results_train), ("Validation", results_val)]:
        L.append(f"## {label}-Segment")
        L.append("")
        if not res or not res["legs"]:
            L.append("_Keine Ergebnisse._")
            L.append("")
            continue

        L.append("### Einzel-Legs")
        L.append("")
        L.append("| Symbol | TF | Trades | Sharpe | Rendite | Max-DD | "
                 "Trefferquote | PF | Trades/Wo |")
        L.append("|---|---|---|---|---|---|---|---|---|")
        for leg in res["legs"]:
            days = leg["days"]
            tpw = leg["n_trades"] / (days / 7) if days > 0 else 0
            wr = f"{leg['win_rate']:.0%}" if not np.isnan(leg.get("win_rate", float("nan"))) else "—"
            pf_v = leg["stats"].get("profit_factor", float("nan"))
            pf = f"{pf_v:.2f}" if not (pf_v is None or (isinstance(pf_v, float) and np.isnan(pf_v))) else "—"
            L.append(f"| {leg['symbol']} | {leg['timeframe']} | "
                     f"{leg['n_trades']} | {leg['sharpe']:.2f} | "
                     f"{leg['total_return']:+.0%} | {leg['max_drawdown']:.0%} | "
                     f"{wr} | {pf} | {tpw:.1f} |")
        L.append("")

        L.append("### Portfolio (gleichgewichtet)")
        L.append("")
        L.append(f"- **Gesamt-Trades:** {res['total_trades']}")
        L.append(f"- **Trades/Woche:** {res['trades_per_week']:.1f}")
        L.append(f"- **Portfolio-Sharpe:** {res['portfolio_sharpe']:.2f}")
        L.append(f"- **Portfolio-Rendite:** {res['portfolio_total_return']:+.0%}")
        L.append(f"- **Portfolio-Max-DD:** {res['portfolio_max_dd']:.0%}")
        L.append("")

        # Long/Short-Split
        ls = res["ls_split"]
        L.append("### Long/Short-Split")
        L.append("")
        L.append("| Seite | Trades | Trefferquote | Ø Ergebnis | PF |")
        L.append("|---|---|---|---|---|")
        for side in ["Long", "Short"]:
            s = ls[side]
            wr = f"{s['win_rate']:.0%}" if not np.isnan(s.get("win_rate", float("nan"))) else "—"
            exp = f"{s['expectancy']:+.1%}" if not np.isnan(s.get("expectancy", float("nan"))) else "—"
            pf_v = s.get("profit_factor", float("nan"))
            pf = f"{pf_v:.2f}" if not (pf_v is None or (isinstance(pf_v, float) and np.isnan(pf_v))) else "—"
            L.append(f"| {side} | {s['n_trades']} | {wr} | {exp} | {pf} |")
        L.append("")

    # Prop-Firm-Check aufs Portfolio
    if results_train and results_train.get("portfolio_returns") is not None:
        L.append("## Prop-Firm-Check (Breakout 5k Step 1)")
        L.append("")
        e = evaluate(results_train["portfolio_returns"], BREAKOUT_5K_STEP1)
        L.append(f"- Voll-Rendite: {e['full_total_return']:+.0%}")
        L.append(f"- Voll-DD: {e['full_max_dd']:.0%}")
        L.append(f"- Skalierung f: {e['scale_factor']:.2f} (bindendes Limit: {e['binding_limit']})")
        L.append(f"- Skalierte Rendite: {e['scaled_total_return']:+.1%}")
        L.append(f"- Challenge: **{e['challenge']['outcome']}** ({e['challenge']['reason']})")
        L.append("")

    L.append("## Einordnung")
    L.append("")
    if results_train and results_train.get("trades_per_week", 0) >= 1:
        L.append("✅ **Frequenz-Ziel erreicht:** ≥ 1 Trade/Woche im Schnitt. "
                 "Ein Funded Account würde regelmäßig Signale bekommen.")
    else:
        L.append("⚠️ **Frequenz unter Ziel:** < 1 Trade/Woche. Weitere Assets/TFs "
                 "nötig oder realistischere Erwartung setzen.")
    L.append("")

    DOC.write_text("\n".join(L), encoding="utf-8")
    print(f"\ngeschrieben: {DOC}")


def main():
    # Bestimme den besten Bear-Gate-Kandidaten aus den DB-Runs
    # (oder nutze direkt den gewünschten)
    strat_name = "pa_tp_bear_slope"  # wird ggf. dynamisch nach Phase 1

    # Konfigurationen: Multi-Asset × Multi-TF
    configs = [
        (strat_name, "BTCUSDT", "8h"),
        (strat_name, "BTCUSDT", "4h"),
        (strat_name, "ETHUSDT", "8h"),
        (strat_name, "ETHUSDT", "4h"),
        (strat_name, "SOLUSDT", "8h"),
        (strat_name, "SOLUSDT", "4h"),
        (strat_name, "BNBUSDT", "8h"),
        (strat_name, "XRPUSDT", "8h"),
    ]

    print("=== Train-Segment ===")
    results_train = evaluate_stream(configs, "train")

    print("\n=== Validation-Segment ===")
    results_val = evaluate_stream(configs, "validation")

    write_report(results_train, results_val, strat_name)


if __name__ == "__main__":
    main()
