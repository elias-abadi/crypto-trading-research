# Tages-Verlust-Stopp — Analyse + Fix

## 1. Jan-Apr: Wo clustern die Verluste?

- 44 Trades, 29 Handelstage
- Schlechtester Tag: **-5.63%** am 2026-02-25
- Top-5-Verlusttage summiert: **-11.45%** (von 29 Tagen)

| Schlechteste Tage | Konto-Impact | Trades an dem Tag |
|---|---|---|
| 2026-02-25 | -5.63% | 4 |
| 2026-03-09 | -2.54% | 3 |
| 2026-03-16 | -1.34% | 4 |
| 2026-03-04 | -1.08% | 1 |
| 2026-01-26 | -0.86% | 1 |
| 2026-02-06 | -0.78% | 2 |

_Wenn wenige Tage den Großteil des DD verursachen, kappt ein Tages-Verlust-Stopp genau diese — ohne die Entry-Logik zu ändern._

## 2. Tages-Verlust-Stopp über alle Fenster (0,25% Risiko, Majors)

### OHNE Stopp

| Fenster | Rendite | Max-DD | 6%-Limit |
|---|---|---|---|
| Jul-Okt 25 | **+4.9%** | -6.6% | UEBER |
| Okt-Jan | **+2.3%** | -3.1% | OK |
| Jan-Apr 26 | **+0.3%** | -9.5% | UEBER |
| Apr-Jul 26 | **+6.6%** | -4.1% | OK |

**Bilanz:** 4/4 positiv · 2/4 DD im 6%-Limit.

### Stopp -3%/Tag

| Fenster | Rendite | Max-DD | 6%-Limit |
|---|---|---|---|
| Jul-Okt 25 | **+4.9%** | -6.6% | UEBER |
| Okt-Jan | **+2.3%** | -3.1% | OK |
| Jan-Apr 26 | **+2.5%** | -7.5% | UEBER |
| Apr-Jul 26 | **+6.6%** | -4.1% | OK |

**Bilanz:** 4/4 positiv · 2/4 DD im 6%-Limit.

### Stopp -2%/Tag

| Fenster | Rendite | Max-DD | 6%-Limit |
|---|---|---|---|
| Jul-Okt 25 | **+5.3%** | -6.3% | UEBER |
| Okt-Jan | **+2.3%** | -3.1% | OK |
| Jan-Apr 26 | **+2.5%** | -7.5% | UEBER |
| Apr-Jul 26 | **+6.6%** | -4.1% | OK |

**Bilanz:** 4/4 positiv · 2/4 DD im 6%-Limit.
