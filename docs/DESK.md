# Das Desk (`src/desk/`)

Ein Agententeam, das ein Buch fuehrt und ueber Jahre besser wird. Fuenf
Instanzen mit getrennten Mandaten, getrennten Schreibrechten und getrenntem
Takt.

Es ersetzt die bisherige Ausrichtung des Projekts: nicht mehr "findet ein
autonomer Agent robuste Muster oder ueberfittet er" als Fallstudie, sondern ein
dauerhaft laufender Betrieb, der Kapital verwaltet und sein eigenes Urteil
kalibriert.

---

## Die fuenf Instanzen

| Instanz | Takt | Aufgabe | darf schreiben |
|---|---|---|---|
| **Daten** | taeglich | Ingest, Qualitaet, Torwaechter | Befunde, Vorhersagen |
| **Analytik** | taeglich / woechentlich tief | Kosten, Attribution, Stress-Korrelation, Regime | Befunde, Ueberzeugungen, Vorhersagen |
| **Ausfuehrung** | taeglich | Handelstag, Guard, Orderliste | Signale, Marks, Orders |
| **Research** | woechentlich | Hypothesen, Kandidaten, Gate-Antraege | Hypothesen, Strategien (nur `proposed`) |
| **Eval** | woechentlich / monatlich | Vorhersagen aufloesen, Stufen und Kapital | Lebenszyklus, Kapital |

Die Rechtevergabe ist die eigentliche Architektur. Der wichtigste Eintrag:
**die Instanz, die neue Ideen erzeugt, darf keinen laufenden Parameter
aendern.** Ohne diese Trennung wird aus einem Agententeam eine
Ueberanpassungsmaschine, die ihre eigenen Ergebnisse nachtraeglich verbessert.

---

## Woran das System lernt — und woran nicht

Der Standardfehler auf einem gemessenen Sharpe liegt bei acht Wochen bei etwa
±2,5. Ein System, das aus einem Wochenergebnis Parameter ableitet, optimiert
Rauschen. Deshalb gibt es drei getrennte Lernkanaele, und nur der langsamste
haengt am PnL:

| Kanal | Takt | Signal-Rausch |
|---|---|---|
| Datenqualitaet | Tage | hoch — eine Luecke ist eine Luecke |
| Kostenmodell | Tage | hoch — jeder Spread ist ein Messpunkt |
| **Kalibrierung** | Wochen | mittel — Vorhersage gegen Ergebnis, viele n |
| Alpha | Jahre | niedrig — und wird entsprechend behandelt |

**Kalibrierung ist der Motor.** Jede Instanz gibt vor dem Ergebnis eine
falsifizierbare Vorhersage ab. Die Evalinstanz loest sie auf, wenn der Horizont
ablaeuft — endgueltig, ein zweites Aufloesen wirft. Ueber Monate entsteht eine
Trefferquote je Instanz, messbar lange bevor irgendeine Alpha-Aussage moeglich
ist. Eine Instanz, deren Trefferquote steigt, verbessert sich nachweisbar.

Ausgewiesen wird auch die **Ueberschaetzung**: Konfidenz minus Trefferquote.
Positiv heisst, die Instanz ist selbstsicherer als ihre Ergebnisse
rechtfertigen. Das ist der eigentliche Lernwert.

```
python -m src.desk.cli calibration
```

---

## Der Lebenszyklus ist die Kapitalsteuerung

```
proposed  ->  shadow  ->  probation  ->  core  ->  retired
   0 %         0 %          15 %         50 %       0 %
             60 Tage      90 Tage
```

Jede Stufe hat eine Mindestverweildauer UND eine Mindestleistung. Beides muss
erfuellt sein. Eine Strategie kann nicht durch gute Zahlen Zeit ueberspringen,
und nicht durch blosses Warten aufsteigen.

**Befoerderung `shadow -> probation`** verlangt 60 Tage, 60 bewertete Bars,
null Divergenzen, unveraenderten `spec_hash`, Netto-Sharpe > 0.

**Befoerderung `probation -> core`** verlangt zusaetzlich 150 Bars,
Netto-Sharpe ≥ 0,30, Kostenfaktor ≤ 1,30, Drawdown unter dem Doppelten der
eigenen Vola und einen positiven Buchbeitrag.

**Rueckstufung** ist automatisch und ohne Ermessen bei Divergenz,
Spec-Aenderung oder Drawdown ueber dem 2,5-fachen der eigenen Vola.
**Ausmusterung** ab dem 3,5-fachen.

Der Kontomodus (Paper oder echtes Geld) ist bewusst keine Eigenschaft der
Strategie, sondern des Kontos — sonst vermischen sich zwei Fragen, die nichts
miteinander zu tun haben.

