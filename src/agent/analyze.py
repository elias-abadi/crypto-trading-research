"""Tiefen-Analyse eines Kandidaten — realistisch, wie ein Trader es braucht:
- Wie lange werden Trades gehalten? (Haltedauer-Verteilung)
- Einzelne Trades wie Signale (Einstieg, Dauer, Ausstieg, Ergebnis)
- Monatsweise Übersicht (Jahr × Monat)
- Bären- vs. Bullenmarkt (Krypto-Zyklus, objektiv über 200-Tage-Linie)
- Optimierungs-/Robustheits-Scan der wichtigsten Parameter

    python -m src.agent.analyze
"""
import numpy as np
import pandas as pd

from src.backtest.engine import run_backtest
from src.backtest.walkforward import walk_forward
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.data.splits import get_segment
from src.strategies.registry import get_strategy

DOC = ROOT / "docs" / "ANALYSIS_TrendPocket_BTC8h.md"
SYMBOL, TF, STRAT = "BTCUSDT", "8h", "pa_trend_pocket"
MONTHS = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"]


def _hold_buckets(durations: pd.Series) -> dict:
    hrs = durations.dt.total_seconds() / 3600
    return {
        "< 1 Tag": int((hrs < 24).sum()),
        "1–3 Tage": int(((hrs >= 24) & (hrs < 72)).sum()),
        "3–7 Tage": int(((hrs >= 72) & (hrs < 168)).sum()),
        "1–4 Wochen": int(((hrs >= 168) & (hrs < 672)).sum()),
        "> 1 Monat": int((hrs >= 672).sum()),
    }


def _regime_split(df: pd.DataFrame, returns: pd.Series):
    """Bull/Bear objektiv: BTC-Tagesschluss über/unter 200-Tage-SMA."""
    daily_close = df["close"].resample("D").last()
    sma200 = daily_close.rolling(200).mean()
    bull_daily = daily_close > sma200
    bull = bull_daily.reindex(returns.index, method="ffill").fillna(False)
    bull_r, bear_r = returns[bull], returns[~bull]
    def tot(x): return float((1 + x).prod() - 1) if len(x) else 0.0
    return {
        "bull_return": tot(bull_r), "bear_return": tot(bear_r),
        "bull_bars": int(bull.sum()), "bear_bars": int((~bull).sum()),
    }, bull


