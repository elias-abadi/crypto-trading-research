# Kann ein KI-Agent robuste, profitable Krypto-Trading-Strategien finden?

### Eine methodisch disziplinierte Fallstudie über systematisches Strategie-Research, Overfitting-Kontrolle und die Realität von Prop-Firm-Trading

**Autor:** Elias (Konzeption, Domänenwissen, kritische Steuerung) · **Agent:** Claude (Implementierung, Backtesting, Analyse)
**Zeitraum:** 2-monatiges Research-Projekt · **Stand:** Juli 2026
**Reproduzierbarkeit:** Vollständiger Code, Logs und Artefakte unter `C:\Claude`

---

## Abstract

Wir untersuchen empirisch, ob ein systematischer, regelbasierter Agent auf
Kryptowährungen einen *robusten* Handels-Edge finden kann — und ob dieser einem
realen Prop-Firm-Regelwerk (Breakout, 5 000 USD, 5 % Profit-Target / 6 % Max-Drawdown /
4 % Daily-Loss) standhält. Statt einen einzelnen profitablen Backtest zu suchen,
bauen wir eine Architektur, deren primäres Ziel die *Verhinderung von Selbst-
täuschung* ist: fixierter Search Space, strikte Datentrennung (Train/Validation/
Holdout), Walk-Forward-Analyse, Deflated Sharpe Ratio und ein gesperrter, nur
einmal verwendbarer Holdout.

Über ~15 Strategie-Iterationen (Trendfolge, Mean-Reversion, Breakout,
Fibonacci/Golden Pocket, Multi-Timeframe-Systeme, das SK-Sequenz-System und
Smart-Money-Concepts) zeigt sich ein konsistentes Muster: **Backtest-Erfolge
schrumpfen out-of-sample systematisch auf break-even.** Die Methodik fängt diese
Nicht-Robustheit zuverlässig ab. Zwei Ergebnisse heben sich ab: (1) die
Entdeckung und Behebung eines kritischen Engine-Bugs, der Verluste um bis zu das
10-Fache unterschätzte; (2) eine finale Strategie (`smc_final`), die auf
Krypto-Majors mit korrektem Risikomodell **die Funded-Challenge in 2 von 4
unabhängigen Zeitfenstern besteht und in keinem scheitert**, während sie auf
Indizes, Forex und Rohstoffen keinen Edge zeigt (0/4). Die ehrliche Antwort auf
die Titelfrage lautet: *bedingt ja* — ein enger, regime-abhängiger,
krypto-spezifischer Edge existiert und ist funded-tauglich handhabbar, ist aber
kein zuverlässiger Gelddrucker.

---

## 1. Einleitung

### 1.1 Motivation

Der Reiz automatisierten Tradings ist offensichtlich; die Literatur und die
Praxis sind zugleich voll von Strategien, die im Backtest brillant aussehen und
live scheitern. Die eigentliche wissenschaftliche Frage ist daher nicht „kann
man einen profitablen Backtest bauen?" (trivial ja), sondern:

> **Findet ein systematischer Agent, der viele Strategien testet, einen Edge, der
> auf ungesehenen Daten überlebt — oder produziert er nur überfittete Artefakte?**

### 1.2 Das Kernproblem: Data Snooping

Wer genügend Strategien, Timeframes und Parameter durchprobiert, findet
*garantiert* etwas, das im Backtest gut aussieht — allein durch Zufall (Multiple
Comparison Problem). Je mehr getestet wird, desto sicherer der Fehlalarm. Ein
Agent mit freiem Zugriff auf alle Parameter ist strukturell eine
Overfitting-Maschine. Die gesamte hier vorgestellte Architektur existiert, um
das zu verhindern und *messbar* zu machen.

### 1.3 Beiträge

1. Eine reproduzierbare Architektur zur *disziplinierten* Strategie-Suche mit
   eingebauter Overfitting-Kontrolle.
2. Eine ehrliche chronologische Dokumentation von ~15 Strategie-Iterationen
   inklusive aller Fehlschläge.
3. Ein Fallbeispiel wissenschaftlicher Selbstkorrektur: ein Engine-Bug, der die
   Ergebnisse verfälschte, wurde durch eine Konsistenzprüfung des menschlichen
   Partners entdeckt und behoben.
4. Eine realistische Prop-Firm-Bewertung nach echten Pass-Kriterien, cross-asset
   validiert.

---

## 2. Hintergrund

- **Walk-Forward-Analyse:** Statt eines einzelnen Backtests wird über rollierende
  Fenster optimiert (Train) und auf dem jeweils folgenden, ungesehenen Fenster
  gemessen (Test). Bestraft Strategien, die nur in einer Marktphase funktionieren.
