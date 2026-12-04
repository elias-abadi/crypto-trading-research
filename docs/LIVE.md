# Live-Instanz (`src/live/`)

Ein Agententeam, das ein Buch fuehrt statt Signale zu suchen. Assetklassen-
agnostisch gebaut, zuerst auf ein Breakout-Krypto-Prop-Konto gerichtet.

---

## Warum ueberhaupt umgebaut wurde

Das Screening (`docs/DATA.md`, ~140 Signale) ist an der Ertragsgrenze. Was
haelt, ist Zeitreihen-Momentum — bestaetigt im Holdout mit Sharpe 0,84. Der
zweite Fund desselben Laufs ist aber der wichtigere:

| | Sharpe |
|---|---|
| Multi-Asset TSMOM allein | 0,93 |
| Krypto TSMOM allein | 0,85 |
| **Kombination, Korrelation −0,29** | **1,49** |
| dieselbe Kombination mit dem OI-Reversal | 0,04 |

Der Systemeffekt ist real, aber er multipliziert nur Bausteine, die einzeln
funktionieren. Daraus folgt der Aufbau: nicht eine Strategie, sondern ein
Portfolio unabhaengig validierter Pods mit einem Allokator darueber.

---

## Zwei Schleifen, die sich nicht anfassen

```
Handelsschleife (taeglich, deterministisch, kein LLM)
    Data Ops  ->  Pods (eingefroren)  ->  Allocator  ->  Guard  ->  Ledger

Lernschleife (woechentlich, LLM)
    Post-Mortem  ->  Research-Ledger  ->  Gate  ->  (evtl. neuer Pod)
```

Die Lernschleife darf **keinen** Live-Parameter aendern. Jeder Vorschlag
erhoeht den Trial-Zaehler und damit die Deflated-Sharpe-Latte fuer alle
folgenden Pods — das System bestraft sein eigenes Suchen.

Grund fuer die Trennung ist der Feedback-Takt. Lernbar in acht Wochen sind
Slippage, Backtest-Live-Divergenz, Datenlecks, Umschlag, Limitverstoesse.
**Nicht** lernbar: ob ein Pod Alpha hat. Bei acht Wochen liegt der
Standardfehler auf dem gemessenen Sharpe bei ±2,5.

---

## Bausteine

| Modul | Aufgabe |
|---|---|
| `ledger.py` | Paper-Konto, Schatten-Sub-Ledger je Pod, Hash-Kette |
| `pods/base.py` | Pod-Vertrag: Brutto 1,0, marktneutral optional, `spec_hash` |
| `guard.py` | Prop-Schranken, Groesse aus dem Restraum, Kill-Switch |
| `passrate.py` | Zielfunktion `P(Pass) − λ·P(Bust)` per Block-Bootstrap |
| `allocator.py` | *offen* — Risikobudget aus Live-Kurven |
| `instance.py` | *offen* — der Takt |
| `postmortem.py`, `gate.py` | *offen* — Lernschleife |

### Schatten-Ledger

Jeder Pod laeuft immer auf vollem Notional, auch bei 0 % Allokation. Sonst hat
der Allokator keine Daten ueber das, was er nicht handelt, und ein
abgeschalteter Pod kann nie wieder aufwachen. Das reale Buch ist die gewichtete
Summe — die Nettung dort spart echten Umschlag und echte Kosten.

### Entscheidung vor Ergebnis

`record_signal()` verlangt `effective_from > as_of` und wirft sonst. Gewichte
werden gehasht; `verify()` rechnet die Kette nach. Ohne diese Disziplin ist ein
Live-Test wertlos — dasselbe Prinzip wie `knowledge_date`, nur in Echtzeit.

### Groesse aus dem Restraum

Ein Prop-Konto hat eine **absorbierende Schranke**. Das ist kein Risiko im
Varianz-Sinn, sondern ein Ruin-Problem, also gilt

    Risikobudget = f(Abstand zur Schranke)

