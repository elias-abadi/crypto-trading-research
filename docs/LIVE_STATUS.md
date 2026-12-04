# Live-Status — regelbasierte Entscheidungen des Agenten

_Stand: 2026-07-03 13:28 UTC · Konto 5,000 USD · max 1% Risiko/Trade (SL-Pflicht) · Daily-Loss-Limit 4% (= max. 4 Stop-Outs pro Tag, dann Handelsstopp)._

## BTCUSDT 8h — `pa_trend_pocket`

**Aktion: FLAT (warten)**

| | |
|---|---|
| Letzte geschlossene Kerze | 2026-07-03 00:00:00+00:00 |
| Kurs | 61,750.47 |
| Weekly-EMA / Daily-EMA / 200d-Linie | 74,227 / 62,150 / 74,992 |
| Offene Position | keine |
| Sizing bei neuem Entry | 782 USD (16% des Kontos) bei Stop-Distanz 6.4% → Risiko 50 USD |
| Parameter (eingefroren aus Train-WFO) | `{'atr_window': 14, 'daily_span': 20, 'sl_atr': 3.0, 'sl_trail': True, 'weekly_span': 20}` |

## BTCUSDT 8h — `pa_tp_bear_slope`

**Aktion: FLAT (warten)**

| | |
|---|---|
| Letzte geschlossene Kerze | 2026-07-03 00:00:00+00:00 |
| Kurs | 61,750.47 |
| Weekly-EMA / Daily-EMA / 200d-Linie | 74,227 / 62,150 / 74,992 |
| Offene Position | keine |
| Sizing bei neuem Entry | 782 USD (16% des Kontos) bei Stop-Distanz 6.4% → Risiko 50 USD |
| Parameter (eingefroren aus Train-WFO) | `{'atr_window': 14, 'bear_mode': 'slope', 'daily_span': 20, 'regime_sma': 200, 'sl_atr': 3.0, 'sl_trail': True, 'slope_weeks': 3, 'weekly_span': 20}` |

## SOLUSDT 8h — `pa_tp_bear_slope`

**Aktion: FLAT (warten)**

| | |
|---|---|
| Letzte geschlossene Kerze | 2026-07-03 00:00:00+00:00 |
| Kurs | 81.22 |
| Weekly-EMA / Daily-EMA / 200d-Linie | 90 / 73 / 94 |
| Offene Position | keine |
| Sizing bei neuem Entry | 535 USD (11% des Kontos) bei Stop-Distanz 9.4% → Risiko 50 USD |
| Parameter (eingefroren aus Train-WFO) | `{'atr_window': 14, 'bear_mode': 'slope', 'daily_span': 20, 'regime_sma': 200, 'sl_atr': 3.0, 'sl_trail': True, 'slope_weeks': 3, 'weekly_span': 20}` |

---
_Regeln: Entry nur mit Stop (ATR-Trailing). Position = 1%-Risiko / Stop-Distanz. Kein Entry, wenn Tagesverlust bereits −4 % erreicht hat. Methodik-Hinweis: Dieser Report wertet keine Holdout-Performance aus; jeder Lauf wird in `holdout_access` auditiert._