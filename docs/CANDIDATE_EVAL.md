# Kandidaten-Auswertung & reale Trading-Umgebung

_BTC 8h. Train 2021-01-01→2024-04-20, Validation 2024-04-20→2025-05-27 (ungesehen bei der Optimierung). Holdout bleibt gesperrt._

## 1. Die Overfitting-Lehre — Train sieht toll aus, Validation nicht

| Version | Train-Rendite | Train-Sharpe | Train-DD | Val-Rendite | Val-Sharpe | Val-Trades |
|---|---|---|---|---|---|---|
| Basis (long, kein Gate) | +75% | 0.69 | -33% | +16% | 0.69 | 22 |
| + 200d-Regime-Gate (long) | +56% | 0.74 | -21% | +11% | 0.54 | 18 |
| + Regime-Gate + Shorts | +119% | 0.96 | -23% | -1% | 0.09 | 27 |

**Befund:** Alle drei bestehen die formalen Gates inkl. Validation (nach dem Warmup-Fix). ABER die Rangfolge nach OUT-OF-SAMPLE-Qualität ist eindeutig: **Basis > Regime-Gate > Long/Short.** Jede 'Optimierung' auf dem Train verbesserte die Train-Zahlen, aber verschlechterte die Validation. Die simpelste Version generalisiert am besten. Das ist die zentrale, teuer erkaufte Lektion: Train-Optimierung ≠ echter Edge. Rationaler Schluss: Der beste Kandidat ist die **Basis-TrendPocket (long-only)** — nicht die getunten Versionen, obwohl sie auf dem Papier besser aussehen.

## 2. Bringen Shorts etwas? (Long vs. Short)

| Segment | Seite | Trades | Trefferquote | Ø Ergebnis | Summe |
|---|---|---|---|---|---|
| Train | Long | 39 | 21% | +1.5% | +60% |
| Train | Short | 30 | 30% | +1.5% | +44% |
| Validation | Long | 18 | 17% | +0.9% | +16% |
| Validation | Short | 9 | 11% | -1.3% | -12% |

## 3. Verlust-Analyse (LS-Version, ganzer Zeitraum)

| Einstieg | Seite | Haltedauer | Ergebnis |
|---|---|---|---|
| 2022-07-25 | Short | 2 days 00:00:00 | -8.0% |
| 2022-07-17 | Short | 0 days 08:00:00 | -7.3% |
| 2022-06-07 | Short | 0 days 16:00:00 | -5.5% |
| 2023-04-26 | Long | 0 days 08:00:00 | -5.0% |
| 2023-03-02 | Long | 0 days 08:00:00 | -5.0% |
| 2024-08-20 | Short | 1 days 08:00:00 | -4.3% |

## 4. Reale Umgebung — Zustand & Signal (Stand letzter erlaubter Bar)

- **Datum:** 2025-05-27 · **BTC:** 110,140
- **Weekly-EMA(20):** 91,201 · **Daily-EMA(20):** 104,883 · **200-Tage-Linie:** 94,142
- **Regime:** 🟢 Makro-Bull (long erlaubt)
- **Regel-Logik:** Long nur bei Reclaim der Daily-EMA im Makro-Bull; Short nur bei Bruch der Daily-EMA im Makro-Bär; Trailing-Stop 3×ATR.

Die letzten Trades (Validation) — so liest sich ein Signal in der Praxis:

| Einstieg | Ausstieg | Seite | Entry | Exit | Ergebnis |
|---|---|---|---|---|---|
| 2025-01-14 08:00 | 2025-01-27 | Long | 96,520 | 99,048 | +2.4% |
| 2025-01-27 16:00 | 2025-01-28 | Long | 102,134 | 101,285 | -1.0% |
| 2025-01-29 00:00 | 2025-02-01 | Long | 102,807 | 100,585 | -2.4% |
| 2025-02-20 16:00 | 2025-02-21 | Long | 98,354 | 96,134 | -2.5% |
| 2025-03-02 16:00 | 2025-03-03 | Long | 94,317 | 92,317 | -2.3% |
| 2025-03-28 00:00 | 2025-04-01 | Short | 85,170 | 85,324 | -0.4% |
| 2025-04-02 00:00 | 2025-04-02 | Short | 84,384 | 86,801 | -3.1% |
| 2025-04-02 16:00 | 2025-04-09 | Short | 82,475 | 82,615 | -0.4% |
