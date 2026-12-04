# Finale Validierung: smc_final

_8h, 8 Coins, 0.5% Risk/Trade, eingefrorene Params._

> **Fenster 1** (Jan-Apr 2026): KOMPLETT FRISCH, nie zuvor getestet.
> **Fenster 2** (Apr-Jul 2026): das bekannte Fenster zur Kontrolle.

## Vergleich ueber beide Fenster

| Typ | Strategie | Fenster | Trades | WR | PF | Sharpe | Coins+ | **Gesamt-Ret** | Worst-DD |
|---|---|---|---|---|---|---|---|---|---|
| FINAL | `smc_final` | Jan-Apr | 49 | 46% | 3.05 | +1.14 | 6/8 | **+22.8%** | -2.5% |
| FINAL | `smc_final` | Apr-Jul | 56 | 44% | 2.29 | +0.17 | 5/8 | **+4.0%** | -3.0% |
| TOP-3 | `smc_adaptive` | Jan-Apr | 49 | 46% | 3.05 | +1.14 | 6/8 | **+22.8%** | -2.5% |
| TOP-3 | `smc_adaptive` | Apr-Jul | 56 | 44% | 2.29 | +0.17 | 5/8 | **+4.0%** | -3.0% |
| TOP-3 | `smc_bestof` | Jan-Apr | 64 | 47% | 1.90 | +1.27 | 7/8 | **+27.4%** | -2.5% |
| TOP-3 | `smc_bestof` | Apr-Jul | 74 | 33% | 1.59 | +0.32 | 4/8 | **+5.9%** | -3.3% |
| BASELINE | `pa_trend_pocket` | Jan-Apr | 0 | - | - | +0.00 | 0/8 | **+0.0%** | 0.0% |
| BASELINE | `pa_trend_pocket` | Apr-Jul | 46 | 28% | 1.08 | -0.57 | 1/8 | **-12.1%** | -3.0% |

## Detail: `smc_final`

### Jan-Apr 2026

| Coin | Trades | WR | Ret | DD | PF | Sharpe | Funded |
|---|---|---|---|---|---|---|---|
| ADAUSDT | 7 | 71% | +37.1% | -5.8% | 8.97 | +3.87 | **PASS** |
| SOLUSDT | 4 | 75% | +34.4% | -6.0% | 7.70 | +3.83 | **PASS** |
| XRPUSDT | 5 | 60% | +18.6% | -17.5% | 2.09 | +1.78 | **PASS** |
| AVAXUSDT | 6 | 50% | +18.5% | -19.8% | 2.10 | +1.83 | **PASS** |
| ETHUSDT | 7 | 43% | +6.1% | -15.8% | 1.47 | +0.98 | **OFFEN** |
| BNBUSDT | 8 | 38% | -2.9% | -10.2% | 0.79 | -0.64 | **FAIL** |
| LINKUSDT | 5 | 20% | -6.8% | -18.3% | 0.72 | -0.85 | **OFFEN** |
| BTCUSDT | 7 | 14% | -9.3% | -15.3% | 0.55 | -1.70 | **FAIL** |
| **GESAMT** | **49** | **46%** | **+22.8%** | **-2.5%** | **3.05** | **+1.14** | |

### Apr-Jul 2026

| Coin | Trades | WR | Ret | DD | PF | Sharpe | Funded |
|---|---|---|---|---|---|---|---|
| XRPUSDT | 9 | 67% | +37.2% | -3.4% | 6.15 | +5.35 | **PASS** |
| ETHUSDT | 9 | 56% | +26.4% | -3.9% | 3.91 | +3.93 | **OFFEN** |
| SOLUSDT | 6 | 50% | +7.0% | -16.2% | 1.53 | +1.01 | **OFFEN** |
| AVAXUSDT | 3 | 33% | +0.1% | -9.9% | 1.06 | +0.13 | **OFFEN** |
| ADAUSDT | 9 | 33% | -7.7% | -14.7% | 0.79 | -0.57 | **OFFEN** |
| BTCUSDT | 5 | - | -12.4% | -14.6% | - | -2.86 | **FAIL** |
| BNBUSDT | 9 | 22% | -13.7% | -15.9% | 0.27 | -2.34 | **FAIL** |
| LINKUSDT | 6 | - | -20.0% | -22.4% | - | -3.32 | **FAIL** |
| **GESAMT** | **56** | **44%** | **+4.0%** | **-3.0%** | **2.29** | **+0.17** | |

## Fazit

| Metrik | smc_final | Baseline |
|---|---|---|
| Jan-Apr (frisch) | **+22.8%** | +0.0% |
| Apr-Jul (bekannt) | **+4.0%** | -12.1% |
| Summe | **+26.8%** | -12.1% |

_Eingefrorene Params, keine Nachoptimierung, zwei unabhaengige Fenster._