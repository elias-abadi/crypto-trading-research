# Härtung — sk_confluence 4h Score≥2 + DD-Wächter −4%

_Referenz (Majors): 5/10 PASS, 0/10 FAIL. Robust = ähnliche Werte, kein FAIL-Ausbruch._

## A) Frische Coins (Generalisierung)
- 9 nie-getunte Coins: **3/10 PASS, 0/10 FAIL**

## B) Parameter-Sensitivität (je ein Parameter variiert)

| Variante | PASS | FAIL |
|---|---|---|
| Basis | 5 | 0 |
| swing=10 | 5 | 0 |
| swing=14 | 5 | 0 |
| sl_atr=1.5 | 3 | 0 |
| sl_atr=2.5 | 4 | 0 |
| rr=2.5 | 4 | 0 |
| rr=3.5 | 5 | 0 |
| sr_tol=0.01 | 5 | 0 |
| sr_tol=0.02 | 5 | 0 |

## C) DD-Wächter-Level (Majors)

| Wächter | PASS | FAIL |
|---|---|---|
| −3% | 5 | 0 |
| −4% | 5 | 0 |
| −5% | 5 | 0 |
| kein | 5 | 3 |

## D) Kosten-Puffer (Majors, DD-Wächter −4%)

| Kosten/Round-Trip | PASS | FAIL |
|---|---|---|
| 0.3% | 5 | 0 |
| 0.6% | 5 | 0 |

_Härtung bestanden, wenn: frische Coins ähnlich, Parameter-Varianten stabil (kein Kollaps), FAIL bleibt 0 über Wächter-Level, und doppelte Kosten nicht tödlich._