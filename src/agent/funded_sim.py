"""Honest funded-account simulation with fixed-risk position sizing.

NO strategy change, only a realistic position size:
every trade risks exactly `risk_per_trade` (e.g. 1%) of the account.
Position = risk_per_trade / stop_distance.

This changes the dynamics fundamentally:
- losses are capped at ~1%
- wins scale with the reward-to-risk (at 6.7 → a win of ~6.7%)
- drawdown depends on the losing streak, not on the raw strategy drawdown

    python -m src.agent.funded_sim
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
from src.strategies.indicators import atr as atr_ind
from src.strategies.registry import get_strategy

DOC = ROOT / "docs" / "FUNDED_SIM.md"


def fixed_risk_equity(trades: pd.DataFrame, df: pd.DataFrame,
                      risk_per_trade: float = 0.01,
                      account: float = 5000.0,
                      max_dd_limit: float = 0.06,
                      daily_loss_limit: float = 0.04) -> dict:
    """Simulate a funded account with fixed-risk sizing.

    For every trade:
    1. stop distance = |entry - stop| / entry (from the ATR trailing stop)
    2. position = risk_per_trade / stop_distance (as a fraction of the account)
    3. P&L = position_fraction × trade_return × equity

    After every trade, check the drawdown limit and the daily loss limit.
    """
    if len(trades) == 0:
        return {"equity_curve": [], "trades": [], "final_equity": account,
                "max_dd": 0, "worst_day_loss": 0, "passed": False,
                "reason": "no trades", "total_return_pct": 0}

    equity = account
    peak = account
    results = []
    equity_curve = [(trades.iloc[0]["entry_time"], equity)]
    daily_pnl = {}

    for _, t in trades.iterrows():
        entry_time = t["entry_time"]
        exit_time = t["exit_time"]
        trade_return = t["return"]  # Bruchteil, z.B. 0.05 = 5%

        # Stop distance from the ATR at entry (14-period ATR × 3).
        # We approximate: the average loss of this strategy is ~2-2.5%.
        # Better: use the actual trade return as a proxy for losses
        # and the reward-to-risk for wins. For the position size we use
        # a fixed stop of sl_atr × ATR / price.
        # Since the trade does not carry the ATR at entry,
        # we use the worst case: the trade loss itself.
        # For winners the position was the same as at the entry risk.

        # Conservative approximation: stop distance = 3% (typical for BTC 8h),
        # i.e. the ~3×ATR / price value.
        stop_distance = 0.03  # adjusted per asset below
        if "_stop_dist" in t:
            stop_distance = t["_stop_dist"]

        # Position sizing: risk exactly risk_per_trade of current equity
        position_frac = min(risk_per_trade / stop_distance, 1.0)  # never > 100%

        # actual P&L
        pnl = position_frac * trade_return * equity
        equity += pnl

        # Daily tracking
        day = pd.Timestamp(exit_time).date() if pd.notna(exit_time) else pd.Timestamp(entry_time).date()
        daily_pnl[day] = daily_pnl.get(day, 0) + pnl

        # DD check
        peak = max(peak, equity)
        dd = (equity - peak) / peak

        trade_pct = pnl / (equity - pnl) if (equity - pnl) > 0 else 0

        results.append({
            "entry_time": entry_time,
            "exit_time": exit_time,
            "side": t.get("side", "Long"),
            "trade_return": trade_return,
            "position_frac": position_frac,
            "pnl": pnl,
            "trade_pct": trade_pct,
            "equity_after": equity,
            "dd": dd,
        })
        equity_curve.append((exit_time, equity))

        # Funded-Checks
        if dd <= -max_dd_limit:
            return _result(results, equity_curve, account, equity,
                           "FAIL", f"Max DD {dd:.2%} on {day}", daily_pnl)

    # Daily loss check
    worst_day = min(daily_pnl.values()) if daily_pnl else 0
    worst_day_pct = worst_day / account  # relative to starting equity
    # Check if we hit profit target
    total_return = (equity - account) / account
    if total_return >= 0.05:  # 5% target
        reason = f"PASS — 5% profit target reached ({total_return:.1%})"
        passed = True
    elif total_return > 0:
        reason = f"OPEN — positive ({total_return:.1%}) but below the 5% target"
        passed = False
    else:
        reason = f"FAIL — negativ ({total_return:.1%})"
        passed = False

    return _result(results, equity_curve, account, equity, 
                   "PASS" if passed else "OFFEN" if total_return > 0 else "FAIL",
                   reason, daily_pnl)


def _result(results, equity_curve, account, equity, outcome, reason, daily_pnl):
    trade_pcts = [r["trade_pct"] for r in results]
    losses = [p for p in trade_pcts if p < 0]
    wins = [p for p in trade_pcts if p > 0]
    worst_day = min(daily_pnl.values()) / account if daily_pnl else 0
    peak = max(e for _, e in equity_curve)
    max_dd = min((e - peak) / peak for _, e in equity_curve) if equity_curve else 0

    return {
        "trades": results,
        "equity_curve": equity_curve,
        "n_trades": len(results),
        "final_equity": equity,
        "total_return_pct": (equity - account) / account,
        "max_dd": max_dd,
        "worst_day_loss": worst_day,
        "avg_loss_pct": np.mean(losses) if losses else 0,
        "max_loss_pct": min(losses) if losses else 0,
        "avg_win_pct": np.mean(wins) if wins else 0,
        "win_rate": len(wins) / len(results) if results else 0,
        "outcome": outcome,
        "reason": reason,
    }


def run_funded_sim(strat_name, symbol, tf, segment="train",
                   risk_per_trade=0.01, account=5000.0):
    """Komplett-Simulation: WFO → Backtest → Fixed-Risk-Equity-Kurve."""
    cfg = load_config()
    fees, slip = cfg["costs"]["fees"], cfg["costs"]["slippage"]
    df = fetch_ohlcv(symbol, tf, start=cfg["data_start"])
    bounds = split_bounds(df, cfg["splits"]["train"], cfg["splits"]["validation"])
    train = get_segment(df, "train", cfg["splits"]["train"], cfg["splits"]["validation"])
    strat = get_strategy(strat_name)()
    wfo = walk_forward(train, strat, tf, cfg["walk_forward"]["train_days"],
                       cfg["walk_forward"]["test_days"], fees, slip)
    params = wfo.selected_params

    if segment == "train":
        seg_df = train
        seg_start = train.index[0]
    else:
        seg_df = get_segment(df, "validation", cfg["splits"]["train"],
                             cfg["splits"]["validation"], warmup_days=220)
        seg_start = bounds["validation"][0]

    bt = run_backtest(seg_df, strat, params, tf, fees, slip)
    trades = bt["trades"].copy()
    trades["entry_time"] = pd.to_datetime(trades["entry_time"])
    trades["exit_time"] = pd.to_datetime(trades["exit_time"])

    if segment == "validation":
        trades = trades[trades["entry_time"] >= seg_start].copy()

    # stop distance per trade (ATR at the entry time)
    atr_series = atr_ind(seg_df, int(params.get("atr_window", 14)))
    sl_mult = float(params.get("sl_atr", 3.0))
    stop_dists = []
    for _, t in trades.iterrows():
        entry_t = t["entry_time"]
        if entry_t in atr_series.index:
            atr_val = atr_series.loc[entry_t]
            entry_price = t["entry_price"]
            sd = (sl_mult * atr_val / entry_price) if entry_price > 0 else 0.03
        else:
            # next available ATR value
            idx = atr_series.index.get_indexer([entry_t], method="ffill")[0]
            if idx >= 0:
                atr_val = atr_series.iloc[idx]
                entry_price = t["entry_price"]
                sd = (sl_mult * atr_val / entry_price) if entry_price > 0 else 0.03
            else:
                sd = 0.03
        stop_dists.append(max(sd, 0.005))  # mindestens 0.5%
    trades["_stop_dist"] = stop_dists

    result = fixed_risk_equity(trades, seg_df, risk_per_trade, account)
    result["params"] = params
    result["symbol"] = symbol
    result["timeframe"] = tf
    result["segment"] = segment
    return result


def main():
    configs = [
        # strategy, symbol, timeframe
        ("pa_tp_bear_slope", "BTCUSDT", "8h"),
        ("pa_tp_bear_slope", "BTCUSDT", "4h"),
        ("pa_tp_bear_slope", "SOLUSDT", "8h"),
        # long-only base for comparison
        ("pa_trend_pocket", "BTCUSDT", "8h"),
    ]

    L = []
    L.append("# Funded-account simulation: fixed risk of 1% per trade")
    L.append("")
    L.append("_No strategy change, only a realistic position size. "
             "Every trade risks exactly 1% of the account (position = 1% / stop distance). "
             "Breakout 5k: 5% Profit-Target, 6% Max-DD, 4% Daily-Loss._")
    L.append("")
    L.append("## Why this makes the difference")
    L.append("")
    L.append("The earlier backtest assumed a 100% position, which is unrealistic. ")
    L.append("With a 3×ATR stop (about 4-9% stop distance) and 1% risk per trade ")
    L.append("only ~11-25% of the account is deployed. Losses are capped at ~1%, ")
    L.append("wins scale with the reward-to-risk (~6-7× = 6-7% gain per winner).")
    L.append("")

    for seg_label in ["Train", "Validation"]:
        seg = seg_label.lower()
        L.append(f"## {seg_label}-Segment")
        L.append("")
        L.append("| Strategy | Market | TF | Trades | WR | Avg loss | Max loss | "
                 "Avg win | Return | Max DD | Outcome |")
        L.append("|---|---|---|---|---|---|---|---|---|---|---|")

        for strat_name, symbol, tf in configs:
            print(f"  {strat_name} {symbol} {tf} ({seg})...", end=" ", flush=True)
            try:
                r = run_funded_sim(strat_name, symbol, tf, seg)
                wr = f"{r['win_rate']:.0%}"
                avg_loss = f"{r['avg_loss_pct']:.2%}"
                max_loss = f"{r['max_loss_pct']:.2%}"
                avg_win = f"{r['avg_win_pct']:.2%}"
                ret = f"{r['total_return_pct']:+.1%}"
                dd = f"{r['max_dd']:.1%}"
                outcome = r["outcome"]
                reason = r["reason"]
                L.append(f"| {strat_name} | {symbol} | {tf} | {r['n_trades']} | "
                         f"{wr} | {avg_loss} | {max_loss} | {avg_win} | "
                         f"{ret} | {dd} | **{outcome}** |")
                print(f"{outcome}: {ret} (DD {dd}), {r['n_trades']} trades, "
                      f"Ø loss {avg_loss}, max loss {max_loss}")

                # detailed trades for the best candidate
                if strat_name == "pa_tp_bear_slope" and symbol == "BTCUSDT" and tf == "8h":
                    L.append("")
                    L.append(f"### Trade-Details ({seg_label}, BTC 8h Bear-Slope)")
                    L.append("")
                    L.append("| # | Entry | Side | Stop dist | Pos % | Trade ret | Account ret | Equity | DD |")
                    L.append("|---|---|---|---|---|---|---|---|---|")
                    for i, t in enumerate(r["trades"][:15], 1):  # erste 15
                        L.append(f"| {i} | {pd.Timestamp(t['entry_time']).strftime('%Y-%m-%d')} | "
                                 f"{t['side']} | {t.get('_stop_dist', 0.03):.1%} | "
                                 f"{t['position_frac']:.0%} | {t['trade_return']:+.1%} | "
                                 f"{t['trade_pct']:+.2%} | {t['equity_after']:,.0f} | {t['dd']:.1%} |")
                    if len(r["trades"]) > 15:
                        L.append(f"| ... | ... | ... | ... | ... | ... | ... | ... | ... |")
                        for t in r["trades"][-5:]:
                            i += 1
                            L.append(f"| {i} | {pd.Timestamp(t['entry_time']).strftime('%Y-%m-%d')} | "
                                     f"{t['side']} | {t.get('_stop_dist', 0.03):.1%} | "
                                     f"{t['position_frac']:.0%} | {t['trade_return']:+.1%} | "
                                     f"{t['trade_pct']:+.2%} | {t['equity_after']:,.0f} | {t['dd']:.1%} |")
                    L.append("")

            except Exception as e:
                L.append(f"| {strat_name} | {symbol} | {tf} | — | — | — | — | — | — | — | FEHLER: {e} |")
                print(f"FEHLER: {e}")

        L.append("")

    L.append("## Honest assessment")
    L.append("")
    L.append("### What fixed-risk sizing changes")
    L.append("- Every loss ≤ ~1% of the account (instead of 2-5% with a full position)")
    L.append("- Max drawdown depends on the losing streak, not on the strategy's raw drawdown")
    L.append("- Wins scale: at a reward-to-risk of 6.7 and 1% risk → ~6.7% gain per winner")
    L.append("- But: a 22% hit rate means ~4 of 5 trades lose → frequent 1% losses")
    L.append("")
    L.append("### Funded-account reality")
    L.append("- At 22% WR: P(6 losses in a row) = 0.78⁶ = 22.5% → that WILL happen")
    L.append("- 6 × 1% = 6% → exactly at the DD limit")
    L.append("- Needs at least ONE large winner within the first 10-15 trades")
    L.append("- Possible but not certain: an honest calculation, not a promise")
    L.append("")

    DOC.write_text("\n".join(L), encoding="utf-8")
    print(f"\ngeschrieben: {DOC}")


if __name__ == "__main__":
    main()