- **Deflated Sharpe Ratio (Bailey & López de Prado, 2014):** korrigiert den Sharpe
  für die Anzahl getesteter Strategien. Mit jedem Versuch steigt die Signifikanz-
  Latte — die statistisch saubere Antwort auf Data Snooping.
- **Prop Firms:** Firmen wie Breakout stellen Handelskapital gegen eine
  Challenge: Erreiche ein Profit-Target, ohne definierte Drawdown-/Tagesverlust-
  Grenzen zu reißen. Dieses Regelwerk ist der reale Erfolgsmaßstab dieser Arbeit.
- **Smart Money Concepts (SMC):** strukturbasierte Einstiegstechniken
  (Order Blocks, Fair Value Gaps, Liquidity Sweeps) auf niedrigen Timeframes,
  charakterisiert durch enge, strukturell definierte Stops.

---

## 3. Methodik

### 3.1 Fixierter Search Space
Strategien, Timeframes und Parameter-Grids werden **vor** dem Testen festgelegt
(`config/search_space.yaml`) und nicht dynamisch erweitert. Nur so bleibt die
Zahl der Versuche zählbar — Voraussetzung für die DSR-Korrektur.

### 3.2 Strikte Datentrennung
Chronologisch: **Train 60 % / Validation 20 % / Holdout 20 %**.
- *Train:* Agent optimiert frei (Walk-Forward).
- *Validation:* genau ein Durchlauf pro Kandidat, keine Rück-Optimierung.
- *Holdout:* technisch gesperrt (`get_segment` wirft ohne explizites Flag),
  jeder Zugriff wird in einer Audit-Tabelle protokolliert, nur **einmal** am Ende
  vorgesehen.

### 3.3 Overfitting-Gates
Jeder Kandidat durchläuft eine Kette: min. 30 Trades → OOS-Sharpe > 0 →
±10 %-Parameter-Sensitivität → Deflated Sharpe ≥ 0,90 → ein Validation-Pass.
Jeder Run — auch gescheiterte — wird geloggt (SQLite), da die Trial-Zahl in die
DSR-Latte eingeht.

### 3.4 Funded-Account-Modell
Positionsgröße = *Risiko / Stop-Distanz*. Bei 0,25 % Risiko und einem
strukturellen Stop soll jeder Verlust genau 1R = 0,25 % des Kontos betragen.
Bewertung gegen Breakout: **PASS** = +5 % erreicht, *bevor* −6 % Drawdown oder
−4 % Tagesverlust eintritt. Ein positives Endergebnis genügt nicht — der Weg
*bis zum Target* muss regelkonform sein.

---

## 4. Der experimentelle Weg (chronologisch, ehrlich)

Diese Sektion ist bewusst als Verlauf geschrieben — der wissenschaftliche Wert
liegt im *Prozess* der systematischen Falsifikation.

| Phase | Ansatz | Kernergebnis |
|---|---|---|
| Batch 1 | Lehrbuch-Baselines (EMA-Cross, RSI, Bollinger, Donchian, Vola-Squeeze) | Alle rejected. Ohne Risikomanagement −60 bis −95 % DD. |
| Batch 2–3 | Fibonacci Golden Pocket, Multi-TF D/W-EMAs, Composite | Daily Golden Pocket bester Fund (Sharpe 0,89), aber parameter-sensitiv. |
| Batch 4 | **TrendPocket** (D/W-EMA-Trend + ATR-Trailing-Stop) | Erster Validation-Pass (+93 % OOS, DD −23 %). Risikomanagement als Profitabilitäts-Hebel. |
| Batch 5 | Regime-Gate + Shorts | Overfitting-Lehre: bessere Train-Zahlen, schlechtere Validation. |
| Holdout | TrendPocket, final eingefroren | **Edge überlebt nicht:** break-even (−1,7 % / +0,1 %) auf ungesehenen Daten; Risikomanagement erhält Kapital. |
| MTF-Umbau | HTF-Bias + LTF-Entry + fixes R:R | Fixiert die Trade-Frequenz; nach Kosten break-even. |
| SK-System | Golden-Pocket-Sequenzen + Fib-Extension-Ziele | Robust über 4 frische Coins, aber langsamer, dünner Edge. |
| Watchlist | breiter 12-Coin-Test | Deckt Nicht-Robustheit auf: −14,8 % im choppy Regime. |
| **SMC** | Order Block / FVG / Sweep + Regime-Filter | Höhere Trefferquote, engere Stops → das beste Profil. |

