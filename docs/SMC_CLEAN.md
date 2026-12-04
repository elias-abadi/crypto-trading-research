# smc_final — sauberer Portfolio-Test auf neuen Daten

_Echte Portfolio-Equity (nicht Summe der Coins), Positionsgröße aus dem Entry-Stop, 0.5% Risiko/Trade. 8h, eingefrorene Params._

## FRISCHER Basket (9 neue Coins)

| Fenster | Trades | Freq/Wo | Treffer | Portfolio-Rendite | Max-DD | 6%-Limit | Funded |
|---|---|---|---|---|---|---|---|
| Jul-Okt 25 | 63 | 4.9 | 13% | **-30.4%** | -31.7% | ❌ | FAIL |
| Okt-Jan 25/26 | 38 | 2.9 | 42% | **+22.1%** | -15.5% | ❌ | PASS |
| Jan-Apr 26 | 32 | 2.5 | 41% | **+9.6%** | -6.2% | ❌ | PASS |
| Apr-Jul 26 | 47 | 3.7 | 34% | **-4.9%** | -12.6% | ❌ | PASS |

**Bilanz:** 2/4 Fenster positiv · 0/4 DD im Limit.

## Original-8 (korrigierte Buchhaltung)

| Fenster | Trades | Freq/Wo | Treffer | Portfolio-Rendite | Max-DD | 6%-Limit | Funded |
|---|---|---|---|---|---|---|---|
| Jul-Okt 25 | 59 | 4.6 | 41% | **+9.6%** | -12.9% | ❌ | PASS |
| Okt-Jan 25/26 | 32 | 2.4 | 38% | **+4.6%** | -6.2% | ❌ | FAIL |
| Jan-Apr 26 | 44 | 3.5 | 39% | **+0.2%** | -18.3% | ❌ | PASS |
| Apr-Jul 26 | 44 | 3.5 | 39% | **+13.4%** | -8.1% | ❌ | PASS |

**Bilanz:** 4/4 Fenster positiv · 0/4 DD im Limit.

_Portfolio-Rendite = gemeinsame Equity-Kurve bei 0,5% Risiko/Trade (realistisch), nicht die Summe der Einzel-Coins. Das ist die ehrliche Zahl._