Der Guard skaliert so, dass ein 2,5-Sigma-Tag in den Tagesraum und ein
2,5-Sigma-Pfad ueber 10 Tage in den DD-Raum passt. Unter 15 % Restraum: flat.

---

## Zielfunktion: Pass-Rate statt Sharpe

Sharpe ist eine Verteilungsstatistik und braucht Jahre. Die Pass-Rate ist eine
**Pfadstatistik** und laesst sich aus derselben kurzen Historie per
stationaerem Block-Bootstrap (Politis/Romano 1994) schaetzen. Die Unsicherheit
ueber den Drift bleibt dabei voll erhalten — was der Bootstrap liefert, ist die
Pfadverteilung bei gegebener Renditeverteilung, also genau die Groesse, die
ueber eine absorbierende Schranke entscheidet.

P(Pass) ist in der Positionsgroesse unimodal: zu klein erreicht das Target nie,
zu gross reisst die Grenze. `optimal_scale()` sucht den Scheitelpunkt.

### Kalibrierung gegen Breakout 5k Step 1

Target 5 %, Max-DD 6 %, Daily-Loss 4 %, Horizont 60 Tage, 20.000 Pfade.
Aus den dokumentierten Momenten des Holdout-Laufs simuliert, **normalverteilt
— also eine Obergrenze**, weil Fat Tails und Vola-Cluster fehlen.

| Kandidat | Sharpe | opt. Groesse | Pass | Bust | Fitness |
|---|---|---|---|---|---|
| Multi-Asset TSMOM | 0,83 | ×2,3 | 46,8 % | 26,7 % | +0,200 |
| Krypto TSMOM | 0,74 | ×0,3 | 35,9 % | 18,9 % | +0,170 |
| Kombination 94/6 | 1,43 | ×4,0* | 52,4 % | 18,9 % | +0,336 |
| Hypothese XS-Perps marktneutral | 1,13 | ×1,1 | 47,3 % | 20,9 % | +0,264 |

\* am Rand des Suchgitters — der wahre Scheitelpunkt liegt hoeher.

**Das Ergebnis widerlegt eine naheliegende Intuition.** Eine Strategie mit
CAGR 5,4 % gegen ein Profit-Target von 5 % sieht chancenlos aus. Sie ist es
nicht: bei nur 6,3 % Jahresvola laesst sich das Buch 2,3-fach hebeln, bevor die
DD-Schranke bindet. Fuer ein Prop-Konto zaehlt nicht die Rendite, sondern
**Sharpe bei moeglichst wenig Vola** — niedrige Vola ist Hebel-Spielraum.

Praktische Einschraenkung, die davon unberuehrt bleibt: auf einem
Krypto-Prop-Konto sind ETFs nicht handelbar. Der Multi-Asset-Pod ist damit dort
kein Kandidat — aus Instrumentengruenden, nicht aus statistischen.

Dass alle vier Kandidaten in einem Band von 36–52 % landen, sagt das Zweite:
in diesem Bereich bindet das **Regelwerk** staerker als die Strategie.

---

## Pod-Kandidaten fuer Krypto-Prop

Auswahlkriterium ist nicht Rendite, sondern Breite × Frequenz — daran haengt
sowohl die Messgeschwindigkeit als auch der erreichbare Sharpe:

    SR p.a. ≈ IC × sqrt(Breite × Rebalances p.a.)

| Pod | Renditequelle | Breite | Takt |
|---|---|---|---|
| XS-Momentum/Reversal Perps | Querschnitts-Anomalie, marktneutral | ~250 | 1d |
| Funding-Carry (Perp-Spot-Basis) | Risikopraemie | ~250 | 1d |
| OFI aus `bookDepth` | Liquiditaetspraemie | 250 × 96 Bars | 4h |
| Krypto-TSMOM | Konvexitaet, Krisen-Alpha | 30 | 1w |

Marktneutralitaet ist bei Krypto Pflicht: rund 70 % der Querschnittsvarianz ist
der gemeinsame BTC-Faktor. Wer den stehen laesst, misst Beta und reisst bei
jedem Crash die DD-Grenze.

---

## Tests

