# Combo-Sweep: SMC-Entry-Filter x Exit-Management

_2026-04-05 bis 2026-07-04 (90d), 6 Coins, 1%/Trade, harter 6%-Gesamt-DD-Cap, pooled auf 1 Konto. Eingefrorene smc_final-Basisparams, keine Nachoptimierung._

**Getestet:** 4 Timeframes x 4 Entry- x 4 Exit-Varianten = 64 Setups (Discovery — Multiple-Comparison beachten).

## Beste 3 (nach Pooled-Rendite, DD-Cap eingehalten)

| # | Entry | Exit | TF | Trades | WR | PF | avg R | **Ret** | Gesamt-DD |
|---|---|---|---|---|---|---|---|---|---|
| 1 | struct | be | 8h | 17 | 35% | 1.92 | +0.60 | **+10.3%** | -3.5% |
| 2 | struct | be+trail | 8h | 19 | 58% | 1.80 | +0.42 | **+8.0%** | -3.5% |
| 3 | struct | be+partial | 8h | 17 | 53% | 1.63 | +0.38 | **+6.4%** | -3.6% |

## Alle Setups (nach Rendite)

| Entry | Exit | TF | Valid | Trades | WR | PF | avg R | Ret | DD |
|---|---|---|---|---|---|---|---|---|---|
| base | be | 8h | DD>6% | 52 | 31% | 1.40 | +0.30 | +15.5% | -9.5% |
| equi | be | 8h | n<30 | 6 | 67% | 26.44 | +2.15 | +13.5% | -0.5% |
| struct | be | 8h | OK | 17 | 35% | 1.92 | +0.60 | +10.3% | -3.5% |
| struct+equi | be | 8h | n<30 | 4 | 75% | 30.97 | +2.45 | +10.1% | -0.3% |
| equi | be+partial | 8h | n<30 | 6 | 83% | 57.00 | +1.61 | +10.0% | -0.2% |
| equi | be+trail | 8h | n<30 | 6 | 100% | inf | +1.40 | +8.7% | 0.0% |
| base | be+trail | 8h | DD>6% | 54 | 46% | 1.22 | +0.16 | +8.1% | -8.3% |
| struct | be+trail | 8h | OK | 19 | 58% | 1.80 | +0.42 | +8.0% | -3.5% |
| equi | partial+trail | 8h | n<30 | 6 | 100% | inf | +1.27 | +7.9% | 0.0% |
| struct+equi | be+partial | 8h | n<30 | 4 | 100% | inf | +1.89 | +7.8% | 0.0% |
| struct+equi | be+trail | 8h | n<30 | 4 | 100% | inf | +1.65 | +6.7% | 0.0% |
| struct | be+partial | 8h | OK | 17 | 53% | 1.63 | +0.38 | +6.4% | -3.6% |
| struct+equi | partial+trail | 8h | n<30 | 4 | 100% | inf | +1.49 | +6.1% | 0.0% |
| struct | partial+trail | 8h | OK | 19 | 58% | 1.57 | +0.30 | +5.7% | -3.5% |
| base | be+partial | 8h | DD>6% | 52 | 40% | 1.10 | +0.08 | +3.4% | -9.7% |
| struct+equi | be | 12h | n<30 | 3 | 33% | 2.55 | +0.69 | +2.0% | -1.3% |
| equi | be | 12h | n<30 | 4 | 25% | 2.26 | +0.48 | +1.9% | -1.5% |
| struct+equi | be+partial | 12h | n<30 | 3 | 67% | 2.61 | +0.61 | +1.8% | -1.1% |
| equi | partial+trail | 12h | n<30 | 4 | 75% | 2.50 | +0.42 | +1.7% | -1.1% |
| equi | be+partial | 12h | n<30 | 4 | 50% | 2.27 | +0.41 | +1.6% | -1.3% |
| equi | be+trail | 12h | n<30 | 4 | 75% | 2.37 | +0.39 | +1.5% | -1.1% |
| struct+equi | partial+trail | 12h | n<30 | 3 | 67% | 2.26 | +0.48 | +1.4% | -1.1% |
| struct+equi | be+trail | 12h | n<30 | 3 | 67% | 2.13 | +0.43 | +1.3% | -1.1% |
| base | partial+trail | 8h | DD>6% | 54 | 46% | 1.00 | +0.01 | -0.0% | -9.1% |
| struct | be+trail | 12h | OK | 12 | 50% | 0.96 | -0.01 | -0.3% | -5.6% |
| struct | partial+trail | 12h | OK | 12 | 50% | 0.87 | -0.06 | -0.8% | -5.4% |
| struct | be | 12h | DD>6% | 12 | 17% | 0.87 | -0.07 | -0.9% | -7.0% |
| struct | be+partial | 12h | DD>6% | 12 | 33% | 0.79 | -0.11 | -1.4% | -6.1% |
| struct+equi | be | 4h | DD>6% | 6 | 0% | 0.00 | -1.51 | -8.7% | -8.7% |
| struct+equi | be+partial | 4h | DD>6% | 6 | 0% | 0.00 | -1.51 | -8.7% | -8.7% |
| struct+equi | be+trail | 4h | DD>6% | 6 | 0% | 0.00 | -1.51 | -8.7% | -8.7% |
| struct+equi | partial+trail | 4h | DD>6% | 6 | 0% | 0.00 | -1.51 | -8.7% | -8.7% |
| base | be+trail | 12h | DD>6% | 35 | 37% | 0.59 | -0.26 | -9.1% | -12.5% |
| base | partial+trail | 12h | DD>6% | 35 | 37% | 0.52 | -0.31 | -10.6% | -13.5% |
| struct+equi | be | 1h | DD>6% | 39 | 18% | 0.66 | -0.28 | -10.7% | -17.3% |
| base | be | 12h | DD>6% | 35 | 11% | 0.49 | -0.34 | -11.6% | -17.6% |
| base | be+partial | 12h | DD>6% | 35 | 23% | 0.44 | -0.37 | -12.4% | -16.5% |
| struct+equi | be+partial | 1h | DD>6% | 39 | 28% | 0.55 | -0.34 | -12.7% | -16.9% |
| struct | be+trail | 4h | DD>6% | 33 | 30% | 0.50 | -0.45 | -14.2% | -20.3% |
| equi | be+trail | 4h | DD>6% | 18 | 17% | 0.26 | -0.88 | -14.8% | -15.5% |
| equi | partial+trail | 4h | DD>6% | 18 | 17% | 0.19 | -0.96 | -16.1% | -16.4% |
| struct+equi | partial+trail | 1h | DD>6% | 39 | 33% | 0.40 | -0.45 | -16.3% | -16.6% |
| struct | partial+trail | 4h | DD>6% | 33 | 30% | 0.39 | -0.54 | -16.6% | -20.8% |
| struct+equi | be+trail | 1h | DD>6% | 39 | 33% | 0.39 | -0.46 | -16.6% | -17.2% |
| struct | be | 4h | DD>6% | 33 | 12% | 0.41 | -0.56 | -17.2% | -21.9% |
| equi | be+partial | 4h | DD>6% | 18 | 11% | 0.09 | -1.09 | -18.0% | -18.0% |
| equi | be | 4h | DD>6% | 18 | 6% | 0.12 | -1.12 | -18.4% | -18.4% |
| struct | be+partial | 4h | DD>6% | 33 | 21% | 0.33 | -0.61 | -18.6% | -21.4% |
| base | be+trail | 4h | DD>6% | 96 | 38% | 0.56 | -0.31 | -26.3% | -28.9% |
| struct | be | 1h | DD>6% | 119 | 19% | 0.68 | -0.28 | -29.3% | -33.6% |
| equi | partial+trail | 1h | DD>6% | 70 | 34% | 0.36 | -0.50 | -29.7% | -29.7% |
| equi | be+trail | 1h | DD>6% | 70 | 29% | 0.35 | -0.51 | -30.5% | -30.5% |
| base | be | 4h | DD>6% | 95 | 14% | 0.52 | -0.37 | -30.5% | -31.7% |
| base | partial+trail | 4h | DD>6% | 96 | 39% | 0.47 | -0.37 | -30.6% | -32.2% |
| equi | be+partial | 1h | DD>6% | 69 | 26% | 0.36 | -0.52 | -30.7% | -30.7% |
| struct | be+trail | 1h | DD>6% | 123 | 36% | 0.57 | -0.31 | -32.9% | -35.3% |
| base | be+partial | 4h | DD>6% | 95 | 24% | 0.43 | -0.41 | -33.0% | -33.3% |
| equi | be | 1h | DD>6% | 69 | 12% | 0.39 | -0.57 | -33.1% | -33.1% |
| struct | be+partial | 1h | DD>6% | 119 | 31% | 0.57 | -0.34 | -34.3% | -37.4% |
| struct | partial+trail | 1h | DD>6% | 123 | 37% | 0.52 | -0.36 | -36.2% | -38.5% |
| base | be | 1h | DD>6% | 295 | 17% | 0.53 | -0.44 | -73.9% | -76.8% |
| base | be+partial | 1h | DD>6% | 295 | 28% | 0.44 | -0.49 | -77.1% | -79.1% |
| base | be+trail | 1h | DD>6% | 317 | 30% | 0.38 | -0.48 | -78.8% | -79.8% |
| base | partial+trail | 1h | DD>6% | 317 | 33% | 0.37 | -0.51 | -80.7% | -81.7% |

_Pooled-DD ist eine Naeherung (sequenziell nach Entry, keine Parallel-Positionen). Discovery-Ergebnis — Gewinner muessen auf einem unabhaengigen Fenster bestehen, bevor man ihnen traut._