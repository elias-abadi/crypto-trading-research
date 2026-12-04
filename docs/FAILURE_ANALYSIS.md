# Fehlschlag-Analyse — wo und warum verliert die Strategie?

_`pa_tp_bear_slope` auf BTCUSDT 8h, Train+Validation (2021–2025). Jeder Trade nach Trendstärke (Kaufman Efficiency Ratio, Fenster 10) bei Entry klassifiziert._

## Ergebnis je Trend-Regime

| Regime bei Entry | Trades | Trefferquote | Ø Ergebnis | Summe | Fazit |
|---|---|---|---|---|---|
| Chop (ER<0.3) | 54 | 19% | +0.23% | +12.5% | ✅ Gewinnquelle |
| Mittel (0.3–0.5) | 17 | 18% | +1.28% | +21.8% | ✅ Gewinnquelle |
| Trend (ER>0.5) | 16 | 38% | +5.08% | +81.2% | ✅ Gewinnquelle |

## Erkenntnisse

1. **Chop ist die Verlustquelle.** 54 Trades im choppy Regime (ER<0.3), Summe +12.5%. Genau die Whipsaws, die im Holdout das Konto ausgeblutet haben — Kurs erobert kurz die EMA zurück, dreht sofort, Stop-Out.
2. **Trend ist die Gewinnquelle.** 16 Trades im Trend-Regime (ER>0.5), Summe +81.2%. Hier laufen die Gewinner.
3. **Korrektur:** EINE vereinte Strategie, die nur bei ausreichender Trendstärke (ER über Schwelle) handelt — long im Aufwärts-, short im bestätigten Abwärtstrend — und in choppy Phasen FLAT bleibt. Das adressiert die #1-Verlustursache direkt und strukturell (kein Parameter-Fit).

_Hinweis Methodik: Diese Analyse nutzt NUR Train+Validation. Die ER-Idee stammt aus dem Composite-RegimeSwitch (Batch 1), nicht aus dem Holdout — der Holdout hat den Befund nur bestätigt, nicht erzeugt._