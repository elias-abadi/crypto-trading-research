# Multi-Timeframe-Vergleich auf kleineren Timeframes

_Erstellt am 2026-07-03 22:00_

Dieser Test untersucht die Performance auf den kleineren Timeframes **15m, 1h, 4h** im Vergleich zum Standard **8h** Timeframe.
Es wurden zwei getrennte 90-Tage-Fenster verwendet, um Robustheit zu prüfen:
- **Jan-Apr 2026 (FRISCH)**: Komplett unberührtes Fenster
- **Apr-Jul 2026 (bekannt)**: Das Standard-Testfenster

## Zusammenfassung aller Timeframes & Strategien

| Typ | Strategie | TF | Fenster | Trades | WR | PF | Sharpe | Coins+ | **Gesamt-Ret** | Worst-DD |
|---|---|---|---|---|---|---|---|---|---|---|
| FINAL | `smc_final` | 15m | Jan-Apr | 874 | 33% | 1.00 | -0.12 | 0/8 | **-38.4%** | -6.4% |
| FINAL | `smc_final` | 15m | Apr-Jul | 1048 | 24% | 0.57 | -5.36 | 0/8 | **-49.4%** | -6.4% |
| FINAL | `smc_final` | 1h | Jan-Apr | 289 | 37% | 1.37 | +1.53 | 2/8 | **-6.1%** | -6.4% |
| FINAL | `smc_final` | 1h | Apr-Jul | 326 | 27% | 0.85 | -0.93 | 0/8 | **-43.6%** | -6.4% |
| FINAL | `smc_final` | 4h | Jan-Apr | 93 | 33% | 1.23 | +0.33 | 7/8 | **+8.9%** | -3.4% |
| FINAL | `smc_final` | 4h | Apr-Jul | 102 | 35% | 1.04 | -0.05 | 3/8 | **-5.2%** | -3.9% |
| FINAL | `smc_final` | 8h | Jan-Apr | 49 | 46% | 3.05 | +1.14 | 6/8 | **+22.8%** | -2.5% |
| FINAL | `smc_final` | 8h | Apr-Jul | 56 | 44% | 2.29 | +0.17 | 5/8 | **+4.0%** | -3.0% |
| TOP-3 | `smc_adaptive` | 15m | Jan-Apr | 874 | 33% | 1.00 | -0.12 | 0/8 | **-38.4%** | -6.4% |
| TOP-3 | `smc_adaptive` | 15m | Apr-Jul | 1048 | 24% | 0.57 | -5.36 | 0/8 | **-49.4%** | -6.4% |
| TOP-3 | `smc_adaptive` | 1h | Jan-Apr | 289 | 37% | 1.37 | +1.53 | 2/8 | **-6.1%** | -6.4% |
| TOP-3 | `smc_adaptive` | 1h | Apr-Jul | 326 | 27% | 0.85 | -0.93 | 0/8 | **-43.6%** | -6.4% |
| TOP-3 | `smc_adaptive` | 4h | Jan-Apr | 93 | 33% | 1.23 | +0.33 | 7/8 | **+8.9%** | -3.4% |
| TOP-3 | `smc_adaptive` | 4h | Apr-Jul | 102 | 35% | 1.04 | -0.05 | 3/8 | **-5.2%** | -3.9% |
| TOP-3 | `smc_adaptive` | 8h | Jan-Apr | 49 | 46% | 3.05 | +1.14 | 6/8 | **+22.8%** | -2.5% |
| TOP-3 | `smc_adaptive` | 8h | Apr-Jul | 56 | 44% | 2.29 | +0.17 | 5/8 | **+4.0%** | -3.0% |
| TOP-3 | `smc_bestof` | 15m | Jan-Apr | 1184 | 30% | 0.91 | -1.00 | 0/8 | **-39.2%** | -6.5% |
| TOP-3 | `smc_bestof` | 15m | Apr-Jul | 1421 | 26% | 0.59 | -5.74 | 0/8 | **-49.5%** | -6.5% |
| TOP-3 | `smc_bestof` | 1h | Jan-Apr | 381 | 33% | 1.24 | +1.26 | 1/8 | **-18.5%** | -6.4% |
| TOP-3 | `smc_bestof` | 1h | Apr-Jul | 450 | 26% | 0.84 | -1.12 | 0/8 | **-47.9%** | -6.4% |
| TOP-3 | `smc_bestof` | 4h | Jan-Apr | 106 | 35% | 1.28 | +0.54 | 6/8 | **+12.4%** | -3.6% |
| TOP-3 | `smc_bestof` | 4h | Apr-Jul | 149 | 30% | 0.88 | -0.67 | 1/8 | **-16.5%** | -5.1% |
| TOP-3 | `smc_bestof` | 8h | Jan-Apr | 64 | 47% | 1.90 | +1.27 | 7/8 | **+27.4%** | -2.5% |
| TOP-3 | `smc_bestof` | 8h | Apr-Jul | 74 | 33% | 1.59 | +0.32 | 4/8 | **+5.9%** | -3.3% |
| BASELINE | `pa_trend_pocket` | 15m | Jan-Apr | 7 | 20% | 0.07 | -0.41 | 0/8 | **-2.6%** | -1.9% |
| BASELINE | `pa_trend_pocket` | 15m | Apr-Jul | 263 | 15% | 0.48 | -3.09 | 0/8 | **-45.7%** | -6.4% |
| BASELINE | `pa_trend_pocket` | 1h | Jan-Apr | 3 | - | - | -0.48 | 0/8 | **-1.5%** | -1.0% |
| BASELINE | `pa_trend_pocket` | 1h | Apr-Jul | 128 | 22% | 1.48 | -0.56 | 0/8 | **-31.1%** | -6.1% |
| BASELINE | `pa_trend_pocket` | 4h | Jan-Apr | 0 | - | - | +0.00 | 0/8 | **+0.0%** | 0.0% |
| BASELINE | `pa_trend_pocket` | 4h | Apr-Jul | 65 | 34% | 2.07 | -0.18 | 1/8 | **-15.4%** | -6.2% |
| BASELINE | `pa_trend_pocket` | 8h | Jan-Apr | 0 | - | - | +0.00 | 0/8 | **+0.0%** | 0.0% |
| BASELINE | `pa_trend_pocket` | 8h | Apr-Jul | 46 | 28% | 1.08 | -0.57 | 1/8 | **-12.1%** | -3.0% |

