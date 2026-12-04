# Multi-Timeframe Deep-Test: Top 3 SMC-Strategien

_2026-04-04 bis 2026-07-03, 6 Coins, 4 Timeframes, 0.5% Risk/Trade._

## Alle Kombinationen (nach Gesamt-Rendite)

| # | Strategie | TF | Trades | WR | PF | Sharpe | Coins+ | Gesamt-Ret | Avg/Coin | Worst-DD |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | `smc_bestof` | 8h | 60 | 40% | 1.99 | +0.98 | 4/6 | **+9.6%** | +1.59% | -3.3% |
| 2 | `smc_adaptive` | 8h | 47 | 46% | 2.53 | +0.75 | 4/6 | **+7.0%** | +1.16% | -2.7% |
| 3 | `smc_elite` | 4h | 12 | 75% | 1.48 | +1.42 | 4/6 | **+4.3%** | +0.71% | -1.5% |
| 4 | `smc_elite` | 8h | 7 | 80% | 1.27 | +1.32 | 5/6 | **+3.1%** | +0.52% | -0.5% |
| 5 | `smc_adaptive` | 1d | 16 | 42% | 1.79 | -0.05 | 4/6 | **+2.7%** | +0.46% | -1.0% |
| 6 | `smc_bestof` | 1d | 16 | 42% | 1.72 | -0.13 | 4/6 | **+2.4%** | +0.40% | -1.0% |
| 7 | `smc_elite` | 12h | 9 | 67% | 1.06 | +0.00 | 3/6 | **+1.0%** | +0.17% | -2.0% |
| 8 | `smc_elite` | 1d | 2 | - | - | -0.77 | 0/6 | **-1.0%** | -0.17% | -0.5% |
| 9 | `smc_bestof` | 12h | 30 | 41% | 1.03 | -1.04 | 2/6 | **-1.9%** | -0.31% | -2.5% |
| 10 | `smc_adaptive` | 12h | 31 | 41% | 1.03 | -1.10 | 2/6 | **-2.4%** | -0.39% | -3.0% |
| 11 | `smc_bestof` | 4h | 86 | 42% | 0.89 | -0.45 | 1/6 | **-6.1%** | -1.01% | -3.5% |
| 12 | `smc_adaptive` | 4h | 87 | 40% | 0.82 | -0.68 | 1/6 | **-7.5%** | -1.24% | -3.5% |

## Bester Timeframe pro Strategie

- **`smc_bestof`**: bester TF = **8h** (Ret +9.6%, 4/6 positiv, PF 1.99, Sharpe +0.98)
- **`smc_adaptive`**: bester TF = **8h** (Ret +7.0%, 4/6 positiv, PF 2.53, Sharpe +0.75)
- **`smc_elite`**: bester TF = **4h** (Ret +4.3%, 4/6 positiv, PF 1.48, Sharpe +1.42)

## Detail: Top 3 Kombinationen

### #1: `smc_bestof` 8h

| Coin | Trades | WR | Ret | DD | PF | Sharpe | Funded |
|---|---|---|---|---|---|---|---|
| XRPUSDT | 10 | 70% | +50.9% | -3.7% | 5.84 | +6.10 | **PASS** |
| ETHUSDT | 11 | 55% | +30.0% | -9.2% | 3.03 | +3.24 | **OFFEN** |
| BTCUSDT | 6 | 33% | +1.2% | -11.3% | 1.16 | +0.32 | **OFFEN** |
| SOLUSDT | 8 | 25% | -5.5% | -19.5% | 0.83 | -0.47 | **OFFEN** |
| ADAUSDT | 13 | 31% | -9.4% | -14.7% | 0.78 | -0.71 | **FAIL** |
| BNBUSDT | 12 | 25% | -15.5% | -17.6% | 0.31 | -2.59 | **FAIL** |
| **GESAMT** | **60** | **40%** | **+9.6%** | **-3.3%** | **1.99** | **+0.98** | |

### #2: `smc_adaptive` 8h

| Coin | Trades | WR | Ret | DD | PF | Sharpe | Funded |
|---|---|---|---|---|---|---|---|
| XRPUSDT | 9 | 67% | +37.2% | -3.4% | 6.15 | +5.34 | **PASS** |
| ETHUSDT | 9 | 56% | +26.4% | -3.9% | 3.91 | +3.91 | **OFFEN** |
| SOLUSDT | 6 | 50% | +7.0% | -16.2% | 1.53 | +1.00 | **OFFEN** |
| ADAUSDT | 9 | 33% | -7.7% | -14.7% | 0.79 | -0.57 | **OFFEN** |
| BTCUSDT | 5 | - | -12.4% | -14.6% | - | -2.85 | **FAIL** |
| BNBUSDT | 9 | 22% | -13.7% | -15.9% | 0.27 | -2.33 | **FAIL** |
| **GESAMT** | **47** | **46%** | **+7.0%** | **-2.7%** | **2.53** | **+0.75** | |

### #3: `smc_elite` 4h

| Coin | Trades | WR | Ret | DD | PF | Sharpe | Funded |
|---|---|---|---|---|---|---|---|
| ETHUSDT | 1 | 100% | +14.0% | -1.4% | - | +4.31 | **OFFEN** |
| BTCUSDT | 1 | 100% | +8.9% | -3.7% | - | +2.27 | **OFFEN** |
| SOLUSDT | 2 | 100% | +7.0% | -1.8% | - | +3.45 | **OFFEN** |
| ADAUSDT | 2 | 50% | +5.1% | -3.7% | 2.47 | +1.44 | **OFFEN** |
| BNBUSDT | 4 | 25% | -4.6% | -8.7% | 0.50 | -1.62 | **FAIL** |
| XRPUSDT | 2 | - | -6.2% | -7.7% | - | -1.34 | **FAIL** |
| **GESAMT** | **12** | **75%** | **+4.3%** | **-1.5%** | **1.48** | **+1.42** | |

## Timeframe-Heatmap (Gesamt-Rendite)

| Strategie | 4h | 8h | 12h | 1d |
|---|---|---|---|---|
| `smc_bestof` | -6.1% | **+9.6%** | -1.9% | +2.4% |
| `smc_adaptive` | -7.5% | **+7.0%** | -2.4% | +2.7% |
| `smc_elite` | +4.3% | +3.1% | +1.0% | -1.0% |

_Fixierte BTC-Params pro TF, keine Nachoptimierung._