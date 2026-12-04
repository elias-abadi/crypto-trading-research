# Ergebnis-Übersicht — Finale Strategie `smc_final`

## Das Regelwerk (fixiert)

| Baustein | Regel |
|---|---|
| Bias | Weekly-EMA(20): Long darüber, Short darunter |
| Regime | Efficiency Ratio: >0,4 Trend (1 Signal), 0,2–0,4 Chop (2 Signale), <0,2 kein Trade |
| Entry | SMC-Confluence: Order Block / Fair Value Gap / Liquidity Sweep |
| Stop | Strukturell eng, knapp hinter dem SMC-Level |
| Ziel | Festes 3,5:1 R:R ("let your winners run") |
| Risiko | 0,25% pro Trade, max 1× Position |
| Schutz | Tages-Verlust-Stopp −3% ("cut your losses short") |

## Krypto-Majors (8 Coins) — je 90-Tage-Fenster

| Fenster | Trades | Freq/Wo | Treffer | Ø Gewinn/Verlust (R) | **CRV** | **Rendite** | Max-DD | 6%-Limit |
|---|---|---|---|---|---|---|---|---|
| Jul–Okt 25 | 59 | 4.6 | 41% | +3.4 / -1.8 | 1.91 | **+4.9%** | -6.6% | ❌ |
| Okt–Jan 25/26 | 32 | 2.4 | 38% | +3.4 / -1.6 | 2.17 | **+2.3%** | -3.1% | ✅ |
| Jan–Apr 26 | 44 | 3.5 | 39% | +3.9 / -2.4 | 1.63 | **+2.5%** | -7.5% | ❌ |
| Apr–Jul 26 | 44 | 3.5 | 39% | +4.2 / -1.7 | 2.51 | **+6.6%** | -4.1% | ✅ |

**Ø je 90 Tage: +4.1% · 4/4 Fenster positiv · Ø Trefferquote 39% · Ø CRV 2.06**

## Andere Asset-Klassen (Bilanz, Detail in ASSET_CLASSES.md)

| Klasse | positiv | DD im Limit | Fazit |
|---|---|---|---|
| Krypto-Majors | 4/4 | 2/4 | Edge vorhanden, DD grenzwertig |
| Indizes | 1/4 | 4/4 | kein Edge, aber ruhig |
| Forex | 0/4 | 2/4 | kein Edge (mean-reverting) |
| Rohstoffe | 2/4 | 4/4 | schwach, gemischt |

## Ehrliches Fazit

- **Konsistenz:** Einziger Ansatz des Projekts, der auf Krypto-Majors 4/4 Zeitfenster positiv ist (auch im choppy Regime).
- **R:R-Profil:** niedrige Trefferquote, aber Gewinner deutlich größer als Verlierer (festes 3,5:1) — klassisches "cut losses, run winners".
- **Blocker:** DD 2/4 knapp über dem 6%-Funded-Limit; Rendite dünn (Ø niedrige einstellige % je 90 Tage). Prop-Retries machen es dennoch handelbar.
- **Reichweite:** Der Edge ist krypto-spezifisch, generalisiert NICHT auf Indizes/Forex/Rohstoffe.
- **Nächster ehrlicher Test:** Forward-Paper (echte Zeit als Schiedsrichter).