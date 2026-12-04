# sk_confluence + Elias' Trade-Overlays (10-Fenster-Robustheit)

_4h min_score2, Majors, 0,25% Risiko, Funded-Challenge (+5% vor -6% DD / -4% Daily), 10 Fenster 2024-2026. Higher-Structure + Equilibrium auf Major-Swing 34._

| Variante | PASS | FAIL | OPEN | Ø-Ret | Worst-DD | Trades | Fenster (P/F/O) |
|---|---|---|---|---|---|---|---|
| BASELINE (live: 3:1, kein BE) | 4 | 3 | 3 | +0.5% | -6.1% | 590 | P O F P F F P O P O |
| +BE@1R | 4 | 4 | 2 | -0.3% | -6.2% | 789 | P O F P F F P O P F |
| +BE+Trail | 2 | 3 | 5 | -1.0% | -6.2% | 908 | O O F O F O P O P F |
| +BE+Partial | 1 | 4 | 5 | -1.1% | -6.1% | 789 | O O F O F F O O P F |
| +Partial+Trail | 2 | 3 | 5 | -1.0% | -6.2% | 908 | O O F O F O P O P F |
| +Struct (kein HH-Short) | 2 | 1 | 7 | +0.3% | -6.0% | 488 | P O O O F O O P O O |
| +Equilibrium | 0 | 0 | 10 | -0.6% | -4.0% | 239 | O O O O O O O O O O |
| +Struct+Equi | 0 | 0 | 10 | -0.6% | -2.4% | 89 | O O O O O O O O O O |
| +Struct +BE+Trail | 0 | 2 | 8 | -0.7% | -6.0% | 527 | O O F O F O O O O O |
| +Struct+Equi +BE+Trail | 0 | 0 | 10 | -0.6% | -2.1% | 90 | O O O O O O O O O O |

**Baseline:** 4P/3F/3O, Ø +0.5%.

**Kein Overlay** schlaegt die Baseline robust ueber alle 10 Fenster. Einzelfenster-Verbesserungen = Overfitting-Verdacht.

_Robustheit ueber 10 Fenster statt Einzelfenster — verhindert die Overfitting-Falle des smc_final-Combo-Sweeps._