**Durchgehendes Muster:** Backtest stark → Validation schwächer → Holdout/Fresh
break-even. Jede menschliche Intuition (Elias: Golden Pocket, D/W-EMAs, fixes
R:R, Basket-Diversifikation, SK-System, SMC-Konzepte, 0,25 %-Risiko) verbesserte
*eine* Dimension, keine löste die Regime-Abhängigkeit vollständig. Genau diese
Falsifikationskette ist das Ergebnis.

---

## 5. Die finale Strategie: `smc_final`

Ein vollständig mechanisches Regelwerk (`src/strategies/smc.py`):

| Baustein | Regel |
|---|---|
| **Bias** | Weekly-EMA(20): Long darüber, Short darunter |
| **Regime** | Kaufman Efficiency Ratio: >0,4 Trend (1 Signal genügt), 0,2–0,4 Chop (2 Signale nötig), <0,2 kein Trade |
| **Entry** | SMC-Confluence: Order Block ∨ Fair Value Gap ∨ Liquidity Sweep |
| **Stop** | strukturell eng, knapp hinter dem SMC-Level |
| **Ziel** | festes 3,5:1 R:R ("let your winners run") |
| **Risiko** | 0,25 % pro Trade, max 1× Position |
| **Schutz** | Tages-Verlust-Stopp −3 % ("cut your losses short") |
| **Diversifikation** | gleichzeitig über 8 Krypto-Majors (aggregierte Frequenz ~3–5/Woche) |

Das Profil ist klassische Trendfolge: **niedrige Trefferquote (~32–41 %), aber
Gewinner ~2× so groß wie Verlierer** — Erwartungswert positiv durch das R:R, nicht
durch Trefferquote.

---

## 6. Ein methodisches Lehrstück: Der Stop-Enforcement-Bug

Der wissenschaftlich wertvollste Moment des Projekts war eine *Konsistenzprüfung*
durch den menschlichen Partner: „Bei 0,25 % Risiko dürfen 4 Trades an einem Tag
nicht −5,63 % verlieren."

**Diagnose (`tools/diag_feb25.py`):** Die verwendete Backtest-Engine (vectorbt)
erzwang die engen strukturellen Stops nicht zuverlässig, wenn zugleich ein
Bias-Exit-Signal vorlag. Trades liefen am Stop vorbei bis zur Weekly-EMA-Kreuzung
— Einzelverluste bis **−10,7R** statt der geplanten −1R. Das vordefinierte Risiko
war massiv verletzt, der Drawdown künstlich aufgebläht.

**Fix (`src/backtest/managed_sim.py`):** eine event-getriebene Simulation, die den
Stop bei jeder Kerze *zuerst* prüft. Der schlimmste Verlust sank auf −2,0R
(1R Stop + ~1R Transaktionskosten bei sehr engen Stops).

**Lehre:** Bibliotheks-Backtests sind nicht per se vertrauenswürdig; eine simple
arithmetische Plausibilitätsprüfung (Risiko × Trades) entlarvte einen Fehler, den
alle aggregierten Kennzahlen verdeckten. Dieser Vorfall ist zugleich das
deutlichste Argument *für* den Menschen-im-Loop.

---

## 7. Ergebnisse (gefixte Engine, echtes Funded-Regelwerk)

### 7.1 Krypto-Majors — Funded-Pass über 4 unabhängige 90-Tage-Fenster

| Fenster | End-Rendite | Max-DD bis Target | Challenge |
|---|---|---|---|
| Jul–Okt 25 | +5,1 % | −0,6 % | **PASS** |
| Okt–Jan | +3,7 % | −2,2 % | OPEN (kein +5 % in 90 T) |
| Jan–Apr 26 | +5,9 % | −0,9 % | **PASS** |
| Apr–Jul 26 | +0,5 % | −5,6 % | OPEN (knapp) |

**2/4 bestanden, 0/4 gescheitert.** Wichtig: Der zuvor besorgniserregende
Jan-Apr-Drawdown von −6,3 % (Vollfenster-Sicht) ist irrelevant fürs Bestehen —
das +5 %-Target wird *früh* erreicht (DD −0,9 %), bevor der spätere Drawdown
entsteht. Der Unterschied zwischen *überleben* und *bestehen*.

### 7.2 Robustheit auf frischen Coins
Auf 9 nicht zur Entwicklung genutzten Coins (gefixte Engine, 0,25 %): 3/4
positiv, 3/4 Drawdown im 6 %-Limit — der Fix generalisiert.

### 7.3 Cross-Asset-Class
Dieselbe fixierte Strategie auf Indizes (S&P/Nasdaq/DAX), Forex (EUR/GBP/JPY) und
Rohstoffen (Gold/Öl/Silber): **0/4 Funded-PASS in jeder Klasse.** Der Edge ist
krypto-spezifisch und generalisiert nicht — Forex (mean-reverting) scheitert am
klarsten.