```bash
.venv\Scripts\python tests\test_live.py        # blockierend
```

Geprueft wird, was den Live-Test wertlos machen wuerde: kein Signal wirkt auf
seiner eigenen Bar, Entscheidungen sind unveraenderlich, der Guard laesst kein
Buch durch, das ein 2,5-Sigma-Tag ueber die Tagesgrenze traegt, und die
Blockziehung erhaelt die Vola-Cluster (nachgewiesen an der Autokorrelation der
absoluten Renditen — iid zerstoert sie).

---

---

## Erste echte Messung: TRAIN, 277 Perps, 2019-09 bis 2024-06

Universum a priori nach Kontogroesse gewaehlt: 5k bei 2x Hebel auf ~50
Positionen sind 200 USD je Position; in einem Perp mit 1 Mio USD Tagesumsatz
ist das 0,02 %. Der Filter kommt aus der Handelbarkeit, nicht aus dem Ergebnis.

| Pod | Sharpe brutto | Umschlag/Tag | netto @6bp | netto @15bp |
|---|---|---|---|---|
| `funding_carry` | **0,57** | 11,8 % | 0,41 | 0,18 |
| `xs_momentum` | 0,28 | 9,9 % | 0,17 | 0,01 |

Break-even bei ~20 bp einseitig. Binance Taker liegt bei 5 bp.

**Breite wirkt, wie die Theorie sagt.** Beim Sprung von 110 auf 277 Symbole
stieg `funding_carry` von 0,42 auf 0,57 — `xs_momentum` blieb bei 0,28.

**Stabilitaet ist das Problem.** Jahresweiser Brutto-Sharpe:

| | 2020 | 2021 | 2022 | 2023 | 2024 |
|---|---|---|---|---|---|
| `xs_momentum` | +0,29 | +0,71 | +0,16 | **−0,77** | +0,77 |
| `funding_carry` | +0,42 | +1,95 | +0,34 | **−0,91** | −0,39 |

Die Vollstichproben-Korrelation von 0,03 verdeckt, dass **beide im selben Jahr
scheitern**. Unkorreliert im Mittel heisst nicht unabhaengig im Stress — genau
der Fehler, den ein Buch aus zwei Pods nicht verzeiht.

### Der Allocator ist durchgefallen

Vorab festgelegtes Kriterium war: schlaegt Risk Parity die naive
Gleichgewichtung nicht deutlich, ist Schicht 2 Overfitting und bleibt statisch.

| Methode | CAGR | Vol | Sharpe | maxDD |
|---|---|---|---|---|
| risk_parity | −1,0 % | 1,4 % | **−0,74** | −4,9 % |
| equal_weight | −0,1 % | 1,8 % | −0,03 | −4,8 % |

Risk Parity ist schlechter als gleichgewichten. Ergebnis: **statisch bleibt
statisch**, bis mehr Pods da sind.

### Was die Steuerung kostet

| Konstruktion | Buch brutto | Buch netto |
|---|---|---|
| statisch 50/50, keine Steuerung | 0,57 | 0,12 |
| voller Lauf (Allocator + Guard) | 0,48 | −0,03 |

Die Maschinerie kostet rund 0,1 Sharpe. Ein Schwellwert statt taeglicher
Neuskalierung bringt 0,48 -> 0,50, also nichts Messbares. Der Verlust steckt im
Zusammenspiel von `min_scale`-Flatdays und Allocator, nicht in der
Skalierungsfrequenz.

### Dritter Pod: `crypto_tsmom`

Uebernommen aus `src/fund/desks/tsmom.py` — im Projekt validiert (Krypto-
Holdout Sharpe 0,85 bei +34,3 % CAGR, waehrend BTC 39 % verlor). Horizonte und
Schwelle unveraendert, deshalb kein neuer Trial fuer das Signal. Neu ist nur
die Ex-ante-Vola-Gewichtung je Instrument, ohne die der Pod bei gemischten
Perps eine reine Altcoin-Wette waere (Moskowitz/Ooi/Pedersen 2012).

