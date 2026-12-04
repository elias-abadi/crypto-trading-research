# 90-Tage-Vergleichstest: SMC vs. Baseline

_BTC 8h, letzte 90 Tage (2026-04-04 - 2026-07-03), 0.5% Risk/Trade, Funded-Regeln._

## Ergebnisse (nach 90d-OOS-Sharpe sortiert)

| # | Typ | Strategie | Train Sharpe | **OOS Sharpe** | OOS Ret | OOS DD | Trades | WR | PF | Funded Ret | Funded DD | Funded |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | SMC | `smc_fvg_fill` | -0.72 | **+1.05** | +5.1% | -5.7% | 6 | 33% | 1.67 | +0.3% | -1.5% | **OFFEN** |
| 2 | BASELINE | `pa_tp_bear_slope` | 1.32 | **+0.00** | +0.0% | 0.0% | 0 | - | - | +0.0% | 0.0% | **SKIP** |
| 3 | SMC | `smc_confluence` | 0.01 | **+0.00** | +0.0% | 0.0% | 0 | - | - | +0.0% | 0.0% | **SKIP** |
| 4 | HYBRID | `hybrid_smc_tp` | 0.43 | **+0.00** | +0.0% | 0.0% | 0 | - | - | +0.0% | 0.0% | **SKIP** |
| 5 | HYBRID | `hybrid_fvg_tp` | 0.37 | **+0.00** | +0.0% | 0.0% | 0 | - | - | +0.0% | 0.0% | **SKIP** |
| 6 | HYBRID | `hybrid_smc_all` | 0.64 | **+0.00** | +0.0% | 0.0% | 0 | - | - | +0.0% | 0.0% | **SKIP** |
| 7 | BASELINE | `pa_trend_pocket` | 1.04 | **-0.30** | -0.5% | -2.8% | 1 | 0% | 0.00 | -0.5% | -0.5% | **FAIL** |
| 8 | SMC | `smc_ob_trend` | 0.14 | **-1.81** | -7.8% | -10.1% | 2 | 0% | 0.00 | -1.0% | -1.0% | **FAIL** |
| 9 | SMC | `smc_sweep_reclaim` | -1.00 | **-2.81** | -1.2% | -1.2% | 1 | 0% | 0.00 | -0.5% | -0.5% | **FAIL** |

## Analyse

**SMC/Hybrid schlaegt Baseline um +1.05 Sharpe.**
- Bester SMC: `smc_fvg_fill` (OOS Sharpe +1.05, Ret +5.1%)
- Beste Baseline: `pa_tp_bear_slope` (OOS Sharpe +0.00, Ret +0.0%)

**Positiv (90d OOS):** 1/9 Strategien
- `smc_fvg_fill`: +5.1%

_Keine nachtraegliche Anpassung. Fixierte Params aus Train-WFO._