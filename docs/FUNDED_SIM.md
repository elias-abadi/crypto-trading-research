# Funded-Account-Simulation — Fixed-Risk 1% pro Trade

_Keine Strategieänderung — nur realistische Positionsgröße. Jeder Trade riskiert genau 1% des Kontos (Position = 1% / Stop-Distanz). Breakout 5k: 5% Profit-Target, 6% Max-DD, 4% Daily-Loss._

## Warum das den Unterschied macht

Der bisherige Backtest rechnet mit 100% Position — unrealistisch. 
Bei einem 3×ATR-Stop (ca. 4-9% Stop-Distanz) und 1% Risiko pro Trade 
setzt man nur ~11-25% des Kontos ein. Verluste sind auf ~1% gedeckelt, 
Gewinne skalieren mit dem CRV (~6-7× = 6-7% Gewinn pro Winner).

## Train-Segment

| Strategie | Markt | TF | Trades | WR | Ø Verlust | Max Verlust | Ø Gewinn | Rendite | Max-DD | Ergebnis |
|---|---|---|---|---|---|---|---|---|---|---|
| pa_tp_bear_slope | BTCUSDT | 8h | 66 | 23% | -0.30% | -0.84% | 2.08% | +16.2% | -14.9% | **PASS** |

### Trade-Details (Train, BTC 8h Bear-Slope)

| # | Entry | Seite | Stop-Dist | Pos-% | Trade-Ret | Konto-Ret | Equity | DD |
|---|---|---|---|---|---|---|---|---|
| 1 | 2021-09-14 | Long | 3.0% | 10% | -0.0% | -0.00% | 5,000 | -0.0% |
| 2 | 2021-10-28 | Long | 3.0% | 12% | +2.8% | +0.33% | 5,016 | 0.0% |
| 3 | 2021-12-01 | Long | 3.0% | 11% | -2.7% | -0.30% | 5,001 | -0.3% |
| 4 | 2022-02-17 | Short | 3.0% | 12% | +8.3% | +1.01% | 5,051 | 0.0% |
| 5 | 2022-03-04 | Short | 3.0% | 9% | -3.0% | -0.27% | 5,038 | -0.3% |
| 6 | 2022-03-10 | Short | 3.0% | 9% | -3.8% | -0.32% | 5,021 | -0.6% |
| 7 | 2022-05-05 | Short | 3.0% | 16% | +23.6% | +3.74% | 5,209 | 0.0% |
| 8 | 2022-06-01 | Short | 3.0% | 12% | -2.1% | -0.26% | 5,196 | -0.3% |
| 9 | 2022-06-07 | Short | 3.0% | 12% | -5.5% | -0.67% | 5,161 | -0.9% |
| 10 | 2022-06-08 | Short | 3.0% | 11% | +32.5% | +3.59% | 5,347 | 0.0% |
| 11 | 2022-07-10 | Short | 3.0% | 11% | -0.5% | -0.06% | 5,344 | -0.1% |
| 12 | 2022-07-17 | Short | 3.0% | 11% | -7.3% | -0.83% | 5,300 | -0.9% |
| 13 | 2022-07-25 | Short | 3.0% | 10% | -8.0% | -0.76% | 5,259 | -1.6% |
| 14 | 2022-08-17 | Short | 3.0% | 14% | +11.6% | +1.62% | 5,344 | -0.0% |
| 15 | 2022-09-13 | Short | 3.0% | 11% | +2.9% | +0.32% | 5,362 | 0.0% |
| ... | ... | ... | ... | ... | ... | ... | ... | ... |
| 16 | 2024-03-20 | Long | 3.0% | 8% | -3.7% | -0.31% | 5,847 | -0.5% |
| 17 | 2024-03-22 | Long | 3.0% | 9% | -3.8% | -0.33% | 5,828 | -0.8% |
| 18 | 2024-03-24 | Long | 3.0% | 10% | +0.9% | +0.09% | 5,833 | -0.7% |
| 19 | 2024-04-04 | Long | 3.0% | 14% | -1.4% | -0.19% | 5,822 | -0.9% |
| 20 | 2024-04-05 | Long | 3.0% | 13% | -1.9% | -0.24% | 5,808 | -1.1% |

| pa_tp_bear_slope | BTCUSDT | 4h | 66 | 20% | -0.36% | -1.29% | 1.74% | +3.0% | -9.8% | **FAIL** |
| pa_tp_bear_slope | SOLUSDT | 8h | 75 | 21% | -0.23% | -0.62% | 3.13% | +38.7% | -28.6% | **PASS** |
| pa_trend_pocket | BTCUSDT | 8h | 58 | 22% | -0.29% | -0.84% | 1.99% | +13.1% | -14.0% | **PASS** |

## Validation-Segment