| Pod | brutto | netto @6bp | netto @15bp | Umschlag/Tag |
|---|---|---|---|---|
| `crypto_tsmom` | **0,82** | 0,80 | **0,76** | 6,7 % |
| `funding_carry` | 0,57 | 0,41 | 0,18 | 11,8 % |
| `xs_momentum` | 0,28 | 0,17 | 0,01 | 9,9 % |

Der niedrige Umschlag ist der halbe Grund fuer den Abstand: 6,7 % gegen 11,8 %
bedeutet, dass `crypto_tsmom` seine Kosten kaum spuert.

### Die Regime-Luecke schliesst sich nicht

| | 2020 | 2021 | 2022 | 2023 | 2024 |
|---|---|---|---|---|---|
| `crypto_tsmom` | +0,87 | +1,92 | +0,76 | **−0,47** | **−0,55** |
| `funding_carry` | +0,42 | +1,95 | +0,34 | **−0,91** | −0,39 |
| `xs_momentum` | +0,29 | +0,71 | +0,16 | **−0,77** | +0,77 |

Alle drei verlieren 2023. Die Vollstichproben-Korrelationen (−0,08 bis +0,08)
sagen das Gegenteil und sind an dieser Stelle wertlos. Im Verlustjahr steigt
die Korrelation zwischen `crypto_tsmom` und `xs_momentum` von 0,08 auf **0,36**.

### Der Portfolio-Gedanke traegt noch nicht

| Satz | Buch brutto | Buch netto | Pass | Bust | Fitness |
|---|---|---|---|---|---|
| tsmom allein | **1,04** | **0,98** | 25,3 % | 8,8 % | +0,165 |
| tsmom + carry | 0,77 | 0,61 | 36,4 % | 23,0 % | +0,134 |
| alle drei | 0,89 | 0,68 | 35,8 % | 20,1 % | +0,157 |

Der einzelne Pod schlaegt das Portfolio. Gleichgewichtung ueber ungleiche Pods
verduennt — und Risk Parity, das genau dieses Problem loesen sollte, ist am
eigenen Kriterium gescheitert (siehe oben). Die Fitness-Unterschiede liegen im
Bootstrap-Rauschen und taugen nicht als Entscheidungsgrundlage.

**Das ist die ehrliche Lage: ein guter Pod mit zwei schwachen daneben ist kein
System, sondern ein guter Pod mit Reibung.** Die These "Portfolio schlaegt
Einzelstrategie" ist auf diesen Daten NICHT belegt. Sie bleibt begruendet — der
Holdout-Lauf zeigte sie mit zwei Bausteinen, die einzeln funktionierten (0,93 /
0,85 -> 1,49) — aber sie braucht Bausteine vergleichbarer Guete.

### Die Haltekosten kippen den ganzen Bauplan

Breakout berechnet neben der Kommission (0,04 % je Seite) einen **Overnight-
Swap von 0,033 % pro Tag auf offene Positionen** — rund **12 % p.a. auf das
Bruttoexposure**, alle vier Stunden anteilig abgebucht. Das war bis dahin nicht
im Modell und aendert das Ergebnis vollstaendig:

| Pod | brutto p.a. | Umschlag | **Haltekosten** | netto p.a. | Sharpe netto |
|---|---|---|---|---|---|
| `crypto_tsmom` | +60,9 % | 1,3 % | 9,5 % | **+50,1 %** | **0,74** |
| `funding_carry` | +9,5 % | 2,6 % | 10,9 % | **−4,0 %** | **−0,25** |
| `xs_momentum` | +5,0 % | 2,2 % | 10,7 % | **−7,9 %** | **−0,40** |

Die Haltekosten sind groesser als die gesamte Bruttorendite beider
marktneutraler Pods.

Das ist strukturell, nicht zufaellig. Eine Haltekostengebuehr auf das Brutto
bestraft marktneutrale Konstruktionen **doppelt**: sie brauchen Brutto 2,0 fuer
Netto 0 und zahlen damit zweimal Finanzierung fuer dieselbe Positionsgroesse.
Querschnittspraemien in Krypto liegen bei 5-15 % brutto — unter einer
12-%-Huerde sind sie auf dieser Plattform per Konstruktion nicht handelbar.