---

## Was ueber Jahre akkumuliert

Nicht Parameter. Parameter sind billig und ueberanpassbar. Akkumuliert wird:

- **`strategies` / `lifecycle_events`** — der Lebenslauf jeder Strategie, mit
  Zeit als harter Zutat, append-only
- **`beliefs`** — was das Desk glaubt, wie sicher, auf welcher Evidenz, **bis
  wann**
- **`predictions`** — was behauptet wurde und ob es eingetreten ist
- **`hypotheses`** — offene Fragen und ausdruecklich widerlegte Sackgassen

Ein Belief hat ein Verfallsdatum. Ein Marktfakt von 2021 ist 2026 eine
Behauptung, kein Wissen. Ohne Verfall wird ein Erkenntnis-Ledger zum Friedhof
alter Gewissheiten, und das System wird mit der Zeit schlechter statt besser.
Strukturelle Ueberzeugungen (Plattformregeln, Methodik) verfallen nicht.

Beim Aufsetzen wurden 13 Ueberzeugungen und 7 widerlegte Hypothesen aus
`docs/LIVE.md` und `docs/FUND.md` uebernommen (`src/desk/migrate.py`). Die
widerlegten sind der wertvollere Teil: sie verhindern, dass die
Researchinstanz dieselbe Sackgasse ein zweites Mal als neue Idee vorschlaegt.

---

## Die Zielfunktion wurde gewechselt

Bisher wurde auf `P(Pass) − λ·P(Bust)` optimiert — die Wahrscheinlichkeit, eine
Prop-Challenge mit fester Frist zu bestehen. Fuer ein Buch, das ueber Jahre
laufen soll, ist das die falsche Groesse.

Die naheliegende Vermutung war, dass die Pass-Rate zu aggressiv hebelt.
Nachgemessen stimmt das nicht — beide Ziele landen bei nahezu derselben
Groesse. Der Unterschied steckt in der **Rangfolge zwischen Strategien**:

| Serie (gleicher Sharpe 0,8) | Pass-Rate-Fitness | Compounding-Wachstum |
|---|---|---|
| Vol 20 % | 0,3027 | 19,2 % p.a. |
| Vol 40 % | 0,3027 | 16,4 % p.a. |
| Vol 80 % | 0,2938 | 10,8 % p.a. |
| **Spanne** | **0,0090** | **8,4 Punkte** |

Die Pass-Rate ist naeherungsweise skaleninvariant: sie skaliert jede Serie auf
dieselbe Risikoform und ist danach blind gegenueber der Vola. Beim Aufzinsen
bleibt der Varianzdrag und frisst bei gleichem Sharpe ueber die Haelfte des
Wachstums. Ein Auswahlverfahren auf Pass-Rate-Basis waehlt zwischen diesen drei
Serien praktisch per Muenzwurf.

Die neue Zielfunktion (`src/desk/objective.py`):

```
zulaessig(s) := P(maxDD > dd_toleranz | Groesse s) <= p_max
scale*       =  groesste zulaessige Groesse
fitness      =  Median(Wachstum p.a.) bei scale*
```

Der Ruin steht als **harte Nebenbedingung**, nicht als Abzug. Der erste Entwurf
hatte ihn als Strafterm `− λ·P(Schaden)`, und das war falsch: bei moderater Vola
wird die Toleranz nie erreicht, die Strafe ist null, und das Median-Wachstum
steigt monoton bis zur Gittergrenze. Die Zielfunktion hatte gar kein inneres
Optimum. Der Fehler steht als widerlegte Hypothese im Ledger.

---

## Zwei Fehler, die beim ersten Lauf sichtbar wurden

**Der Lebenszyklus-Deckel war wirkungslos.** Er wurde zuerst vor dem Guard
angewendet — und der Guard skaliert ein kleineres Zielbuch einfach staerker
hoch. Gemessen: mit Deckel 15 % ergab sich Skalierung x2,34 statt x0,35, das
effektive Brutto war in beiden Faellen identisch 0,35. Die gesamte
Kapitalsteuerung hatte keine Wirkung. Der Deckel gehoert ans Ende, nach der
Skalierung auf den Risikoraum (`PropGuard.apply(..., risk_fraction=...)`).

**Ein kleines Budget braucht weniger, nicht kleinere Positionen.** Nach dem Fix
standen 30 Positionen zu je 8,50 USD im Buch — unter jeder Handelsschwelle. Die
Positionszahl folgt jetzt aus dem verfuegbaren Brutto und einer
Mindestposition von 1 % des Kontos (`GuardConfig.min_position`): bei 5 %
Brutto sind das 5 Positionen zu 50 USD. Beide Faelle sind als
Regressionstest festgehalten.