| Strategie | Markt | TF | Trades | WR | Ø Verlust | Max Verlust | Ø Gewinn | Rendite | Max-DD | Ergebnis |
|---|---|---|---|---|---|---|---|---|---|---|
| pa_tp_bear_slope | BTCUSDT | 8h | 21 | 19% | -0.26% | -0.58% | 1.87% | +2.8% | -5.8% | **OFFEN** |

### Trade-Details (Validation, BTC 8h Bear-Slope)

| # | Entry | Seite | Stop-Dist | Pos-% | Trade-Ret | Konto-Ret | Equity | DD |
|---|---|---|---|---|---|---|---|---|
| 1 | 2024-04-22 | Long | 3.0% | 11% | -2.4% | -0.27% | 4,986 | -0.3% |
| 2 | 2024-05-04 | Long | 3.0% | 12% | -1.0% | -0.12% | 4,980 | -0.4% |
| 3 | 2024-05-07 | Long | 3.0% | 14% | -2.4% | -0.34% | 4,963 | -0.7% |
| 4 | 2024-05-13 | Long | 3.0% | 17% | -1.8% | -0.31% | 4,948 | -1.0% |
| 5 | 2024-05-15 | Long | 3.0% | 16% | +4.1% | +0.67% | 4,981 | -0.4% |
| 6 | 2024-06-12 | Long | 3.0% | 20% | -2.4% | -0.49% | 4,957 | -0.9% |
| 7 | 2024-08-01 | Long | 3.0% | 14% | -2.1% | -0.29% | 4,942 | -1.2% |
| 8 | 2024-08-27 | Short | 3.0% | 14% | +2.7% | +0.38% | 4,961 | -0.8% |
| 9 | 2024-11-03 | Long | 3.0% | 18% | -1.6% | -0.30% | 4,946 | -1.1% |
| 10 | 2024-11-05 | Long | 3.0% | 17% | +34.7% | +6.07% | 5,247 | 0.0% |
| 11 | 2024-12-24 | Long | 3.0% | 12% | -0.9% | -0.11% | 5,241 | -0.1% |
| 12 | 2024-12-25 | Long | 3.0% | 13% | -1.1% | -0.14% | 5,233 | -0.3% |
| 13 | 2025-01-02 | Long | 3.0% | 17% | -0.5% | -0.08% | 5,229 | -0.3% |
| 14 | 2025-01-03 | Long | 3.0% | 18% | -0.9% | -0.16% | 5,221 | -0.5% |
| 15 | 2025-01-14 | Long | 3.0% | 15% | +2.4% | +0.36% | 5,240 | -0.1% |
| ... | ... | ... | ... | ... | ... | ... | ... | ... |
| 16 | 2025-01-29 | Long | 3.0% | 13% | -2.4% | -0.31% | 5,217 | -0.6% |
| 17 | 2025-02-20 | Long | 3.0% | 23% | -2.5% | -0.57% | 5,187 | -1.1% |
| 18 | 2025-03-02 | Long | 3.0% | 11% | -2.3% | -0.24% | 5,175 | -1.4% |
| 19 | 2025-04-02 | Short | 3.0% | 19% | -3.1% | -0.58% | 5,145 | -1.9% |
| 20 | 2025-04-02 | Short | 3.0% | 14% | -0.4% | -0.05% | 5,142 | -2.0% |

| pa_tp_bear_slope | BTCUSDT | 4h | 27 | 22% | -0.36% | -1.10% | 1.80% | +2.9% | -7.6% | **OFFEN** |
| pa_tp_bear_slope | SOLUSDT | 8h | 32 | 22% | -0.20% | -0.49% | 1.39% | +4.6% | -6.9% | **OFFEN** |
| pa_trend_pocket | BTCUSDT | 8h | 22 | 18% | -0.27% | -0.58% | 2.20% | +3.9% | -7.0% | **OFFEN** |

## Ehrliche Einordnung

### Was Fixed-Risk-Sizing ändert
- Jeder Verlust ≤ ~1% des Kontos (statt 2-5% bei Vollposition)
- Max-DD hängt von der Losing-Streak ab, nicht vom Roh-DD der Strategie
- Gewinne skalieren: bei CRV 6.7 und 1% Risiko → ~6.7% Gewinn pro Winner
- Aber: 22% Trefferquote = ~4 von 5 Trades verlieren → häufige 1%-Verluste

### Funded-Account-Realität
- Mit 22% WR: Prob(6 Verluste in Folge) = 0.78⁶ = 22.5% → das WIRD passieren
- 6 × 1% = 6% → genau am DD-Limit
- Braucht mindestens EINEN großen Winner in den ersten 10-15 Trades
- Das ist möglich aber nicht sicher — ehrlich kalkuliert, kein Versprechen