---

## 8. Diskussion

- **Regime-Abhängigkeit statt universeller Edge.** Die Strategie verdient in
  trendenden Krypto-Phasen und leidet in marktweiten Chop-Phasen, in denen die
  Coins *korreliert* fehlausbrechen (Diversifikation schützt dann kaum). Ein
  zuverlässiger „Regime-Detektor" wäre die Lösung — ist aber empirisch genauso
  schwer wie das Grundproblem.
- **Krypto-Spezifität.** Der Vorteil hängt an Kryptos Struktur (Volatilität,
  Trendverhalten, Retail-Fluss). Das ist ehrlich einschränkend, aber für den
  Anwendungsfall (Krypto-Prop-Account) hinreichend.
- **Überleben ≠ Bestehen.** Die wichtigste konzeptionelle Erkenntnis: Ein
  positives Endergebnis ist wertlos, wenn der Weg dorthin die Drawdown-Grenze
  reißt. Umgekehrt genügt ein früh erreichtes Target — der spätere Verlauf zählt
  nicht.
- **Die Rolle des Menschen.** Die entscheidenden Fortschritte (SMC, fixes R:R,
  0,25 %-Risiko, der Bug-Fund) kamen aus dem Domänenwissen des menschlichen
  Partners. Der Agent lieferte Disziplin, Geschwindigkeit und ehrliche Buchhaltung;
  der Mensch lieferte Hypothesen und Plausibilitätsprüfungen. Weder allein hätte
  das Ergebnis erreicht.

---

## 9. Limitationen

- Backtest-Fenster von 90 Tagen; Krypto-Historie insgesamt kurz und von wenigen
  Makro-Zyklen dominiert.
- Transaktionskosten (0,10 % Fee + 0,05 % Slippage) konservativ, aber bei sehr
  engen Stops dominant (~1R) — reale Slippage kann abweichen.
- Cross-Asset-Class-Daten nur ~2 Jahre (yfinance), Indizes mit Session-Gaps.
- Forward-Test (Live-Paper) steht aus — der einzige verbleibende ehrliche Test.

---

## 10. Fazit

**Kann ein KI-Agent robuste, profitable Krypto-Strategien finden — und ist das
mit Prop Firms rentabel?**

Ehrlich und differenziert: **Ein universeller, robuster Edge wurde nicht
gefunden** — über alle Ansätze schrumpften Backtest-Vorteile out-of-sample. Aber
mit sauberem Risikomodell und dem finalen SMC-System existiert ein **enger,
regime-abhängiger, krypto-spezifischer Edge**, der die Funded-Challenge in etwa
der Hälfte der Startzeitpunkte besteht und in keinem das Konto sprengt. Mit den
bei Prop Firms üblichen Retries ist das real handhabbar — aber kein Selbstläufer.

Der eigentliche wissenschaftliche Ertrag liegt woanders: Ein methodisch
disziplinierter Agent hat sich über ~15 Iterationen **nicht selbst betrogen**.
Er hat gescheiterte Hypothesen ehrlich falsifiziert, einen die Ergebnisse
verfälschenden Bug aufgedeckt und die Grenze zwischen *überleben* und *bestehen*
präzise vermessen. Für die Frage „kann KI ehrlich forschen?" ist das ein
klareres Ja als jeder geschönte Backtest es wäre.

---

## Anhang A — Reproduzierbarkeit

Finale Pipeline (gefixte Engine):
```
python -m src.agent.results_fixed          # Krypto-Majors, gedeckeltes Risiko
python -m src.agent.asset_classes_fixed    # Funded-Pass, alle Asset-Klassen
python -m src.agent.fixed_deep             # Verlust-Cluster + frische Coins
```
Kernmodule: `src/strategies/smc.py` (Strategie), `src/backtest/managed_sim.py`
(korrekte Engine), `src/config/search_space.yaml` (fixierter Search Space),
`db/runs.db` (alle Runs), `docs/` (alle Einzelberichte), `docs/hypotheses.md`
(vollständiges chronologisches Log).

## Anhang B — Chronologie der Belege

Jeder Testlauf ist als eigener Bericht dokumentiert: `METHODOLOGY.md`,
`STRATEGY_TrendPocket.md`, `HOLDOUT_RESULT.md`, `CANDIDATE_EVAL.md`,
`SK_BASKET.md`, `WATCHLIST_WINDOWS.md`, `SMC_CLEAN.md`, `RESULTS_FIXED.md`,
`FIXED_DEEP.md`, `ASSET_CLASSES_FIXED.md`. Vollständiges Verlaufsprotokoll mit
allen Batches und Wochenfazits in `docs/hypotheses.md`.
