"""Reale Trading-Umgebung + Kandidaten-Auswertung (Train vs. Validation).

Zeigt, wie der Agent tatsächlich handeln würde, und wertet die Overfitting-Lehre
aus Batch 5 aus: Warum bestehen die regime-/short-Versionen die Train-Gates, aber
NICHT die Validation? Plus Long/Short-Beitrag und Verlust-Analyse.

Kein Re-Optimieren auf Validation — reine Beobachtung/Diagnose (erlaubt).

    python -m src.agent.trade_env
"""
import numpy as np
import pandas as pd

from src.backtest.engine import PERIODS_PER_YEAR, run_backtest
from src.backtest.walkforward import walk_forward
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.data.splits import get_segment
from src.metrics.core import max_drawdown, sharpe
from src.metrics.trades import compute_trade_stats
from src.strategies.indicators import mtf_ema
from src.strategies.registry import get_strategy

DOC = ROOT / "docs" / "CANDIDATE_EVAL.md"
SYMBOL, TF = "BTCUSDT", "8h"
STRATS = [
    ("pa_trend_pocket", "Basis (long, kein Gate)"),
    ("pa_trend_pocket_regime", "+ 200d-Regime-Gate (long)"),
    ("pa_trend_pocket_ls", "+ Regime-Gate + Shorts"),
]


def _seg_metrics(ret, trades, split_ts, side="train"):
    if side == "train":
        r = ret.loc[:split_ts]
        t = trades[trades["entry_time"] <= split_ts]
    else:
        r = ret.loc[split_ts:]
        t = trades[trades["entry_time"] > split_ts]
    st = compute_trade_stats(t)
    return {
        "total_return": float((1 + r.fillna(0)).prod() - 1),
        "sharpe": sharpe(r, PERIODS_PER_YEAR[TF]),
        "max_dd": max_drawdown(r),
        "n_trades": st["n_trades"], "win_rate": st["win_rate"],
        "profit_factor": st["profit_factor"], "trades": t,
    }


