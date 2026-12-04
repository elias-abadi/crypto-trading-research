"""Das Desk — ein Agententeam, das ein Buch fuehrt und ueber Jahre besser wird.

Fuenf Instanzen mit getrennten Mandaten, getrennten Schreibrechten und
getrenntem Takt. Keine Instanz darf, was eine andere darf; genau daran haengt,
dass das System sich verbessern kann statt sich selbst zu bestaetigen.

    Dateninstanz      taeglich     Rohdaten -> gepruefter Datenstand
    Analytikinstanz   taeglich     Datenstand + Buch -> Befunde
    Ausfuehrungsinst. taeglich     Strategien + Kapital -> Orderliste
    Researchinstanz   woechentlich Befunde + offene Fragen -> Kandidaten
    Evalinstanz       woechentl.+  Vorhersagen -> Aufloesung -> Befoerderung

## Was hier NICHT passiert: am PnL lernen

Der Standardfehler auf einem gemessenen Sharpe liegt bei acht Wochen bei etwa
+-2,5. Ein System, das aus einem Wochenergebnis Parameter ableitet, optimiert
Rauschen. Deshalb gibt es hier drei getrennte Lernkanaele, und nur der
langsamste haengt am PnL:

    Kanal            Takt        Signal-Rausch
    Datenqualitaet   Tage        hoch    — eine Luecke ist eine Luecke
    Kostenmodell     Tage        hoch    — jeder Spread ist ein Messpunkt
    Kalibrierung     Wochen      mittel  — Vorhersage vs. Ergebnis, viele n
    Alpha            Jahre       niedrig — und wird entsprechend behandelt

**Kalibrierung ist der Motor.** Jede Instanz muss vor dem Ergebnis eine
falsifizierbare Vorhersage abgeben (`predictions`). Die Evalinstanz loest sie
auf, wenn der Horizont ablaeuft. Ueber Monate entsteht daraus eine Trefferquote
je Instanz — messbar lange bevor irgendeine Aussage ueber Alpha moeglich ist.
Eine Instanz, deren Trefferquote steigt, verbessert sich nachweisbar. Das ist
die einzige Form von Selbstverbesserung, die in diesem Feld ehrlich zu haben
ist.

## Was ueber Jahre akkumuliert

Nicht Parameter — Parameter sind billig und ueberanpassbar. Akkumuliert wird:

    strategies    Lebenslauf jeder Strategie, mit Zeit als harter Zutat
    beliefs       was wir glauben, wie sicher, auf welcher Evidenz, bis wann
    predictions   was wir behauptet haben, und ob es eingetreten ist

Ein Belief hat ein Verfallsdatum. Ein Markt-Fakt von 2021 ist 2026 eine
Behauptung, kein Wissen. Ohne Verfall wird ein Erkenntnis-Ledger zum Friedhof
alter Gewissheiten, und das System wird mit der Zeit schlechter statt besser.

## Der Lifecycle ist die Kapitalsteuerung

    proposed -> shadow -> paper -> live_small -> live -> retired

Jede Stufe hat eine Mindestverweildauer UND eine Mindestleistung. Kapital
haengt am Zustand, nicht an einer Meinung. Ein Pod mit gutem Backtest bekommt
kein Geld — er bekommt eine Schattenkurve und Zeit. Rueckstufung passiert
automatisch bei Divergenz, Spec-Aenderung oder Drawdown ueber Toleranz.

## LLM-Grenze

Die Ausfuehrungsinstanz ist LLM-frei und bleibt es. Ein Sprachmodell im
Handelsloop zerstoert Determinismus, Reproduzierbarkeit und den
Divergenz-Check — also genau die drei Eigenschaften, die einen Live-Test
ueberhaupt aussagekraeftig machen.

Research und Analytik duerfen ein LLM benutzen (`llm.py`, Provider
austauschbar). Ihre Ausgabe ist ein VORSCHLAG, der durch dasselbe Gate muss wie
jeder andere. Ein LLM kann hier nichts kaputt machen, was das Protokoll nicht
abfaengt — es kann nur die Trefferquote der Vorschlaege erhoehen. Das ist der
Punkt, an dem es sich lohnt.
"""
from src.desk.contracts import (
    LIFECYCLE,
    STAGES,
    Decision,
    Evidence,
    InstanceReport,
    capital_for,
    decide,
    next_stage,
)
from src.desk.store import connect

__all__ = [
    "LIFECYCLE", "STAGES", "Decision", "Evidence", "InstanceReport",
    "capital_for", "connect", "decide", "next_stage",
]
