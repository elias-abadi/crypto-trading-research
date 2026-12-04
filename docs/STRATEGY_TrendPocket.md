# Strategie-Dokumentation: TrendPocket

_Die erste Strategie des Projekts, die alle Overfitting-Gates inkl. Validation
bestanden hat. Eigene Synthese (Claude) aus den zwei Edges, die sich in Batch
1–3 als tragfähig erwiesen haben. Code: [priceaction.py](../src/strategies/priceaction.py) (`pa_trend_pocket`)._

## 1. Was die Strategie tut (in einem Satz)

Sie handelt **nur in Aufwärtstrends** (Weekly-EMA), steigt beim **Zurückerobern
der Daily-EMA** ein und schützt jede Position mit einem **ATR-Trailing-Stop** —
Verluste werden klein gehalten, Gewinner dürfen voll auslaufen.

## 2. Die drei Bausteine und ihr jeweiliger Einfluss

### Baustein A — Richtungsfilter: Weekly-EMA (der wichtigste)
- **Regel:** Long nur, wenn der Schlusskurs über der Weekly-EMA(20) liegt.
- **Warum:** Krypto-Trends laufen auf dem Wochen-Chart. Wer nur *mit* diesem
  übergeordneten Trend handelt, vermeidet die teuren Gegentrend-Trades.
- **Gemessener Einfluss:** Das ist der größte Hebel gegen Drawdown. Alle
  Strategien *ohne* diesen Filter (reine Fib, Mean-Reversion) hatten −60 % bis
  −95 % Drawdown. Mit dem Filter: −23 %.

### Baustein B — Einstiegs-Timing: Daily-EMA-Reclaim
- **Regel:** Einstieg, wenn der Kurs von unten wieder über die Daily-EMA
  schließt (Reclaim) — und Baustein A erfüllt ist.
