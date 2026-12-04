"""Researchinstanz — erzeugt Kandidaten, niemals Ergebnisse.

Sie darf Hypothesen anlegen und Strategien als `proposed` registrieren. Sie
darf keinen laufenden Parameter aendern und kein Kapital bewegen. Diese
Trennung ist die wichtigste im ganzen System: eine Instanz, die neue Ideen
erzeugt UND laufende Strategien nachjustiert, ist eine Ueberanpassungsmaschine
mit Protokoll.

## Was diese Instanz ehrlicherweise NICHT kann

Sie schreibt keinen Pod-Code. Was sie liefert, ist eine Hypothese mit
Falsifikationskriterium — die Umsetzung passiert ausserhalb, von Hand oder
spaeter von einem Coding-Agenten. Das ist keine Bequemlichkeit, sondern folgt
aus dem Aufnahmeprotokoll: ein Pod muss VOR dem ersten Lauf eine Begruendung
haben, und eine Maschine, die Code und Begruendung in einem Zug erzeugt,
liefert die Begruendung zwangslaeufig zum Ergebnis passend.

## Jeder Vorschlag kostet etwas

`gate.zaehle_trial()` wird bei JEDER Pruefung erhoeht — auch bei Ablehnung,
auch bei nie gehandelten Ideen. Die Zahl der Versuche ist die Basis der
Deflated-Sharpe-Latte fuer alle folgenden Kandidaten. Das System bestraft sein
eigenes Suchen, und genau deshalb ist eine Instanz, die unbegrenzt Ideen
produziert, kein Vorteil.

Daraus folgt die Deckelung auf wenige Hypothesen je Wochenzyklus. Nicht aus
Rechenzeit — aus Statistik.

## Die Rolle des Sprachmodells

Optional und ersetzbar. Ohne Anbieter zieht die Instanz aus
`config/hypothesis_backlog.yaml`, einem von Hand kuratierten Vorrat mit
Literaturquellen. Mit Anbieter kommt ein Vorschlag hinzu, der den aktuellen
Befundstand kennt. Beide Wege muenden in dieselbe Pruefung.

Der messbare Nutzen des Modells ist damit sauber definiert: die Trefferquote
seiner Vorschlaege am Gate, gegen die Trefferquote des Backlogs. Faellt sie
ab, ist das Modell teurer Zufall — und die Zahl dazu steht in `predictions`.
"""
from __future__ import annotations

import json
from pathlib import Path

import yaml

from src.config import ROOT
from src.desk import llm, settings, store
from src.desk.contracts import InstanceReport
from src.live import gate

INSTANCE = "research"
BACKLOG = ROOT / "config" / "hypothesis_backlog.yaml"

SYSTEM = """Du bist die Researchinstanz eines quantitativen Krypto-Desks.

Deine Aufgabe ist eine einzige falsifizierbare Hypothese — kein Code, keine
Strategieempfehlung, keine Marktmeinung.

Harte Anforderungen:
1. A PRIORI: die oekonomische Begruendung muss ohne Kenntnis des Ergebnisses
   gelten. Eine Begruendung, die erst nach einem Backtest Sinn ergibt, ist
   unbrauchbar.
2. EIGENE RENDITEQUELLE: nicht dieselbe Praemie wie ein bestehender Pod in
   anderer Verpackung.
3. FALSIFIZIERBAR: nenne die konkrete Zahl, bei der die Hypothese als
   widerlegt gilt.
4. KOSTENBEWUSST: die Plattform berechnet ~0,033 % pro Tag auf das
   BRUTTOEXPOSURE (~12 % p.a.). Marktneutrale Konstruktionen mit Brutto 2,0
   zahlen doppelt und sind damit fast immer tot. Beruecksichtige das.

Antworte ausschliesslich mit JSON:
{"question": "...", "rationale": "...", "testable": "...", "reference": "..."}

`reference` nennt eine reale, veroeffentlichte Arbeit. Wenn dir keine sicher
bekannt ist, schreibe "keine gesicherte Quelle" — eine erfundene Quelle ist
schlimmer als keine."""


