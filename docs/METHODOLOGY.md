# Methodik — Kann ein autonomer Agent robuste Trading-Muster finden?

_Research-Projekt, Elias · Stand Juli 2026. Diese Datei ist das teilbare
Herzstück: Sie erklärt, was getestet wird, wie, und warum die Architektur so
gebaut ist. Die konkreten Ergebnisse stehen in [RESULTS.md](RESULTS.md), die
Einzel-Runs unter `runs/artifacts/`._

## Forschungsfrage

Nicht: „Baue einen profitablen Bot." Sondern:
**Findet ein systematischer Such-Agent, der viele Krypto-Strategien testet,
einen echten Edge — oder produziert er nur überfittete Scheinergebnisse, die
out-of-sample zusammenbrechen?**

Das ist die ehrlichere und wissenschaftlich interessantere Frage. Ein „Bot, der
im Backtest 300% macht" ist trivial zu erzeugen und fast immer wertlos. Der Wert
dieses Projekts liegt im *Nachweis*, ob ein Ergebnis echt ist — und in der
Disziplin, die das erzwingt.

## Das Kernproblem: Data Snooping

Wer genug Strategien, Timeframes und Parameter durchprobiert, findet *garantiert*
etwas, das im Backtest gut aussieht — rein durch Zufall (Multiple Comparison
Problem). Je mehr man testet, desto sicherer der Fehlalarm. Die gesamte
Architektur existiert, um genau das zu verhindern und *messbar* zu machen.

## Die vier Verteidigungslinien

### 1. Fixierter Search Space
Strategien, Timeframes und Parameter-Grids stehen **vor** dem Testen fest
([config/search_space.yaml](../config/search_space.yaml)) und werden nicht
dynamisch erweitert. So bleibt die Zahl der Versuche zählbar — Voraussetzung für
die statistische Korrektur (Punkt 4). 5 Strategiefamilien:

| Familie | Idee | Strategien |
|---|---|---|
| Trend | Trends fortschreiben | EMA-Cross, Pullback |
| Mean-Reversion | Übertreibungen faden | Bollinger-Z, RSI |
| Breakout | Ausbrüche mitnehmen | Donchian |
| Volatilität | Kompression → Expansion | Vola-Squeeze |
| Composite | eigene: Regime-Switch | ER-basierter Umschalter |
| Price-Action | Struktur statt nur Indikatoren | Fib Golden Pocket (0.5–0.667), Multi-TF D/W-EMA, Fib×EMA-Confluence |

Die Price-Action-Familie basiert auf echter Swing-Struktur (kausal bestätigte
Pivots) und Multi-Timeframe-Kontext (Daily/Weekly EMAs auf den Basis-Chart
projiziert) — bewusst nicht rein indikatorbasiert.

### 2. Strikte Datentrennung
Chronologisch: **Train 60% / Validation 20% / Holdout 20%**.
- Train: hier wählt der Agent Parameter (Walk-Forward).
- Validation: **genau ein** Durchlauf pro Kandidat, keine Rück-Optimierung.
- Holdout: technisch **gesperrt** (`get_segment` wirft ohne explizites Flag),
  jeder Zugriff wird auditiert. Wird nur **einmal am Projektende** für die
  finalen Kandidaten geöffnet.

### 3. Walk-Forward statt Einzel-Backtest
Statt einer Backtest-Zahl: rollierende Fenster (120 Tage Train → 30 Tage Test,
weiterschieben). Pro Fenster wird die beste Parameter-Kombination auf dem
Train-Teil gewählt und auf dem *darauffolgenden, ungesehenen* Test-Teil
gemessen. Die Test-Teile zusammen ergeben eine echte Out-of-Sample-Kurve. Das
bestraft Strategien, die nur in einer Marktphase funktionieren.

### 4. Overfitting-Kontrolle (das Kernstück)
Jeder Kandidat muss eine Kette von Gates überleben:

1. **Min. 30 Trades** — weniger ist statistisch bedeutungslos.
2. **OOS-Sharpe > 0** — muss out-of-sample überhaupt Geld verdienen.
3. **Parameter-Sensitivität ±10%** — bei kleiner Parameteränderung darf die
   Performance nicht kollabieren, sonst ist der „Edge" eine Zufallsspitze.
4. **Deflated Sharpe Ratio ≥ 0.90** (Bailey & López de Prado 2014) — korrigiert
   den Sharpe für die **Gesamtzahl aller je getesteten Kombinationen**. Mit
   jedem Versuch steigt die Latte. Deshalb werden auch **gescheiterte Runs
   vollständig gezählt** — sie sind Teil der Statistik, nicht Müll.
5. **Validation-Pass** — erst danach der einmalige Validation-Durchlauf.

## Warum gescheiterte Runs genauso wichtig sind

Ein rejecteter Run ist kein verschwendeter Run. Er (a) erhöht korrekt die
Deflated-Sharpe-Latte für alle folgenden, und (b) ist ehrliche Dokumentation
dessen, was *nicht* funktioniert — der wertvollste und meist verschwiegene Teil
jeder Trading-Forschung. Jeder Run, ob Pass oder Fail, erzeugt ein
vollständiges Artefakt (`runs/artifacts/<run>/report.md`) mit Hypothese,
getestetem Parameterraum, Fold-Auswahl, jeder Gate-Entscheidung — und einer
**Trade-Liste** (`trades.csv`): jeder einzelne Trade mit Seite, Ein- und
Ausstiegszeit, Preisen und Return. Damit ist transparent, *was* genau *wann*
gehandelt wurde, nicht nur die aggregierte Kennzahl.

## Vom Research zum Geld (Phasen)

- **Phase A (jetzt):** reiner Research-/Backtest-Modus. Findet die Methodik
  robuste Kandidaten? Kein Geld, kein Paper-Trading.
- **Phase B (später):** Die 2–3 Kandidaten, die *alles* überlebt haben, gehen in
  den Forward-Test (Paper/minimal live). Erst hier wird der Holdout geöffnet.
- **Danach ggf.:** Signale (kein Auto-Trading) für einen Funded Account
  (Breakout Prop). Breakout erlaubt fast alle Cryptos — deshalb testen wir
  Kandidaten cross-asset (BTC/ETH/SOL/BNB/XRP) als Robustheitsnachweis.

Der Übergang von Phase zu Phase ist an *Evidenz* geknüpft, nicht an Hoffnung.
Wenn nichts die Gates überlebt, ist das ein valides und teilbares Ergebnis:
„Auf diesem Strategieraum, mit ehrlicher Methodik, kein nachweisbarer Edge."

## Reproduzierbarkeit

```powershell
.venv\Scripts\python -m src.agent.batch --batch 1   # ganzer Batch + RESULTS.md
.venv\Scripts\python -m src.agent.report            # Roh-Übersicht aus der DB
```

Alle Runs liegen in `db/runs.db` (SQLite), alle Artefakte unter
`runs/artifacts/`. Daten: Binance public OHLCV, gecacht als Parquet. Kosten im
Backtest: 0,10% Fees + 0,05% Slippage pro Seite (konservativ).