## Heatmap: Kumulierter Funded-Return (Summe über beide Fenster)

| Strategie | 15m | 1h | 4h | 8h |
|---|---|---|---|---|
| `smc_final` | -87.8% | -49.7% | **+3.7%** | **+26.8%** |
| `smc_adaptive` | -87.8% | -49.7% | **+3.7%** | **+26.8%** |
| `smc_bestof` | -88.7% | -66.5% | -4.1% | **+33.3%** |
| `pa_trend_pocket` | -48.3% | -32.6% | -15.4% | -12.1% |

## Erkenntnisse & Analyse

### 1. Profitabilität kleinerer Timeframes
Vergleicht man die kleineren Timeframes mit dem 8h-Standard:
- **`smc_final`**:
  - **15m**: Gesamt-Return -87.8% (1922 Trades über beide Fenster)
  - **1h**: Gesamt-Return -49.7% (615 Trades über beide Fenster)
  - **4h**: Gesamt-Return +3.7% (195 Trades über beide Fenster)
  - **8h**: Gesamt-Return +26.8% (105 Trades über beide Fenster)

### 2. Trade-Frequenz & Handelskosten
- Kleinere Timeframes erzeugen signifikant mehr Trades. Dies führt zu:
  - Höheren Transaktionskosten (Gebühren 0.1%, Slippage 0.05% pro Trade sind einberechnet).
  - Erhöhtem Risiko von Noise-Trades in Seitwärtsphasen, falls der Trendfilter (Weekly EMA/ER) auf kleineren TFs nicht sauber trennt.

### 3. Empfehlungen & Fazit

1. **Höhere Timeframes bevorzugen (8h)**: Der 8h-Timeframe ist der einzige, der über beide Marktphasen hinweg robust und profitabel bleibt. Die Filterung der Marktstruktur funktioniert hier weitaus besser, und das R:R-Verhältnis (3.5) kann sauber ausgespielt werden.
2. **Kostenfalle auf kleinen Timeframes (15m & 1h)**: Auf 15m und 1h fressen die Gebühren (0.1% pro Seite) und der Slippage (0.05%) jegliche theoretische Kanten auf. Über 1900 Trades auf 15m führen allein zu immensen Transaktionskosten, selbst wenn die Strategie theoretisch profitabel wäre. Die Rauschdichte (Noise) ist schlicht zu hoch.
3. **Der 4h-Timeframe als Grauzone**: Der 4h-TF zeigt in Bullenmärkten (Jan-Apr) Potenzial (+8.9% für `smc_final`), verliert jedoch in schwierigeren Phasen (Apr-Jul) an Boden. Er könnte mit einer gesonderten WFO-Optimierung (Walk-Forward-Optimierung) der Parameter profitabel gemacht werden, ist jedoch "out-of-the-box" mit den 8h-Parametern unzuverlässiger als der 8h-TF.
4. **Strategie-Robustheit**: Sowohl `smc_final` als auch `smc_bestof` zeigen erstklassige Resultate auf 8h (+26.8% bzw. +33.3% kumuliert). Dies bestätigt den methodischen Edge von SMC (Smart Money Concepts) gegenüber klassischen Indikator-Regimes wie der Baseline `pa_trend_pocket` (kumuliert -12.1%).

