# Funded-Trial — 0,5% Risiko auf ADAUSDT (unberührt)

_Kandidaten mit BTC-Train-Parametern eingefroren, angewandt auf ADAUSDT. **0.5% Risiko/Trade**, max 2:1. Breakout 5k: 5% Target, 6% Max-DD, 4% Daily-Loss._

## `mtf_pullback` (1h)

_Parameter: `{'atr_window': 14, 'daily_span': 50, 'fast_ema': 20, 'sl_atr': 2.0, 'tp_atr': 6.0, 'weekly_span': 20}`_

| Fenster | Trades | Freq/Wo | Treffer | Ø R:R | Rendite | Max-DD | 6%-Limit | Funded |
|---|---|---|---|---|---|---|---|---|
| Probemonat (30 T.) | 8 | 1.9 | 38% | +0.26R | +1.0% | -3.2% | ✅ | OFFEN |
| 90 Tage | 17 | 1.3 | 41% | +0.40R | +3.4% | -3.2% | ✅ | OFFEN |
| 180 Tage | 50 | 1.9 | 38% | +0.35R | +8.9% | -4.1% | ✅ | PASS |

## `sk_sequence` (1h)

_Parameter: `{'kl_hi': 0.667, 'kl_lo': 0.5, 'swing': 8, 'weekly_span': 20}`_

| Fenster | Trades | Freq/Wo | Treffer | Ø R:R | Rendite | Max-DD | 6%-Limit | Funded |
|---|---|---|---|---|---|---|---|---|
| Probemonat (30 T.) | 4 | 0.9 | 25% | -0.75R | -1.5% | -2.0% | ✅ | OFFEN |
| 90 Tage | 17 | 1.3 | 29% | -0.25R | -2.2% | -4.9% | ✅ | OFFEN |
| 180 Tage | 26 | 1.0 | 38% | +0.17R | +2.2% | -4.9% | ✅ | PASS |

## Trade-Ledger Probemonat (Referenz)

### `mtf_pullback`

| # | Entry | Seite | Entry | Stop-Loss | Size | Exit | Trade-% | R:R | Konto-% | Equity |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 06-06 09:00 | Short | 0.1566 | 0.1658 | 9% | 06-08 | -7.2% | -1.2R | -0.62% | 4,969$ |
| 2 | 06-09 00:00 | Short | 0.1668 | 0.1728 | 14% | 06-12 | -3.9% | -1.1R | -0.54% | 4,942$ |
| 3 | 06-12 20:00 | Short | 0.1695 | 0.1745 | 17% | 06-13 | -3.2% | -1.1R | -0.55% | 4,915$ |
| 4 | 06-13 17:00 | Short | 0.1721 | 0.1758 | 23% | 06-14 | -6.5% | -3.0R | -1.52% | 4,840$ |
| 5 | 06-15 20:00 | Short | 0.1806 | 0.1868 | 15% | 06-18 | +11.0% | +3.2R | +1.61% | 4,918$ |
| 6 | 06-19 02:00 | Short | 0.1642 | 0.1679 | 22% | 06-23 | +6.9% | +3.1R | +1.56% | 4,995$ |
| 7 | 06-24 02:00 | Short | 0.1525 | 0.1557 | 24% | 06-24 | +7.0% | +3.4R | +1.68% | 5,079$ |
| 8 | 06-25 11:00 | Short | 0.1475 | 0.1509 | 22% | 07-01 | -2.6% | -1.1R | -0.57% | 5,050$ |

### `sk_sequence`

| # | Entry | Seite | Entry | Stop-Loss | Size | Exit | Trade-% | R:R | Konto-% | Equity |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 06-10 18:00 | Short | 0.1646 | 0.1715 | 12% | 06-12 | -4.6% | -1.1R | -0.55% | 4,973$ |
| 2 | 06-13 09:00 | Short | 0.1724 | 0.1761 | 24% | 06-14 | -6.3% | -3.0R | -1.50% | 4,898$ |
| 3 | 06-19 20:00 | Short | 0.1618 | 0.1667 | 17% | 06-23 | +6.9% | +2.3R | +1.16% | 4,955$ |
| 4 | 06-25 01:00 | Short | 0.1477 | 0.1559 | 9% | 07-01 | -6.8% | -1.2R | -0.61% | 4,924$ |

_Bei 0,5% Risiko halbiert sich sowohl Drawdown als auch Rendite ggü. 1%. Ziel hier: den DD dauerhaft unter die 6%-Grenze bringen — Überleben vor Rendite. Ein einzelnes frisches Pair ist eine Indikation, kein Beweis._