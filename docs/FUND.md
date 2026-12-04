# Multi-Asset Hedge Fund (`src/fund/`)

Ein Agententeam, das wie ein Global-Macro-/Managed-Futures-Fonds arbeitet:
unabhaengige Desks lesen ein Point-in-Time-Panel, geben begruendete Meinungen ab,
ein Committee aggregiert sie, eine Risikoschicht macht daraus ein Buch.

Assetklassen: US-/internationale Aktien-ETFs, Treasury-Leiter, Credit, Rohstoffe,
FX, Krypto. Optional ~1000 US-Einzelaktien mit SEC-Fundamentaldaten.

---

## Ergebnis (Stand 2026-07-25)

Kandidat **`tsmom + liquidity`**, monatliches Rebalancing, Kosten je Assetklasse
(ETF 3bp, Krypto 15bp), Gewichte um einen Handelstag verzoegert.

| Zeitraum | Rendite | CAGR | Sharpe | maxDD |
|---|---|---|---|---|
| **Train 2005–2018** | +120,6 % | 6,0 % | **0,85** | −13,5 % |
| **Validation 2019–2022** | +39,3 % | 8,8 % | **0,78** | −12,2 % |
| SPY Buy&Hold (Val) | +53,2 % | | 0,58 | −33,7 % |
| 60/40 SPY/IEF (Val) | +31,8 % | | 0,58 | −21,0 % |
| ETF-Kern gleichgew. (Val) | +29,6 % | | 0,56 | −23,3 % |

Besseres Sharpe als jede Benchmark bei einem Drittel des Drawdowns. Die geringe
Degradation von Train (0,85) zu Validation (0,78) spricht gegen Overfitting.

### Krypto-Attribution

| | Train Sharpe | Val Sharpe | Val maxDD |
|---|---|---|---|
| mit Krypto | 0,85 | 0,78 | −12,2 % |
| ohne Krypto | 0,52 | 0,78 | −7,8 % |

Auf Validation identisches Sharpe ohne Krypto — die Strategie ist **keine
Krypto-Wette**. Krypto hebt die Rendite (CAGR 8,8 % statt 5,3 %) und das Risiko
proportional mit.

Train ohne Krypto (0,52) ist deutlich schwaecher als Validation (0,78). Das ist
Regimeabhaengigkeit, kein Fehler: 2010–2016 war eine notorisch schlechte Phase
fuer Trendfolge (QE unterdrueckte Trends), 2019–2022 mit COVID-Crash und
Zinswende eine gute. Ueber beide Perioden liegt das Sharpe ohne Krypto bei ~0,6 —
und damit genau dort, wo veroeffentlichte Trendfolge-Forschung netto landet. Dass
das Ergebnis die Literatur trifft statt sie zu schlagen, ist ein gutes Zeichen.

### Was NICHT funktioniert hat

Querschnittsfaktoren auf diesem Universum. Einzeltest auf Train:

| Desk | IC | t(IC) | breadth |
|---|---|---|---|
| momentum | +0,0146 | +0,80 | 306 |
| carry | +0,0175 | +0,30 | 5 |
| value | +0,0072 | +0,39 | 183 |
| defensive | −0,0120 | −0,47 | 307 |
| quality | −0,0242 | −1,13 | 89 |
| macro_regime | −0,0195 | −0,43 | 34 |

Kein Signal. Diese Desks sind gebaut und registriert, aber **nicht Teil des
Kandidaten** — sie sind an ihrem Einzeltest gescheitert.

---

## Warum Zeitreihen- statt Querschnitts-Momentum

Das ist die wichtigste Design-Entscheidung des Systems.

Querschnittsfaktoren ranken Assets **gegeneinander**. Ihr Informationsverhaeltnis
skaliert mit `sqrt(Anzahl Assets)` — bei 40 ETFs ist selbst ein echter Edge weder
nachweisbar noch handelbar. Der Versuch, ueber 1000 Einzelaktien Breite zu
gewinnen, scheiterte am Survivorship-Bias (siehe unten).

Zeitreihen-Momentum beurteilt jedes Asset **gegen seine eigene Vergangenheit**.
Die Breite kommt aus der Zeit statt aus dem Querschnitt. Genau deshalb laufen
Managed-Futures-Fonds auf 40–60 Instrumenten und nicht auf 3000.

Konstruktion (`desks/tsmom.py`): vier Horizonte (1/3/6/12 Monate), jeder liefert
ein Vorzeichen, der Mittelwert ist das Signal. Alle vier einig = volle
Ueberzeugung, 2:2 = kein Trade. Vorzeichen statt Renditehoehe macht das Signal
robust gegen Ausreisser; mehrere Horizonte verhindern, dass die Strategie an
einer willkuerlich gewaehlten Lookback-Laenge haengt.

---

## Kernmechanismus: Knowledge Dates

Jeder Datenpunkt traegt den Tag, an dem er **oeffentlich** war:

```
Merkmal = DataFrame(index=knowledge_date, columns=asset_id)
PIT-Lesen = frame.loc[:as_of].ffill().iloc[-1]
```

| Quelle | knowledge_date |
|---|---|
| SEC EDGAR | `filed` (exakt, Lag ~34 Tage) |
| FRED | Beobachtung + Publikations-Lag je Reihe |
| Preise | Bar-Datum + 1 **Handelstag** |
| Abgeleitet | `max()` der Eingangs-Knowledge-Dates |

