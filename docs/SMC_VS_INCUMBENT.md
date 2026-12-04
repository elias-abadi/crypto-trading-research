# Frischer Vergleich: neue Combos vs. gefestigte Live-Strategie

_Fenster **2026-01-05 bis 2026-04-04** (nie zur Combo-Entwicklung genutzt), 6 Coins, identischer managed Simulator + 1%/Trade + harter 6%-DD-Cap, pooled auf 1 Konto._

| Gruppe | Variante | TF | Trades | WR | PF | avg R | **Ret** | Gesamt-DD | DD-Cap |
|---|---|---|---|---|---|---|---|---|---|
| INCUMBENT | sk_confluence @ 4h | 4h | 58 | 24% | 1.38 | +0.19 | **+10.8%** | -19.5% | **>6%** |
| INCUMBENT | sk_confluence @ 8h | 8h | 27 | 19% | 0.51 | -0.19 | **-5.2%** | -9.5% | **>6%** |
| NEU #1 | struct + BE @ 8h | 8h | 18 | 17% | 0.46 | -0.44 | **-7.8%** | -10.8% | **>6%** |
| NEU #2 | struct + BE + Trail @ 8h | 8h | 18 | 39% | 0.34 | -0.51 | **-8.8%** | -11.1% | **>6%** |
| NEU #3 | struct + BE + Partial @ 8h | 8h | 18 | 33% | 0.46 | -0.42 | **-7.5%** | -10.7% | **>6%** |
| REFERENZ | smc_final base @ 8h | 8h | 39 | 26% | 1.07 | +0.08 | **+2.3%** | -14.8% | **>6%** |

_Incumbent = sk_confluence mit live-fixierten Params (forward_standalone.py). Discovery-Fenster war Apr-Jul; dies ist das unabhaengige Kontroll-Fenster. Pooled-DD sequenziell genaehert (keine Parallel-Positionen)._