**Offene Frage an den Support, die alles entscheidet:** wird der Swap auf das
BRUTTO oder auf das NETTO berechnet? Bei Netting waere ein marktneutrales Buch
fast gebuehrenfrei und die obige Tabelle hinfaellig. Solange das nicht geklaert
ist, gilt die konservative Lesart.

### Ein stiller Bug, gefunden beim ersten Live-Lauf

Der erste Tageslauf schlug genau eine Position vor: **USDCUSDT mit 14,8 %**.
Ein Stablecoin-Paar mit 0,81 % Jahresvola gegen ~80 % im Rest des Universums —
die 1/Vola-Gewichtung gab ihm das Hundertfache an Gewicht.

Zwei Riegel, weil der Fehler still ist: ein Vola-Filter im Universum
(`perpdata.load(min_annual_vol=0.20)`) und eine Untergrenze in der Gewichtung
des Pods. Keine Namensliste — Namen aendern sich, Peggings nicht.

Der Stablecoin war ein **Bremsklotz, kein Treiber**: ohne ihn steigt
`crypto_tsmom` von 0,82 auf 0,90 brutto. Das Ergebnis war also nicht sein Werk.
Gefunden hat ihn erst der Live-Lauf, nicht der Replay — im Backtest ging er in
277 Symbolen unter, in der Orderliste stand er allein.

### Die Kontogroesse begrenzt das Buch — und dreht das Ergebnis

Der erste Tageslauf schlug 145 Positionen vor. Auf 5k bei typischer
Guard-Skalierung sind das Positionen von 1 bis 20 USD — nicht handelbar, und im
Backtest ein Buch, das es nie gab. Der Guard kappt jetzt auf **30 Positionen**
(bei Brutto 0,3-1,0 rund 50-170 USD je Position) und erhaelt dabei das Brutto.

Mit dieser realistischen Grenze kehrt sich die vorherige Aussage um:

| Satz | Buch brutto | Buch netto | Pass | Bust | Fitness |
|---|---|---|---|---|---|
| tsmom allein | 1,04 | 0,97 | 22,0 % | 5,9 % | +0,161 |
| tsmom + carry | 1,14 | 0,87 | 32,6 % | 14,3 % | +0,184 |
| **alle drei** | 1,23 | 0,92 | **33,9 %** | 14,6 % | **+0,192** |

**Das Portfolio schlaegt den Einzelpod.** Die gegenteilige Aussage weiter oben
war ein Artefakt eines 145-Positionen-Buches, das auf diesem Konto nicht
existieren kann.

### Warum — gemessen, nicht behauptet

Wie koennen Pods mit negativem Einzel-Sharpe (−0,25 und −0,40) das Buch
verbessern? Weil unter einer Gebuehr auf das **Brutto** die Nettung im Buch ein
echter Ertrag ist. Zwei Pods, die im selben Symbol gegenlaeufig stehen, zahlen
zusammen nur auf die Differenz Finanzierung; einzeln gehalten zahlen sie
zweimal.

| Satz | Brutto Buch | budgetgewichtete Summe | Nettungsquote |
|---|---|---|---|
| tsmom allein | 0,018 | 0,018 | 100 % |
| alle drei | 0,081 | 0,104 | **79,6 %** |

**Rund 20 % des Exposures nettet sich weg — und damit 20 % der
Finanzierungskosten.** Das ist ein zweiter, von der Korrelation unabhaengiger
Grund fuer das Portfolio, und er existiert nur unter dieser Gebuehrenordnung.

### Fazit

Pass-Rate 34 % heisst: zwei von drei Challenges scheitern. Paper ja, echtes
Geld nein.

Das ist kein Fehlschlag der Architektur, sondern ihre erste erfolgreiche
Anwendung: sie hat in Stunden geklaert, was ein Screening-Loop in Wochen nicht
geklaert haette — und zwar mit Begruendung statt mit "hat nicht funktioniert".

