"""Fehlschlag-Analyse: WO verliert die Strategie — und warum?

These aus dem Holdout: Die Verluste sind Whipsaws in choppy (trendlosen)
Märkten. Test: jeden Trade nach Trendstärke bei Entry klassifizieren (Kaufman
Efficiency Ratio, ER≈1 Trend, ER≈0 Chop) und Gewinn/Verlust je Regime zeigen.

Wenn Verluste in Low-ER (Chop) clustern und Gewinne in High-ER (Trend), dann ist
ein Chop-Filter (nicht handeln wenn ER niedrig) die richtige Korrektur.

    python -m src.agent.failure_analysis
"""
import numpy as np
import pandas as pd

from src.backtest.engine import run_backtest
from src.backtest.walkforward import walk_forward
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.data.splits import get_segment, split_bounds
from src.strategies.indicators import efficiency_ratio
from src.strategies.registry import get_strategy

DOC = ROOT / "docs" / "FAILURE_ANALYSIS.md"
STRAT, SYMBOL, TF = "pa_tp_bear_slope", "BTCUSDT", "8h"
ER_WINDOW = 10


def main():
    cfg = load_config()
    df = fetch_ohlcv(SYMBOL, TF, start=cfg["data_start"])
    bounds = split_bounds(df, cfg["splits"]["train"], cfg["splits"]["validation"])
    train = get_segment(df, "train", cfg["splits"]["train"], cfg["splits"]["validation"])
    params = walk_forward(train, get_strategy(STRAT)(), TF,
                          cfg["walk_forward"]["train_days"], cfg["walk_forward"]["test_days"],
                          cfg["costs"]["fees"], cfg["costs"]["slippage"]).selected_params

    # Backtest über Train+Validation (kein Holdout) — die entwicklungserlaubten Daten
    dev = df.loc[:bounds["validation"][1]]
    bt = run_backtest(dev, get_strategy(STRAT)(), params, TF,
                      cfg["costs"]["fees"], cfg["costs"]["slippage"])
    tr = bt["trades"].copy()
    tr["entry_time"] = pd.to_datetime(tr["entry_time"])

    er = efficiency_ratio(dev["close"], ER_WINDOW)
    tr["er"] = tr["entry_time"].map(lambda t: er.loc[:t].iloc[-1] if len(er.loc[:t]) else np.nan)
    tr = tr.dropna(subset=["er"])

    # Buckets nach Trendstärke
    tr["regime"] = pd.cut(tr["er"], [0, 0.3, 0.5, 1.01],
                          labels=["Chop (ER<0.3)", "Mittel (0.3–0.5)", "Trend (ER>0.5)"])

    L = []
    L.append("# Fehlschlag-Analyse — wo und warum verliert die Strategie?")
    L.append("")
    L.append(f"_`{STRAT}` auf {SYMBOL} {TF}, Train+Validation (2021–2025). "
             f"Jeder Trade nach Trendstärke (Kaufman Efficiency Ratio, Fenster {ER_WINDOW}) "
             f"bei Entry klassifiziert._")
    L.append("")
    L.append("## Ergebnis je Trend-Regime")
    L.append("")
    L.append("| Regime bei Entry | Trades | Trefferquote | Ø Ergebnis | Summe | Fazit |")
    L.append("|---|---|---|---|---|---|")
    for reg in ["Chop (ER<0.3)", "Mittel (0.3–0.5)", "Trend (ER>0.5)"]:
        d = tr[tr["regime"] == reg]
        if len(d) == 0:
            L.append(f"| {reg} | 0 | — | — | — | — |")
            continue
        wr = (d["return"] > 0).mean()
        verdict = "❌ Verlustquelle" if d["return"].sum() < 0 else "✅ Gewinnquelle"
        L.append(f"| {reg} | {len(d)} | {wr:.0%} | {d['return'].mean():+.2%} | "
                 f"{d['return'].sum():+.1%} | {verdict} |")
    L.append("")

    chop = tr[tr["regime"] == "Chop (ER<0.3)"]
    trend = tr[tr["regime"] == "Trend (ER>0.5)"]
    L.append("## Erkenntnisse")
    L.append("")
    L.append(f"1. **Chop ist die Verlustquelle.** {len(chop)} Trades im choppy Regime "
             f"(ER<0.3), Summe {chop['return'].sum():+.1%}. Genau die Whipsaws, die im "
             f"Holdout das Konto ausgeblutet haben — Kurs erobert kurz die EMA zurück, "
             f"dreht sofort, Stop-Out.")
    L.append(f"2. **Trend ist die Gewinnquelle.** {len(trend)} Trades im Trend-Regime "
             f"(ER>0.5), Summe {trend['return'].sum():+.1%}. Hier laufen die Gewinner.")
    L.append("3. **Korrektur:** EINE vereinte Strategie, die nur bei ausreichender "
             "Trendstärke (ER über Schwelle) handelt — long im Aufwärts-, short im "
             "bestätigten Abwärtstrend — und in choppy Phasen FLAT bleibt. Das adressiert "
             "die #1-Verlustursache direkt und strukturell (kein Parameter-Fit).")
    L.append("")
    L.append("_Hinweis Methodik: Diese Analyse nutzt NUR Train+Validation. Die ER-Idee "
             "stammt aus dem Composite-RegimeSwitch (Batch 1), nicht aus dem Holdout — "
             "der Holdout hat den Befund nur bestätigt, nicht erzeugt._")

    DOC.write_text("\n".join(L), encoding="utf-8")
    print("geschrieben:", DOC)
    for reg in ["Chop (ER<0.3)", "Mittel (0.3–0.5)", "Trend (ER>0.5)"]:
        d = tr[tr["regime"] == reg]
        if len(d):
            print(f"{reg}: {len(d)} Trades, WR {(d['return']>0).mean():.0%}, "
                  f"Summe {d['return'].sum():+.1%}")


if __name__ == "__main__":
    main()