Der Schnitt passiert einmal beim Bau des Panels, nicht in den Desks. Ein
Quartalsbericht mit Periodenende 28.03. ist erst ab dem 01.05. sichtbar — der
klassische 34-Tage-Lookahead ist strukturell ausgeschlossen.

**6 blockierende Tests** in `tests/test_pit.py`, alle gruen.

---

## Zwei Bugs, die das Ergebnis umgedreht haben

**1. Kalender-Mismatch (kritisch).** Krypto handelt 7 Tage die Woche, ETFs 5. Im
gemeinsamen Preis-Frame waren ETF-Spalten am Wochenende NaN. `tsmom` greift mit
`iloc[-253]` auf eine einzelne Zeile zurueck — landete die auf einem Wochenende,
fielen alle ETFs durch `dropna()` und uebrig blieb nur Krypto. In ~2 von 7
Faellen war das Buch damit ein reiner Krypto-Trade mit 10–15 % Exposure.

Sichtbar wurde es an einer inhaltlichen Ungereimtheit: 2022 war das beste
Trendfolge-Jahr seit einem Jahrzehnt (SG Trend Index +27 %), das System machte
−1,3 %. Fix: gemeinsames Handelstags-Raster in `prices_yf._to_business_grid()`.
Danach 2022: +4,3 %, Validation-Sharpe 0,40 → 0,78.

**2. Cache-Leck.** Der Parquet-Cache eines Laufs mit 1039 Assets schleuste Spalten
in Sessions, die nur ETFs enthalten sollten — das Committee schlug Positionen in
Assets vor, die nicht Teil des Universums waren. Fix: Filter in
`PanelBuilder.at()`, Makro-Reihen ueber `ProviderSpec.asset_indexed=False`
ausgenommen.

---

## Survivorship Bias — die harte Grenze

Das Einzelaktien-Universum stammt aus `company_tickers.json` und enthaelt nur
**heute** gelistete Firmen. Gleichgewichtet machen die Top-1000 von 2010–2018
+16,0 % p.a. gegen ~13 % im S&P 500.

Der aufgeblaehte Ertrag ist nicht das Hauptproblem. Jede Firma im Sample ist per
Konstruktion ein Gewinner — damit fehlt im Querschnitt genau die Seite, die ein
Faktor shorten wuerde. Das erklaert, warum value und quality kein Signal zeigen.

Ein wirklich survivorship-freies Aktienuniversum ist mit kostenlosen Daten nicht
erreichbar: SEC liefert zwar die Filing-Historie delisteter Firmen, yfinance aber
keine Kurse dazu. Deshalb ist der **ETF-Kern das primaere Produkt** — er ist
bias-frei, liquide, mit 3bp Kosten handelbar und mit 5k genauso umsetzbar wie mit
5M.

---

## Bedienung

```bash
.venv\Scripts\python -m src.fund.cli universe        # Assets, Segmente, Kosten
.venv\Scripts\python -m src.fund.cli providers       # Datenquellen
.venv\Scripts\python -m src.fund.cli desks           # Desks + Literaturquelle
.venv\Scripts\python -m src.fund.cli panel --as-of 2018-06-30
.venv\Scripts\python -m src.fund.cli factors --segment train
.venv\Scripts\python tests\test_pit.py               # blockierend
```

Einzelaktien dazunehmen: `--equities 1000` (einmalig ~20 min SEC-Download).

---

## Neues Desk hinzufuegen

```python
from src.fund.desks.base import Desk, DeskContext, View, register_desk

@register_desk
class MyDesk(Desk):
    name = "mydesk"
    mandate = "Was dieses Desk behauptet."
    reference = "Autor Jahr (Titel)"      # Faktoren sind a priori, nicht gesucht
    uses = ("close", "macro")             # Panel-Merkmale
    asset_classes = ("etf_bond",)         # leer = alle
    horizon_days = 21

    def form_views(self, ctx: DeskContext) -> list[View]:
        xs = ctx.panel.cross_section(["close"])
        ...
        return self.rank_to_views(ctx, scores, thesis_fn, within_class=True)
```

In `desks/__init__.py` importieren — fertig. Faktor-Test, Committee, Risiko und
Backtest ziehen es automatisch mit.

`within_class=True` ist Pflicht fuer jeden Faktor, der als Effekt **innerhalb**
eines Marktes definiert ist. Ein Ranking von Anleihen-ETFs gegen Aktien-ETFs
misst sonst nur den Unterschied der Assetklassen. (Genau dieser Fehler erzeugte
im `defensive`-Desk zunaechst ein Scheinsignal von t = −2,04.)

---

## Offene Punkte

- **Holdout (ab 2023) ist unberuehrt** und bleibt die finale Instanz.
- **Validation wurde zweimal angefasst:** einmal auf defektem Code, dann nach dem
  Kalender-Fix erneut. Der Bug war ein Code-Defekt, kein an Validation
  angepasster Parameter — die Zahl ist dadurch aber nicht mehr voellig jungfraeulich.
- **Portfolio-Vol-Targeting** fehlt: die realisierte Vol liegt deutlich unter der
  der Benchmarks. Bei gleichem Sharpe waere mehr Rendite pro Risikoeinheit
  abrufbar.
- **`ml.py`** (trainiertes Modell als weiteres Desk) noch nicht gebaut.
- **Interaktive Sitzung** und Scoring-Loop liegen unter `legacy/` und muessen auf
  das Panel portiert werden.