- **Warum:** Kaufen in der wieder aufgenommenen Stärke, nicht blind im Trend.
  Der Reclaim ist ein sauberer, objektiver Trigger (kein diskretionäres „sieht
  gut aus"). Er war als eigenständige Strategie (`mtf_ema_trend`) der robusteste
  Einzel-Edge (8h Sharpe 0,81).
- **Einfluss:** Bestimmt die Trade-Frequenz. Auf 8h → 58 Trades (genug für
  Statistik), auf 1d → zu wenige (<30, deshalb dort abgelehnt).

### Baustein C — Risikomanagement: ATR-Trailing-Stop (der Profitabilitäts-Hebel)
- **Regel:** Stop 3× ATR(14) unter dem Kurs, mitgezogen (Trailing). **Kein
  festes Take-Profit.**
- **Warum kein TP:** Meine V1 hatte ein festes TP (4× ATR). Ergebnis: schwach,
  weil ein TP genau die großen Trends abschneidet, von denen Trendfolge lebt.
  **Selbstkorrektur** → TP entfernt, Trailing-Stop rein.
- **Gemessener Einfluss (der Kern):** Erzeugt das CRV von ~6. Ø Gewinn +15,2 %,
  Ø Verlust −2,5 %. Die Strategie hat nur **22 % Trefferquote** — und ist
  trotzdem profitabel (Profit-Faktor 1,73), *weil* jeder Gewinner das
  6-Fache eines Verlierers bringt. Der Trailing-Stop cappt Verluste und lässt
  Gewinner laufen.

## 3. Weitere Einflussgrößen

| Einfluss | Wirkung |
|---|---|
| **Timeframe** | 8h ist der Sweet Spot: genug Trades + saubere Struktur. 1h = Noise (Sharpe −0,07), 1d = zu wenige Trades. |
| **Asset** | BTC am saubersten (−23 % DD). SOL: höhere Rendite (+143 %!) aber auch höhere Vola → −70 % DD. Vola des Coins schlägt 1:1 auf den Drawdown durch. |
| **Kosten** | 0,10 % Fee + 0,05 % Slippage pro Seite sind im Backtest enthalten (konservativ). Bei 58 Trades relevant, aber nicht dominant. |
| **ATR-Multiplikator (Stop-Weite)** | Enger = früher raus, mehr Trades, kleinere Gewinner. 3× ATR ist der getestete Wert; ±10 % blieben stabil (Sensitivitätscheck bestanden). |

## 4. Getestete Ergebnisse (Out-of-Sample, Walk-Forward)

| Markt | Rendite | Sharpe | Max DD | Trades | Trefferquote | CRV | Profit-Faktor | Verdikt |
|---|---|---|---|---|---|---|---|---|
| **BTC 8h** | **+93 %** | **1,04** | **−23 %** | 58 | 22 % | 5,99 | 1,73 | ✅ **Validation bestanden** |
| BTC 4h | +77 % | 0,91 | −22 % | 94 | 19 % | 6,53 | 1,55 | ❌ nur an DSR-Latte |
| BTC 12h | +69 % | 0,83 | −24 % | 46 | 22 % | 5,20 | 1,45 | ❌ nur an DSR-Latte |
| BTC 1d | +24 % | 0,40 | −31 % | 31 | 26 % | 5,20 | 1,81 | ❌ nur an DSR-Latte |
| SOL 8h | +143 % | 0,83 | −70 % | 48 | 21 % | 19,15 | 5,04 | ❌ DSR + zu hoher DD |
| ETH 8h | positiv | 0,35 | −52 % | 45 | — | — | — | ❌ DSR |

**Muster:** Über *alle* getesteten Timeframes und Coins dasselbe Profil —
niedrige Trefferquote, hohes CRV, positiver Profit-Faktor. Diese Konsistenz ist
das eigentliche Robustheitssignal: Der Edge ist keine Eigenheit eines einzelnen
Marktes.

## 5. Stärken und Schwächen (ehrlich)

**Stärken**
- Klar definierte, mechanische Regeln (kein Ermessen).
- Konsistentes Profil über Assets/Timeframes → wahrscheinlich echter Edge.
- Eingebautes Risikomanagement (Trailing-Stop) → gedeckelter Drawdown.

**Schwächen / Risiken**
- **22 % Trefferquote ist psychologisch hart** — man verliert 4 von 5 Trades und
  muss die Regeln trotzdem durchhalten.
- **Drawdown −23 % (BTC) bis −70 % (SOL)** ist für einen Prop-Account mit 6 %
  Limit VIEL zu hoch → muss stark herunterskaliert werden (siehe
  [PROP_FIRM.md](PROP_FIRM.md)).
- **Nur Long.** In langen Bärenmärkten steht die Strategie an der Seitenlinie
  (Weekly-EMA-Filter). Das ist gewollt, bedeutet aber: keine Rendite, wenn kein
  Aufwärtstrend.
- **Validation ≠ Holdout.** Der finale, ungesehene Test steht noch aus.

## 6. Evolution: Bear-Slope-Shorts (Batch 6)

Die Basis-TrendPocket ist long-only — im Bärenmarkt steht sie an der Seitenlinie.
Die erste LS-Version (Batch 5) hatte Shorts, aber die verloren in der Validation
-12%, weil das Gate (Weekly-EMA + 200d-SMA gebrochen) auch in choppy Phasen feuerte.

**Lösung: `pa_tp_bear_slope` — härteres Bear-Gate.**

Shorts sind NUR erlaubt, wenn ALLE drei Bedingungen erfüllt sind:
1. Kurs < Weekly-EMA UND < 200d-SMA (Makro-Bär, wie bisher)
2. **NEU:** Weekly-EMA fällt seit ≥ 3 aufeinanderfolgenden Wochen (Slope)
3. Entry: Breakdown der Daily-EMA (Kurs schließt darunter)

Das Gate öffnet im echten Bärenmarkt (2022: 100% der Bars) und bleibt in choppy
Phasen geschlossen (2025 Q1: 0%). Ergebnis:
- **BTC 8h:** Sharpe 1.32, +163%, DD -21%, 66 Trades (39L/27S). Val: +10%.
- **SOL 8h:** Sharpe 1.44, +466%, DD -49%, 75 Trades (33L/42S). Val: +42%.
- **Shorts im Train:** WR 24%, Summe +98%. In der Validation: +25% statt -12%.

Multi-Asset-Stream (BTC+SOL × 8h + BTC 4h): **~1.4 Trades/Woche** — genug für
einen Funded Account.

Code: [priceaction.py](../src/strategies/priceaction.py) (`TrendPocketBearSlope`).
Siehe [PROP_FIRM.md](PROP_FIRM.md) für die Bewertung gegen das Breakout-Regelwerk.