---

## Widerlegte eigene Hypothesen

Wird hier gefuehrt, weil ein Protokoll, das nur Erfolge kennt, dieselben
Sackgassen mehrfach testet.

1. **Multi-Asset TSMOM sei chancenlos gegen ein 5 %-Target.** Falsch: bei
   6,3 % Vola ist 2,3x Hebel moeglich, Pass-Rate 46,8 %.
2. **Partielle Anpassung senkt Umschlag ohne Signalverlust** (Gaerleanu/
   Pedersen). Falsch: der BRUTTO-Sharpe faellt mit der Verlangsamung
   (0,31 -> −0,63). Die Signale sind kurzlebig, nicht langsam zerfallend.
3. **`dd_kill` als absoluter Prozentwert.** Spezifikationsfehler: 15 % DD auf
   einer Schattenkurve mit 20 % Jahresvola ist ein normales Quartal.
4. **Taegliche Guard-Neuskalierung koste 0,2 Sharpe.** Falsch zugerechnet: die
   Verbesserung im Abschalt-Test kam daher, dass die Variante den Guard
   insgesamt grosszuegiger stellte (`sigma_day` 2,5 -> 0,5), nicht vom
   Umschlag. Zwei Aenderungen als eine gelesen.
5. **Order-Flow-Imbalance sei der naechste Kandidat.** Schlecht recherchiert:
   `imbalance_3pct` ist in Commit `a4cda39` bereits an der Periodenstabilitaet
   gescheitert (2 von 6 Halbjahren drehen das Vorzeichen, darunter das
   juengste), und ausgefuehrter Taker-Fluss steckt in den 39 gescheiterten
   Mikrostruktur-Signalen.
6. **`crypto_tsmom` schliesse die 2023-Luecke.** Falsch: er ist 2023 ebenfalls
   negativ. Das Buch wurde besser, weil ein STARKER Pod dazukam, nicht wegen
   Gegenlaeufigkeit.

---

---

## Bedienung Live

```bash
.venv\Scripts\python -m src.live.instance --account 5000 --pods crypto_tsmom
.venv\Scripts\python -m src.live.perpdata --start 2019-01-01   # Erstaufbau
```

Ein Lauf = ein Handelstag: Daten fortschreiben, gestrige Positionen bewerten,
Pods rechnen (Signal gilt ab morgen), Guard skaliert, Orderliste nach
`runs/live/orders_JJJJMMTT.json`. **Es wird nichts gehandelt** — die
Ausfuehrung bleibt beim Menschen, bis die Automatisierungsfrage geklaert ist.

`perpdata.update()` schreibt nur fehlende Bars nach und laedt zwei Tage
Ueberlappung mit; ein Ausfall von einer Woche schliesst sich von selbst.

### Der Divergenz-Check

Nach jedem Lauf werden die Signale der letzten 30 Tage mit der **heutigen**
Datenlage nachgerechnet. Weicht eines ab, gibt es drei moegliche Ursachen —
Lookahead, Datenrevision, Zustandsleck — und jede entwertet die Live-Zahlen.

Wichtig ist das Zeitfenster: eine sofortige Neuberechnung des heutigen Signals
findet davon nichts, sie prueft nur Determinismus. Der Befund entsteht erst,
wenn zwischen Aufzeichnung und Nachrechnung Daten dazugekommen sind.

---

## Offen

- `postmortem.py`, `gate.py` (Lernschleife — in Woche 1 gibt es nichts zu lernen)
- **Swap auf Brutto oder Netto?** Entscheidet ueber jede marktneutrale Bauart
- Zwei bis drei weitere Pods aus anderen Praemienfamilien — mit zwei Pods, die
  im selben Jahr scheitern, traegt kein Buch
- `xs_momentum` neu konstruieren oder fallen lassen
- Pass-Rate auf der echten Multi-Asset-Serie statt auf kalibrierten Momenten
- Automatisierungsgrad mit dem Breakout-Support klaeren — **vor** Phase B