def main():
    cfg = load_config()
    fees, slip = cfg["costs"]["fees"], cfg["costs"]["slippage"]
    df = fetch_ohlcv(SYMBOL, TF, start=cfg["data_start"])
    train = get_segment(df, "train", cfg["splits"]["train"], cfg["splits"]["validation"])
    val = get_segment(df, "validation", cfg["splits"]["train"], cfg["splits"]["validation"])
    combined = df.loc[train.index[0]:val.index[-1]]
    split_ts = train.index[-1]

    results = {}
    for name, label in STRATS:
        strat = get_strategy(name)()
        params = walk_forward(train, strat, TF, cfg["walk_forward"]["train_days"],
                              cfg["walk_forward"]["test_days"], fees, slip).selected_params
        bt = run_backtest(combined, strat, params, TF, fees, slip)
        tr = bt["trades"].copy()
        tr["entry_time"] = pd.to_datetime(tr["entry_time"])
        tr["exit_time"] = pd.to_datetime(tr["exit_time"])
        results[name] = {
            "label": label, "params": params,
            "train": _seg_metrics(bt["returns"], tr, split_ts, "train"),
            "val": _seg_metrics(bt["returns"], tr, split_ts, "val"),
            "all_trades": tr,
        }

    def fnum(x, pct=False):
        if x is None or (isinstance(x, float) and np.isnan(x)):
            return "—"
        return f"{x:+.0%}" if pct else f"{x:.2f}"

    L = []
    L.append("# Kandidaten-Auswertung & reale Trading-Umgebung")
    L.append("")
    L.append(f"_BTC {TF}. Train {train.index[0].date()}→{train.index[-1].date()}, "
             f"Validation {val.index[0].date()}→{val.index[-1].date()} (ungesehen bei "
             f"der Optimierung). Holdout bleibt gesperrt._")
    L.append("")

    L.append("## 1. Die Overfitting-Lehre — Train sieht toll aus, Validation nicht")
    L.append("")
    L.append("| Version | Train-Rendite | Train-Sharpe | Train-DD | Val-Rendite | Val-Sharpe | Val-Trades |")
    L.append("|---|---|---|---|---|---|---|")
    for name, _ in STRATS:
        r = results[name]
        t, v = r["train"], r["val"]
        L.append(f"| {r['label']} | {fnum(t['total_return'], True)} | {fnum(t['sharpe'])} | "
                 f"{fnum(t['max_dd'], True)} | {fnum(v['total_return'], True)} | "
                 f"{fnum(v['sharpe'])} | {v['n_trades']} |")
    L.append("")
    L.append("**Befund:** Alle drei bestehen die formalen Gates inkl. Validation (nach dem "
             "Warmup-Fix). ABER die Rangfolge nach OUT-OF-SAMPLE-Qualität ist eindeutig: "
             "**Basis > Regime-Gate > Long/Short.** Jede 'Optimierung' auf dem Train "
             "verbesserte die Train-Zahlen, aber verschlechterte die Validation. Die "
             "simpelste Version generalisiert am besten. Das ist die zentrale, teuer erkaufte "
             "Lektion: Train-Optimierung ≠ echter Edge. Rationaler Schluss: Der beste "
             "Kandidat ist die **Basis-TrendPocket (long-only)** — nicht die getunten "
             "Versionen, obwohl sie auf dem Papier besser aussehen.")
    L.append("")

    # Long/Short-Beitrag der LS-Version
    ls = results["pa_trend_pocket_ls"]["all_trades"]
    for seg, lo, hi in [("Train", None, split_ts), ("Validation", split_ts, None)]:
        sub = ls[ls["entry_time"] <= split_ts] if seg == "Train" else ls[ls["entry_time"] > split_ts]
        longs = sub[sub["side"] == "Long"]
        shorts = sub[sub["side"] == "Short"]
        results.setdefault("_ls_split", {})[seg] = (longs, shorts)

    L.append("## 2. Bringen Shorts etwas? (Long vs. Short)")
    L.append("")
    L.append("| Segment | Seite | Trades | Trefferquote | Ø Ergebnis | Summe |")
    L.append("|---|---|---|---|---|---|")
    for seg in ["Train", "Validation"]:
        longs, shorts = results["_ls_split"][seg]
        for lbl, d in [("Long", longs), ("Short", shorts)]:
            if len(d):
                wr = (d["return"] > 0).mean()
                L.append(f"| {seg} | {lbl} | {len(d)} | {wr:.0%} | {d['return'].mean():+.1%} | "
                         f"{d['return'].sum():+.0%} |")
            else:
                L.append(f"| {seg} | {lbl} | 0 | — | — | — |")
    L.append("")

    L.append("## 3. Verlust-Analyse (LS-Version, ganzer Zeitraum)")
    L.append("")
    worst = ls.sort_values("return").head(6)
    L.append("| Einstieg | Seite | Haltedauer | Ergebnis |")
    L.append("|---|---|---|---|")
    for t in worst.itertuples():
        dur = t.exit_time - t.entry_time
        L.append(f"| {t.entry_time:%Y-%m-%d} | {t.side} | {dur} | {t._6:+.1%} |")
    L.append("")

    # Aktueller Zustand (letzter Validation-Bar) — wie ein Live-Signal
    last = val.index[-1]
    wema = mtf_ema(combined, "W", 20).loc[last]
    dema = mtf_ema(combined, "D", 20).loc[last]
    price = combined["close"].loc[last]
    daily_close = combined["close"].resample("D").last()
    sma200 = daily_close.rolling(200).mean().shift(1).reindex(combined.index, method="ffill").loc[last]
    if price > wema and price > sma200:
        regime = "🟢 Makro-Bull (long erlaubt)"
    elif price < wema and price < sma200:
        regime = "🔴 Makro-Bär (short erlaubt)"
    else:
        regime = "⚪ Neutral (keine neuen Trades)"

    L.append("## 4. Reale Umgebung — Zustand & Signal (Stand letzter erlaubter Bar)")
    L.append("")
    L.append(f"- **Datum:** {last.date()} · **BTC:** {price:,.0f}")
    L.append(f"- **Weekly-EMA(20):** {wema:,.0f} · **Daily-EMA(20):** {dema:,.0f} · "
             f"**200-Tage-Linie:** {sma200:,.0f}")
    L.append(f"- **Regime:** {regime}")
    L.append(f"- **Regel-Logik:** Long nur bei Reclaim der Daily-EMA im Makro-Bull; "
             f"Short nur bei Bruch der Daily-EMA im Makro-Bär; Trailing-Stop 3×ATR.")
    L.append("")
    L.append("Die letzten Trades (Validation) — so liest sich ein Signal in der Praxis:")
    L.append("")
    L.append("| Einstieg | Ausstieg | Seite | Entry | Exit | Ergebnis |")
    L.append("|---|---|---|---|---|---|")
    val_trades = ls[ls["entry_time"] > split_ts].tail(8)
    for t in val_trades.itertuples():
        L.append(f"| {t.entry_time:%Y-%m-%d %H:%M} | {t.exit_time:%Y-%m-%d} | {t.side} | "
                 f"{t.entry_price:,.0f} | {t.exit_price:,.0f} | {t._6:+.1%} |")
    L.append("")

    DOC.write_text("\n".join(L), encoding="utf-8")
    print("geschrieben:", DOC)
    for name, _ in STRATS:
        r = results[name]
        print(f"{r['label']:35s} Train {r['train']['total_return']:+.0%} "
              f"(Sh {r['train']['sharpe']:.2f}) -> Val {r['val']['total_return']:+.0%} "
              f"(Sh {r['val']['sharpe']:.2f}, {r['val']['n_trades']} Trades)")


if __name__ == "__main__":
    main()
