"""Kontrakte des Desks: Lebenszyklus, Befoerderungsregeln, Berichtsformat.

## Warum der Lebenszyklus der wichtigste Teil des Systems ist

Die teuerste Fehlentscheidung in diesem Feld ist nicht eine schlechte
Strategie — es ist eine gute Backtest-Zahl, die zu schnell Kapital bekommt.
Dagegen hilft kein besseres Modell, sondern eine Struktur, in der **Zeit eine
harte Zutat** ist:

    proposed  -> shadow -> probation -> core -> retired
       0 %        0 %        15 %       50 %     0 %

Jede Stufe hat eine Mindestverweildauer UND eine Mindestleistung. Beides muss
erfuellt sein. Eine Strategie kann nicht durch gute Zahlen Zeit ueberspringen,
und sie kann nicht durch blosses Warten aufsteigen.

Der Kontomodus (Paper oder echtes Geld) ist bewusst KEINE Eigenschaft der
Strategie, sondern des Kontos. Sonst vermischen sich zwei Fragen, die nichts
miteinander zu tun haben: *wieviel Vertrauen hat diese Strategie verdient* und
*handeln wir schon mit echtem Geld*.

## Rueckstufung ist automatisch, nicht diskretionaer

Drei Befunde stufen sofort zurueck, ohne Ermessen:

    Divergenz        die Live-Signale lassen sich nicht reproduzieren
    Spec-Aenderung   der Code hat sich unter der laufenden Kurve geaendert
    Drawdown         ueber dem Vielfachen der eigenen Vola

Der zweite ist der subtilste und der haeufigste: wer an einem Pod schraubt,
waehrend dessen Schattenkurve laeuft, hat keinen Track Record mehr, sondern
zwei halbe. Der `spec_hash` macht das nachweisbar.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Callable, Literal

Instance = Literal["data", "research", "analytics", "execution", "evaluation"]


# --------------------------------------------------------------------------
# Stufen
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Stage:
    name: str
    capital_pct: float          # Obergrenze des Anteils am Risikobudget
    min_days: int               # Mindestverweildauer vor jeder Befoerderung
    in_book: bool               # bekommt Budget im realen Buch
    shadow: bool                # laeuft als Schattenkurve auf vollem Notional
    description: str


LIFECYCLE: tuple[Stage, ...] = (
    Stage("proposed", 0.00, 0, False, False,
          "Antrag gestellt, Gate noch nicht bestanden. Existiert nur auf Papier."),
    Stage("shadow", 0.00, 60, False, True,
          "Schattenkurve laeuft auf vollem Notional, kein Budget. Hier wird "
          "gemessen, ob die Live-Signale ueberhaupt reproduzierbar sind."),
    Stage("probation", 0.15, 90, True, True,
          "Erste echte Buchbeteiligung, hart gedeckelt. Ein Fehler hier kostet "
          "15 % des Risikobudgets, nicht das Konto."),
    Stage("core", 0.50, 0, True, True,
          "Traegt das Buch. Erreichbar fruehestens nach 150 Tagen Historie."),
    Stage("retired", 0.00, 0, False, False,
          "Ausgemustert. Die Kurve bleibt im Ledger — ein Lebenslauf wird nicht "
          "geloescht, nur beendet."),
)

STAGES: dict[str, Stage] = {s.name: s for s in LIFECYCLE}
ORDER: list[str] = [s.name for s in LIFECYCLE if s.name != "retired"]

Lifecycle = Literal["proposed", "shadow", "probation", "core", "retired"]


def capital_for(stage: str) -> float:
    return STAGES.get(stage, STAGES["proposed"]).capital_pct


def next_stage(stage: str) -> str | None:
    if stage not in ORDER:
        return None
    i = ORDER.index(stage)
    return ORDER[i + 1] if i + 1 < len(ORDER) else None


def prev_stage(stage: str) -> str:
    if stage not in ORDER:
        return "retired"
    i = ORDER.index(stage)
    return ORDER[i - 1] if i > 0 else "proposed"


# --------------------------------------------------------------------------
# Evidenz und Regeln
# --------------------------------------------------------------------------

@dataclass
class Evidence:
    """Alles, was ueber eine Strategie messbar ist. Fuellt die Evalinstanz.

    Bewusst rohe Zahlen statt Urteile: die Regeln unten sind die einzige
    Stelle, an der aus Zahlen eine Entscheidung wird.
    """
    strategy: str
    stage: str = "proposed"
    days_in_stage: int = 0
    observations: int = 0            # bewertete Bars der Schattenkurve
    net_sharpe: float = 0.0          # annualisiert, nach allen Kosten
    dd_in_vols: float = 0.0          # Drawdown in Einheiten der eigenen Jahresvola
    divergences: int = 0             # nicht reproduzierbare Signale
    spec_changed: bool = False
    cost_factor: float = 1.0         # gemessene Kosten / Modellkosten
    book_contribution: float = 0.0   # Zielfunktion mit Pod minus ohne Pod
    gate_passed: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Rule:
    name: str
    text: str
    check: Callable[[Evidence], bool]

    def holds(self, ev: Evidence) -> bool:
        try:
            return bool(self.check(ev))
        except Exception:                                    # noqa: BLE001
            return False


# Befoerderung: ALLE Regeln der Stufe muessen halten.
PROMOTION: dict[str, tuple[Rule, ...]] = {
    "proposed": (
        Rule("gate", "Aufnahmeprotokoll (7 Huerden) bestanden",
             lambda e: e.gate_passed),
    ),
    "shadow": (
        Rule("verweildauer", "mindestens 60 Tage als Schattenkurve",
             lambda e: e.days_in_stage >= STAGES["shadow"].min_days),
        Rule("beobachtungen", "mindestens 60 bewertete Bars",
             lambda e: e.observations >= 60),
        Rule("reproduzierbar", "keine einzige Divergenz",
             lambda e: e.divergences == 0),
        Rule("eingefroren", "spec_hash unveraendert",
             lambda e: not e.spec_changed),
        Rule("nicht negativ", "Netto-Sharpe > 0",
             lambda e: e.net_sharpe > 0.0),
    ),
    "probation": (
        Rule("verweildauer", "mindestens 90 Tage im Buch",
             lambda e: e.days_in_stage >= STAGES["probation"].min_days),
        Rule("beobachtungen", "mindestens 150 bewertete Bars",
             lambda e: e.observations >= 150),
        Rule("reproduzierbar", "keine einzige Divergenz",
             lambda e: e.divergences == 0),
        Rule("eingefroren", "spec_hash unveraendert",
             lambda e: not e.spec_changed),
        Rule("ertrag", "Netto-Sharpe >= 0,30",
             lambda e: e.net_sharpe >= 0.30),
        Rule("kostenmodell", "gemessene Kosten hoechstens 30 % ueber Modell",
             lambda e: e.cost_factor <= 1.30),
        Rule("drawdown", "Drawdown unter dem Doppelten der eigenen Vola",
             lambda e: e.dd_in_vols <= 2.0),
        Rule("buchbeitrag", "Buch MIT dieser Strategie schlaegt Buch OHNE sie",
             lambda e: e.book_contribution > 0.0),
    ),
    "core": (),          # Endstufe — von hier geht es nur zurueck
}

# Rueckstufung: EINE zutreffende Regel genuegt.
DEMOTION: tuple[Rule, ...] = (
    Rule("divergenz", "Live-Signale nicht reproduzierbar",
         lambda e: e.divergences > 0),
    Rule("spec_geaendert", "Code unter laufender Kurve geaendert",
         lambda e: e.spec_changed),
    Rule("drawdown", "Drawdown ueber dem 2,5-fachen der eigenen Vola",
         lambda e: e.dd_in_vols > 2.5),
)

# Ausmusterung: sofort, ohne Zwischenstufe.
RETIREMENT: tuple[Rule, ...] = (
    Rule("ruin", "Drawdown ueber dem 3,5-fachen der eigenen Vola",
         lambda e: e.dd_in_vols > 3.5),
)


@dataclass
class Decision:
    strategy: str
    from_stage: str
    to_stage: str
    reason: str
    failed: list[str] = field(default_factory=list)
    passed: list[str] = field(default_factory=list)

    @property
    def moved(self) -> bool:
        return self.from_stage != self.to_stage


def decide(ev: Evidence) -> Decision:
    """Die einzige Stelle, an der aus Zahlen eine Stufenaenderung wird.

    Reihenfolge ist Absicht: erst Ausmusterung, dann Rueckstufung, dann
    Befoerderung. Ein Pod, der gerade die Drawdown-Grenze gerissen hat, wird
    nicht befoerdert, nur weil er die Verweildauer erfuellt.
    """
    stage = ev.stage
    if stage == "retired":
        return Decision(ev.strategy, stage, stage, "bereits ausgemustert")

    hit = [r for r in RETIREMENT if r.holds(ev)]
    if hit:
        return Decision(ev.strategy, stage, "retired",
                        "Ausmusterung: " + "; ".join(r.text for r in hit),
                        failed=[r.name for r in hit])

    hit = [r for r in DEMOTION if r.holds(ev)]
    if hit:
        back = prev_stage(stage)
        if back == stage:
            return Decision(ev.strategy, stage, stage,
                            "Befund liegt vor, aber unterste Stufe erreicht",
                            failed=[r.name for r in hit])
        return Decision(ev.strategy, stage, back,
                        "Rueckstufung: " + "; ".join(r.text for r in hit),
                        failed=[r.name for r in hit])

    rules = PROMOTION.get(stage, ())
    nxt = next_stage(stage)
    if not rules or nxt is None:
        return Decision(ev.strategy, stage, stage, "Endstufe")

    failed = [r for r in rules if not r.holds(ev)]
    if failed:
        return Decision(ev.strategy, stage, stage,
                        f"haelt {len(rules) - len(failed)}/{len(rules)} "
                        "Befoerderungsregeln",
                        failed=[r.name for r in failed],
                        passed=[r.name for r in rules if r not in failed])
    return Decision(ev.strategy, stage, nxt,
                    f"alle {len(rules)} Befoerderungsregeln erfuellt",
                    passed=[r.name for r in rules])


# --------------------------------------------------------------------------
# Berichtsformat
# --------------------------------------------------------------------------

@dataclass
class InstanceReport:
    """Was jede Instanz zurueckgibt. Einheitlich, damit der Orchestrator
    Vorbedingungen pruefen kann, ohne die Instanzen zu kennen."""
    instance: str
    ok: bool = True
    blocking: bool = False           # True = nachgelagerte Instanzen anhalten
    summary: str = ""
    facts: dict = field(default_factory=dict)
    findings: list[dict] = field(default_factory=list)
    predictions: list[int] = field(default_factory=list)
    lines: list[str] = field(default_factory=list)

    def note(self, line: str) -> None:
        self.lines.append(line)

    def finding(self, kind: str, severity: str = "info", **payload) -> None:
        self.findings.append({"kind": kind, "severity": severity,
                              "payload": payload})
        if severity == "block":
            self.ok = False

    def to_dict(self) -> dict:
        return {"instance": self.instance, "ok": self.ok,
                "blocking": self.blocking, "summary": self.summary,
                "facts": self.facts, "findings": self.findings,
                "predictions": self.predictions, "lines": self.lines}
