# Cross-Asset-Robustheitstest — 0,5% Risiko, frische Assets

_Eingefrorene BTC-Train-Parameter, angewandt auf 4 Assets ohne Per-Coin-Tuning. 0.5% Risiko/Trade, max 2:1, Zeitraum 180 Tage. Frage: generalisiert der Edge, oder war ADA Glück?_

## `mtf_pullback`

| Asset | Trades | Treffer | Ø R:R | Rendite (180T) | Max-DD | 6%-Limit | Funded |
|---|---|---|---|---|---|---|---|
| ADAUSDT | 50 | 38% | +0.35R | +8.9% | -4.1% | ✅ | PASS |
| LINKUSDT | 48 | 31% | +0.11R | +2.4% | -9.3% | ❌ | PASS |
| AVAXUSDT | 48 | 31% | +0.11R | +2.3% | -11.5% | ❌ | PASS |
| DOGEUSDT | 46 | 30% | +0.00R | -0.2% | -10.4% | ❌ | PASS |

**Bilanz mtf_pullback:** 3/4 positiv · 1/4 DD im 6%-Limit · 4/4 Funded-PASS.

## `sk_sequence`

| Asset | Trades | Treffer | Ø R:R | Rendite (180T) | Max-DD | 6%-Limit | Funded |
|---|---|---|---|---|---|---|---|
| ADAUSDT | 26 | 38% | +0.17R | +2.2% | -4.9% | ✅ | PASS |
| LINKUSDT | 13 | 46% | +0.59R | +3.8% | -1.3% | ✅ | OFFEN |
| AVAXUSDT | 13 | 38% | +0.35R | +2.2% | -2.3% | ✅ | OFFEN |
| DOGEUSDT | 12 | 25% | +0.04R | +0.2% | -2.4% | ✅ | OFFEN |

**Bilanz sk_sequence:** 4/4 positiv · 4/4 DD im 6%-Limit · 1/4 Funded-PASS.

## Lesart

- **≥ 3/4 positiv + DD im Limit** → robuster Edge, reif für Forward-Paper.
- **Gemischt (~2/4)** → dünner, regime-/asset-abhängiger Edge. Überlebt (DD im Limit), aber kein verlässlicher Profit.
- **≤ 1/4 positiv** → ADA war Glück; der Edge ist nicht robust.

_Ein 180-Tage-Fenster pro Asset. Der finale Schiedsrichter bleibt echtes Forward-Paper über die kommenden Wochen._