def _backlog() -> list[dict]:
    if not BACKLOG.exists():
        return []
    with open(BACKLOG, encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    return list(data.get("hypothesen", []) or [])


def _normalise(q: str) -> str:
    return " ".join(str(q).lower().split())


def open_questions(conn) -> list[dict]:
    """Woran das Desk gerade haengt — der Rohstoff fuer neue Hypothesen."""
    out = []
    for f in store.findings(conn, days=14, severity="warn"):
        out.append({"quelle": f"befund/{f['instance']}", "text": f["kind"],
                    "detail": f["payload"][:300]})
    for b in store.beliefs(conn, status="expired"):
        out.append({"quelle": "belief/abgelaufen", "text": b["claim"],
                    "detail": f"Konfidenz war {b['confidence']}"})
    for b in store.beliefs(conn):
        if float(b["confidence"]) < 0.5:
            out.append({"quelle": "belief/unsicher", "text": b["claim"],
                        "detail": f"Konfidenz {b['confidence']}"})
    return out[:20]


def _context(conn) -> str:
    """Was das Modell wissen muss, um nicht Bekanntes zu wiederholen."""
    strat = store.strategies(conn)
    hyp = store.hypotheses(conn, status=None)
    refuted = [h for h in hyp if h["status"] == "refuted"]
    lines = ["## Bestehende Strategien"]
    for s in strat:
        lines.append(f"- {s['name']} [{s['stage']}]: {s['thesis'][:160]}")
    if not strat:
        lines.append("- (noch keine)")

    lines.append("\n## Bereits gestellte Fragen (nicht wiederholen)")
    for h in hyp[-25:]:
        lines.append(f"- [{h['status']}] {h['question'][:160]}")
    if not hyp:
        lines.append("- (noch keine)")

    if refuted:
        lines.append("\n## Ausdruecklich widerlegt")
        for h in refuted:
            lines.append(f"- {h['question'][:120]} -> {h['result_note'][:120]}")

    offen = open_questions(conn)
    if offen:
        lines.append("\n## Aktuelle offene Befunde")
        for o in offen[:10]:
            lines.append(f"- ({o['quelle']}) {o['text']}: {o['detail'][:160]}")
    return "\n".join(lines)


def propose_from_llm(conn) -> dict | None:
    """Ein Vorschlag vom Sprachmodell — oder `None`, wenn keins da ist."""
    cfg = settings.section("research")
    data = llm.ask_json(
        INSTANCE, "hypothese", SYSTEM,
        _context(conn) + "\n\nFormuliere GENAU EINE neue Hypothese.",
        conn=conn, temperature=float(cfg.get("llm_temperatur", 0.7)))
    if not isinstance(data, dict):
        return None
    need = ("question", "rationale", "testable")
    if not all(str(data.get(k, "")).strip() for k in need):
        return None
    return {"question": str(data["question"]).strip(),
            "rationale": str(data["rationale"]).strip(),
            "testable": str(data["testable"]).strip(),
            "reference": str(data.get("reference", "")).strip(),
            "origin": "llm"}


def run(conn, max_new: int | None = None, use_llm: bool = True) -> InstanceReport:
    rep = InstanceReport(INSTANCE)
    cfg = settings.section("research")
    limit = int(max_new if max_new is not None else cfg.get("max_neue_hypothesen", 3))

    bekannt = store.known_questions(conn)
    neu: list[dict] = []

    # --- 1. Sprachmodell, falls konfiguriert -------------------------------
    llm_cfg = llm.configured()
    rep.facts["llm"] = {"provider": llm_cfg["provider"], "aktiv": llm_cfg["aktiv"]}
    if use_llm and llm_cfg["aktiv"] and limit > 0:
        vorschlag = propose_from_llm(conn)
        if vorschlag and _normalise(vorschlag["question"]) not in bekannt:
            neu.append(vorschlag)
            bekannt.add(_normalise(vorschlag["question"]))
            rep.note(f"Sprachmodell ({llm_cfg['provider']}): 1 Vorschlag")
        elif vorschlag:
            rep.note("Sprachmodell: Vorschlag war ein Duplikat, verworfen")
        else:
            rep.note("Sprachmodell: kein verwertbarer Vorschlag")
    elif use_llm:
        rep.note("Sprachmodell: nicht konfiguriert — Backlog uebernimmt")

    # --- 2. Backlog auffuellen ---------------------------------------------
    for h in _backlog():
        if len(neu) >= limit:
            break
        if _normalise(h.get("question", "")) in bekannt:
            continue
        neu.append({"question": str(h["question"]).strip(),
                    "rationale": str(h.get("rationale", "")).strip(),
                    "testable": str(h.get("testable", "")).strip(),
                    "reference": str(h.get("reference", "")).strip(),
                    "origin": "backlog"})
        bekannt.add(_normalise(h["question"]))

    # --- 3. Eintragen ------------------------------------------------------
    ids = []
    for h in neu:
        hid = store.add_hypothesis(conn, h["question"], h["rationale"],
                                   h["testable"], h["reference"], h["origin"])
        ids.append(hid)
        rep.note(f"Hypothese #{hid} [{h['origin']}]: {h['question'][:110]}")

    offen = store.hypotheses(conn, status="open")
    rep.facts.update({"neu": len(neu), "ids": ids, "offen_gesamt": len(offen),
                      "quellen": {o: sum(1 for h in neu if h["origin"] == o)
                                  for o in {x["origin"] for x in neu}}})

    if not neu:
        rep.note("Keine neue Hypothese — Backlog erschoepft und kein "
                 "Sprachmodell. Das ist ein Zustand, kein Fehler.")

    # --- 4. Vorhersage ------------------------------------------------------
    if neu:
        pid = store.predict(
            conn, INSTANCE, "hypothesen",
            f"Mindestens eine der {len(neu)} neuen Hypothesen besteht in 90 "
            "Tagen das Aufnahmeprotokoll",
            "bestandene_hypothesen", ">=", 1, horizon_days=90, confidence=0.3,
            note=json.dumps(ids))
        rep.predictions.append(pid)
        rep.note(f"Vorhersage #{pid}: >= 1 von {len(neu)} besteht das Gate "
                 "(Konfidenz 30 % — die Basisrate in diesem Feld ist niedrig)")

    rep.summary = f"{len(neu)} neue Hypothesen, {len(offen)} offen gesamt"
    _persist(conn, rep)
    return rep


def submit(conn, pod: str, begruendung: str, referenz: str,
           bestanden: list[str], gescheitert: list[str],
           hyp_id: int | None = None) -> dict:
    """Einen Kandidaten durch das Aufnahmeprotokoll schicken.

    Das ist die einzige Stelle, an der eine Strategie den Zustand `proposed`
    verlassen kann — und sie erhoeht den Trial-Zaehler, egal wie es ausgeht.
    """
    antrag = gate.neuer_antrag(pod, begruendung, referenz)
    for h in antrag.huerden:
        if h.name in bestanden:
            h.bestanden = True
        elif h.name in gescheitert:
            h.bestanden = False
    res = gate.pruefe(antrag)

    if res["ergebnis"] == "BESTANDEN":
        row = store.get_strategy(conn, pod)
        if row and row["stage"] == "proposed":
            store.set_stage(conn, pod, "shadow",
                            f"Gate bestanden (Trial {res['trial_nr']})",
                            res, decided_by="research")
    if hyp_id:
        store.close_hypothesis(
            conn, hyp_id,
            "testing" if res["ergebnis"] == "BESTANDEN" else "refuted",
            f"Gate: {res['ergebnis']}", res["trial_nr"])

    store.add_finding(conn, INSTANCE, "gate_pruefung",
                      "info" if res["ergebnis"] == "BESTANDEN" else "warn",
                      **res)
    return res


def _persist(conn, rep: InstanceReport) -> None:
    for f in rep.findings:
        store.add_finding(conn, INSTANCE, f["kind"], f["severity"], **f["payload"])