---

## Sprachmodell: erlaubt, aber eingegrenzt

| Instanz | LLM |
|---|---|
| research, analytics | **ja** |
| data, execution, evaluation | **nein — `llm.ask()` wirft** |

Die Ausfuehrungsinstanz muss deterministisch bleiben, sonst sind
Reproduzierbarkeit, Divergenz-Check und Attribution gleichzeitig hin — und zwar
unbemerkt, weil die Orderliste danach genauso plausibel aussieht. Die
Evalinstanz entscheidet ueber Kapital nach Regeln, die vorab feststehen; ein
Modell, das ueber Befoerderungen redet, weicht genau diese Vorab-Bindung auf.

Ohne Anbieter laeuft alles unveraendert weiter: die Researchinstanz zieht aus
`config/hypothesis_backlog.yaml`. Der Nutzen des Modells ist damit sauber
messbar — die Trefferquote seiner Vorschlaege am Gate gegen die des Backlogs.

Konfiguration ueber Umgebungsvariablen:

```
DESK_LLM_PROVIDER   none (Vorgabe) | deepseek | anthropic
DESK_LLM_MODEL      Modellname, sonst Provider-Vorgabe
DEEPSEEK_API_KEY    fuer deepseek
DESK_LLM_BUDGET_USD Monatsdeckel, Vorgabe 5.00
```

Der Deckel wird vor jedem Aufruf gegen die tatsaechlichen Kosten in `llm_calls`
geprueft. Ein System, das jahrelang laeuft, braucht eine Ausgabengrenze, die
nicht davon abhaengt, dass jemand hinschaut.

---

## Bedienung

```bash
python -m src.desk.cli status                  # Gesamtbild
python -m src.desk.cli cycle --kind daily      # Handelstag
python -m src.desk.cli cycle --kind weekly     # + Research, Befoerderungen
python -m src.desk.cli cycle --kind monthly    # + Ueberzeugungen altern
python -m src.desk.cli registry                # Strategien und Stufen
python -m src.desk.cli lifecycle crypto_tsmom  # Lebenslauf einer Strategie
python -m src.desk.cli beliefs                 # Erkenntnis-Ledger
python -m src.desk.cli predictions             # offen und aufgeloest
python -m src.desk.cli calibration             # Trefferquote je Instanz
python -m src.desk.cli hypotheses              # Backlog-Stand

python -m src.desk.migrate                     # Uebernahme (idempotent)
python tests\test_desk.py                      # blockierend
```

Einen Kandidaten durch das Aufnahmeprotokoll schicken:

```bash
python -m src.desk.cli submit --pod mein_pod \
  --begruendung "..." --referenz "Autor Jahr" \
  --bestanden a_priori eigene_quelle breite \
  --gescheitert netto_ueber_kosten
```

Jede Pruefung erhoeht den Trial-Zaehler — auch die abgelehnte. Die Latte fuer
alle folgenden Kandidaten steigt dadurch.

---

## Zustand beim Aufsetzen (27.07.2026)

| Strategie | Stufe | Kapital | Begruendung |
|---|---|---|---|
| `crypto_tsmom` | probation | 15 % | Gate dokumentiert bestanden, laeuft im Paper-Betrieb |
| `funding_carry` | proposed | 0 % | an Huerde 4 gescheitert (netto −0,25 nach Haltekosten) |
| `xs_momentum` | proposed | 0 % | an Huerde 4 gescheitert (netto −0,40) |

`crypto_tsmom` in `probation` statt `proposed` ist eine **einmalige
Uebernahmeentscheidung**, protokolliert mit `decided_by='migration'` in seinem
Lebenslauf. Nicht angerechnet wird die Live-Reproduzierbarkeit: der
Divergenz-Check laeuft ab Tag eins mit und stuft bei einem einzigen Befund
sofort zurueck.

---

## Offen

- **Swap auf Brutto oder Netto?** Entscheidet ueber jede marktneutrale Bauart
  und damit ueber die Haelfte des Hypothesen-Backlogs. Anfrage liegt fertig in
  `docs/breakout_support_anfrage.md`.
- **Automatisierungsgrad mit Breakout klaeren** — vor jedem echten Konto.
- Zwei bis drei weitere Pods aus anderen Praemienfamilien. Mit einem Pod ist
  das Buch kein Portfolio.
- Die Researchinstanz liefert Hypothesen, keinen Code. Die Umsetzung eines
  Kandidaten passiert weiterhin von Hand.