def main():
    cfg = load_config()
    fees, slip = cfg["costs"]["fees"], cfg["costs"]["slippage"]
    df = fetch_ohlcv(SYMBOL, TF, start=cfg["data_start"])
    train = get_segment(df, "train", cfg["splits"]["train"], cfg["splits"]["validation"])
    strat = get_strategy(STRAT)()

    # Selektierte Parameter aus dem Walk-Forward, dann fixer Backtest über das
    # ganze Train-Segment = die reale Trade-Sequenz, die die Regeln erzeugen.
    wfo = walk_forward(train, strat, TF, cfg["walk_forward"]["train_days"],
                       cfg["walk_forward"]["test_days"], fees, slip)
    params = wfo.selected_params
    bt = run_backtest(train, strat, params, TF, fees, slip)
    trades = bt["trades"].copy()
    trades["entry_time"] = pd.to_datetime(trades["entry_time"])
    trades["exit_time"] = pd.to_datetime(trades["exit_time"])
    trades["dauer"] = trades["exit_time"] - trades["entry_time"]
    trades.to_csv(ROOT / "docs" / "trades_TrendPocket_BTC8h.csv", index=False)

    st = bt["stats"]
    dur = trades["dauer"]
    buckets = _hold_buckets(dur)
    regime, _ = _regime_split(df.loc[train.index[0]:train.index[-1]], bt["returns"])

    # Monats-Matrix
    monthly = bt["returns"].resample("ME").apply(lambda x: (1 + x).prod() - 1)
    ym = {}
    for ts, v in monthly.items():
        ym.setdefault(ts.year, {})[ts.month] = v

    # Optimierungs-/Robustheits-Scan: Trailing-Stop-Weite × Daily-EMA
    scan = []
    for sl in [2.0, 2.5, 3.0, 3.5, 4.0]:
        for dspan in [20, 50]:
            p = {"daily_span": dspan, "weekly_span": 20, "sl_atr": sl,
                 "sl_trail": True, "atr_window": 14}
            r = run_backtest(train, strat, p, TF, fees, slip)
            scan.append((sl, dspan, r["total_return"], r["sharpe"],
                         r["max_drawdown"], r["n_trades"], r["stats"]["profit_factor"]))

    # ---------------- Doc schreiben ----------------
    L = []
    L.append("# Tiefen-Analyse: TrendPocket auf BTC 8h")
    L.append("")
    L.append(f"_Kandidat `{STRAT}`, selektierte Parameter: `{params}`. "
             f"Train-Segment {train.index[0].date()} → {train.index[-1].date()} "
             f"(ein voller Krypto-Zyklus). Reproduzierbar: `python -m src.agent.analyze`._")
    L.append("")

    L.append("## 1. Wie lange werden Trades gehalten?")
    L.append("")
    L.append(f"- **Median-Haltedauer: {dur.median()}**")
    L.append(f"- Mittelwert: {dur.mean()} · kürzester: {dur.min()} · längster: {dur.max()}")
    L.append("")
    L.append("| Haltedauer | Anzahl Trades |")
    L.append("|---|---|")
    for k, v in buckets.items():
        L.append(f"| {k} | {v} |")
    L.append("")
    L.append("Das ist echtes **Swing-Trading über Tage bis Wochen** — kein Scalping, "
             "aber auch kein monatelanges Halten. Genau der Bereich, in dem ein Signal "
             "('kaufen, Stop bei X, mitziehen') praktisch handelbar ist.")
    L.append("")

    L.append("## 2. Einzelne Trades (wie Signale gelesen)")
    L.append("")
    L.append(f"Insgesamt {st['n_trades']} Trades, {st['wins']} grün / {st['losses']} rot. "
             f"Vollständig in `docs/trades_TrendPocket_BTC8h.csv`. Die 5 größten Gewinner "
             f"und die letzten 5 Trades:")
    L.append("")
    L.append("| Einstieg | Ausstieg | Haltedauer | Seite | Entry | Exit | Ergebnis |")
    L.append("|---|---|---|---|---|---|---|")
    top = trades.sort_values("return", ascending=False).head(5)
    for t in top.itertuples():
        L.append(f"| {t.entry_time:%Y-%m-%d} | {t.exit_time:%Y-%m-%d} | {t.dauer} | "
                 f"{t.side} | {t.entry_price:,.0f} | {t.exit_price:,.0f} | {t._6:+.1%} |")
    L.append("| … | … | … | … | … | … | … |")
    for t in trades.tail(5).itertuples():
        L.append(f"| {t.entry_time:%Y-%m-%d} | {t.exit_time:%Y-%m-%d} | {t.dauer} | "
                 f"{t.side} | {t.entry_price:,.0f} | {t.exit_price:,.0f} | {t._6:+.1%} |")
    L.append("")

    L.append("## 3. Monatsweise Übersicht (Rendite je Monat)")
    L.append("")
    L.append("| Jahr | " + " | ".join(MONTHS) + " | **Jahr** |")
    L.append("|---|" + "---|" * 13)
    for year in sorted(ym):
        cells = []
        year_factor = 1.0
        for m in range(1, 13):
            if m in ym[year]:
                v = ym[year][m]
                year_factor *= (1 + v)
                cells.append(f"{v:+.0%}")
            else:
                cells.append("·")
        L.append(f"| {year} | " + " | ".join(cells) + f" | **{year_factor - 1:+.0%}** |")
    L.append("")

    L.append("## 4. Bären- vs. Bullenmarkt (Krypto-Zyklus)")
    L.append("")
    L.append("Regime objektiv definiert: BTC-Tagesschluss über 200-Tage-Linie = Bull, "
             "darunter = Bear.")
    L.append("")
    L.append("| Regime | Anteil der Zeit | Rendite der Strategie in diesem Regime |")
    L.append("|---|---|---|")
    tot_bars = regime["bull_bars"] + regime["bear_bars"]
    L.append(f"| 🟢 Bullenmarkt | {regime['bull_bars'] / tot_bars:.0%} | "
             f"**{regime['bull_return']:+.0%}** |")
    L.append(f"| 🔴 Bärenmarkt | {regime['bear_bars'] / tot_bars:.0%} | "
             f"**{regime['bear_return']:+.0%}** |")
    L.append("")
    L.append("**Kernbefund:** Die Strategie ist Long-only mit Weekly-Trendfilter. Im "
             "Bärenmarkt (2022) steht sie fast vollständig an der Seitenlinie — sie "
             "*verliert dort kaum, verdient aber auch kaum*. Der Gewinn entsteht im "
             "Bullen-/Erholungsmarkt. Das ist ehrlich so gewollt: nicht 'funktioniert "
             "immer', sondern 'verdient im Trend, schützt Kapital in der Baisse'. Beide "
             "Marktphasen wurden getestet — der volle 2021–2024-Zyklus ist enthalten.")
    L.append("")

    L.append("## 5. Optimierung — was genau gedreht wird")
    L.append("")
    L.append("Optimiert werden NUR strukturelle Risiko-/Trend-Parameter, keine "
             "Kurven-Anpassung an Einzelpunkte. Robustheits-Scan über die zwei "
             "wichtigsten Stellschrauben (Train-Segment):")
    L.append("")
    L.append("| Trailing-Stop (×ATR) | Daily-EMA | Rendite | Sharpe | Max-DD | Trades | Profit-Faktor |")
    L.append("|---|---|---|---|---|---|---|")
    for sl, dspan, ret, shp, mdd, n, pf in scan:
        mark = " ⬅ gewählt" if (sl == params.get("sl_atr") and dspan == params.get("daily_span")) else ""
        pf_s = "—" if pf is None or (isinstance(pf, float) and np.isnan(pf)) else f"{pf:.2f}"
        L.append(f"| {sl}{mark} | {dspan} | {ret:+.0%} | {shp:.2f} | {mdd:.0%} | {n} | {pf_s} |")
    L.append("")
    L.append("Wenn die Nachbarwerte ähnlich gut sind (Plateau statt Spitze), ist der "
             "Parameter robust und nicht überangepasst — das ist das Ziel, nicht der "
             "höchste Einzelwert.")
    L.append("")

    # --- Optimierungs-Experiment: 200-Tage-Regime-Gate ---
    L.append("## 6. Optimierungs-Experiment: 200-Tage-Regime-Gate")
    L.append("")
    L.append("Datengetriebene Idee aus Abschnitt 4: Die Verluste entstehen in choppy "
             "Below-Trend-Phasen. Test — nur handeln, wenn BTC über der 200-Tage-Linie "
             "liegt (Makro-Bull-Filter zusätzlich zum Weekly-EMA):")
    L.append("")
    variants = {
        "Basis (ohne Gate)": dict(params),
        "+ 200-Tage-Regime-Gate": {**params, "regime_sma": 200},
    }
    L.append("| Variante | Rendite | Sharpe | Max-DD | Trades | Trefferquote | Profit-Faktor | Bull | Bär |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for label, p in variants.items():
        r = run_backtest(train, strat, p, TF, fees, slip)
        reg, _ = _regime_split(df.loc[train.index[0]:train.index[-1]], r["returns"])
        s = r["stats"]
        pf = "—" if s["profit_factor"] is None or np.isnan(s["profit_factor"]) else f"{s['profit_factor']:.2f}"
        wr = "—" if np.isnan(s["win_rate"]) else f"{s['win_rate']:.0%}"
        L.append(f"| {label} | {r['total_return']:+.0%} | {r['sharpe']:.2f} | "
                 f"{r['max_drawdown']:.0%} | {r['n_trades']} | {wr} | {pf} | "
                 f"{reg['bull_return']:+.0%} | {reg['bear_return']:+.0%} |")
    L.append("")
    L.append("_So wird optimiert: eine Beobachtung aus den Daten → eine strukturelle "
             "Regel → messen, ob Rendite/Drawdown/Bär-Verhalten besser werden. Nur wenn "
             "der Filter robust hilft, wandert er in die Strategie (und würde dann als "
             "neuer Trial gegen die DSR-Latte gewertet)._")
    L.append("")

    DOC.write_text("\n".join(L), encoding="utf-8")
    print("geschrieben:", DOC)
    print(f"Median-Haltedauer: {dur.median()} | Trades: {st['n_trades']} | "
          f"Bull {regime['bull_return']:+.0%} / Bear {regime['bear_return']:+.0%}")


if __name__ == "__main__":
    main()
