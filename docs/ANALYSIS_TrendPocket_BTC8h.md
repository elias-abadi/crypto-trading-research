# Tiefen-Analyse: TrendPocket auf BTC 8h

_Kandidat `pa_trend_pocket`, selektierte Parameter: `{'atr_window': 14, 'daily_span': 20, 'sl_atr': 3.0, 'sl_trail': True, 'weekly_span': 20}`. Train-Segment 2021-01-01 → 2024-04-20 (ein voller Krypto-Zyklus). Reproduzierbar: `python -m src.agent.analyze`._

## 1. Wie lange werden Trades gehalten?

- **Median-Haltedauer: 1 days 12:00:00**
- Mittelwert: 5 days 12:08:16.551724137 · kürzester: 0 days 08:00:00 · längster: 38 days 00:00:00

| Haltedauer | Anzahl Trades |
|---|---|
| < 1 Tag | 24 |
| 1–3 Tage | 12 |
| 3–7 Tage | 8 |
| 1–4 Wochen | 11 |
| > 1 Monat | 3 |

Das ist echtes **Swing-Trading über Tage bis Wochen** — kein Scalping, aber auch kein monatelanges Halten. Genau der Bereich, in dem ein Signal ('kaufen, Stop bei X, mitziehen') praktisch handelbar ist.

## 2. Einzelne Trades (wie Signale gelesen)

Insgesamt 58 Trades, 13 grün / 45 rot. Vollständig in `docs/trades_TrendPocket_BTC8h.csv`. Die 5 größten Gewinner und die letzten 5 Trades:

| Einstieg | Ausstieg | Haltedauer | Seite | Entry | Exit | Ergebnis |
|---|---|---|---|---|---|---|
| 2024-01-27 | 2024-03-05 | 38 days 00:00:00 | Long | 42,142 | 63,724 | +51.0% |
| 2021-02-02 | 2021-02-25 | 23 days 16:00:00 | Long | 34,240 | 47,074 | +37.2% |
| 2021-10-01 | 2021-10-24 | 23 days 08:00:00 | Long | 44,811 | 59,860 | +33.4% |
| 2023-03-13 | 2023-04-19 | 37 days 16:00:00 | Long | 22,470 | 28,783 | +27.9% |
| 2023-06-19 | 2023-07-17 | 28 days 08:00:00 | Long | 26,441 | 30,160 | +13.8% |
| … | … | … | … | … | … | … |
| 2024-03-20 | 2024-03-21 | 1 days 00:00:00 | Long | 67,874 | 65,469 | -3.7% |
| 2024-03-22 | 2024-03-22 | 0 days 08:00:00 | Long | 66,211 | 63,845 | -3.8% |
| 2024-03-24 | 2024-04-02 | 8 days 16:00:00 | Long | 65,706 | 66,422 | +0.9% |
| 2024-04-04 | 2024-04-05 | 0 days 16:00:00 | Long | 67,682 | 66,897 | -1.4% |
| 2024-04-05 | 2024-04-12 | 7 days 08:00:00 | Long | 68,225 | 67,083 | -1.9% |

## 3. Monatsweise Übersicht (Rendite je Monat)

| Jahr | Jan | Feb | Mär | Apr | Mai | Jun | Jul | Aug | Sep | Okt | Nov | Dez | **Jahr** |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2021 | -24% | +34% | +3% | -5% | -15% | +0% | +0% | +0% | -0% | +38% | -1% | -3% | **+12%** |
| 2022 | +0% | +0% | +0% | +0% | +0% | +0% | +0% | +0% | +0% | +0% | +0% | +0% | **+0%** |
| 2023 | +0% | -2% | +18% | -3% | -6% | +10% | -4% | -2% | +0% | +0% | +3% | +5% | **+19%** |
| 2024 | -1% | +44% | +3% | -10% | · | · | · | · | · | · | · | · | **+31%** |

## 4. Bären- vs. Bullenmarkt (Krypto-Zyklus)

Regime objektiv definiert: BTC-Tagesschluss über 200-Tage-Linie = Bull, darunter = Bear.

| Regime | Anteil der Zeit | Rendite der Strategie in diesem Regime |
|---|---|---|
| 🟢 Bullenmarkt | 43% | **+108%** |
| 🔴 Bärenmarkt | 57% | **-16%** |

**Kernbefund:** Die Strategie ist Long-only mit Weekly-Trendfilter. Im Bärenmarkt (2022) steht sie fast vollständig an der Seitenlinie — sie *verliert dort kaum, verdient aber auch kaum*. Der Gewinn entsteht im Bullen-/Erholungsmarkt. Das ist ehrlich so gewollt: nicht 'funktioniert immer', sondern 'verdient im Trend, schützt Kapital in der Baisse'. Beide Marktphasen wurden getestet — der volle 2021–2024-Zyklus ist enthalten.

## 5. Optimierung — was genau gedreht wird

Optimiert werden NUR strukturelle Risiko-/Trend-Parameter, keine Kurven-Anpassung an Einzelpunkte. Robustheits-Scan über die zwei wichtigsten Stellschrauben (Train-Segment):

| Trailing-Stop (×ATR) | Daily-EMA | Rendite | Sharpe | Max-DD | Trades | Profit-Faktor |
|---|---|---|---|---|---|---|
| 2.0 | 20 | +97% | 0.86 | -33% | 58 | 1.89 |
| 2.0 | 50 | +26% | 0.48 | -35% | 36 | 1.58 |
| 2.5 | 20 | +105% | 0.86 | -33% | 58 | 1.91 |
| 2.5 | 50 | +42% | 0.63 | -35% | 36 | 1.76 |
| 3.0 ⬅ gewählt | 20 | +75% | 0.69 | -33% | 58 | 1.73 |
| 3.0 | 50 | +37% | 0.57 | -35% | 36 | 1.71 |
| 3.5 | 20 | +70% | 0.66 | -33% | 58 | 1.70 |
| 3.5 | 50 | +25% | 0.43 | -35% | 36 | 1.56 |
| 4.0 | 20 | +72% | 0.67 | -33% | 58 | 1.73 |
| 4.0 | 50 | +27% | 0.43 | -35% | 36 | 1.59 |

Wenn die Nachbarwerte ähnlich gut sind (Plateau statt Spitze), ist der Parameter robust und nicht überangepasst — das ist das Ziel, nicht der höchste Einzelwert.

## 6. Optimierungs-Experiment: 200-Tage-Regime-Gate

Datengetriebene Idee aus Abschnitt 4: Die Verluste entstehen in choppy Below-Trend-Phasen. Test — nur handeln, wenn BTC über der 200-Tage-Linie liegt (Makro-Bull-Filter zusätzlich zum Weekly-EMA):

| Variante | Rendite | Sharpe | Max-DD | Trades | Trefferquote | Profit-Faktor | Bull | Bär |
|---|---|---|---|---|---|---|---|---|
| Basis (ohne Gate) | +75% | 0.69 | -33% | 58 | 22% | 1.73 | +108% | -16% |
| + 200-Tage-Regime-Gate | +56% | 0.74 | -21% | 39 | 21% | 2.12 | +56% | +0% |

_So wird optimiert: eine Beobachtung aus den Daten → eine strukturelle Regel → messen, ob Rendite/Drawdown/Bär-Verhalten besser werden. Nur wenn der Filter robust hilft, wandert er in die Strategie (und würde dann als neuer Trial gegen die DSR-Latte gewertet)._
