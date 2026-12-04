"""Evalinstanz — loest Vorhersagen auf und bewegt Kapital.

Die einzige Instanz, die den Lebenszyklus aendern darf. Sie tut das nach den
Regeln in `contracts.py`, nicht nach Ermessen, und sie benutzt kein
Sprachmodell. Beides hat denselben Grund: die Entscheidung, wer Kapital
bekommt, muss VOR dem Ergebnis feststehen. Regeln, die vorab im Code stehen,
erfuellen das; eine nachtraegliche Beurteilung nicht, egal wie gut sie
begruendet ist.

## Die zwei Aufgaben

**Vorhersagen aufloesen.** Jede faellige Behauptung wird gemessen und als
`hit`, `miss` oder `unresolvable` geschlossen. Endgueltig — ein zweites
Aufloesen wirft. Daraus entsteht ueber Monate die Trefferquote je Instanz, und
das ist die einzige Groesse in diesem System, an der sich Verbesserung in
Wochen statt Jahren ablesen laesst.

Die dritte Kategorie ist absichtlich sichtbar: eine Instanz, die vorwiegend
unpruefbare Vorhersagen produziert, hat ein anderes Problem als eine, die
falsch liegt — und man wuerde es nicht bemerken, wenn `unresolvable` still
unter den Tisch fiele.

**Stufen entscheiden.** Evidenz sammeln, Regeln anwenden, Ergebnis
protokollieren. Wenn eine Strategie aufsteigt, steigt ihr Kapitalanteil
automatisch mit — das Budget haengt am Zustand, nicht an einer Meinung.

## Was diese Instanz ueber Alpha sagen darf: nichts

Bei acht Wochen Historie liegt der Standardfehler auf einem gemessenen Sharpe
bei etwa +-2,5. Deshalb steht in den Befoerderungsregeln fuer die erste Stufe
nur `Sharpe > 0` — das ist keine Ertragsaussage, sondern ein Ausschluss des
offensichtlich Kaputten. Die ertragsrelevante Huerde (`>= 0,30`) steht erst
dort, wo 150 Beobachtungen verlangt werden, und auch die ist schwach. Wer hier
schaerfere Schwellen einzieht, misst Rauschen praeziser.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from src.desk import objective, settings, store
from src.desk.contracts import STAGES, Evidence, InstanceReport, decide
from src.live import ledger, perpdata

INSTANCE = "evaluation"


# --------------------------------------------------------------------------
# Messgroessen fuer die Aufloesung von Vorhersagen
# --------------------------------------------------------------------------

def _m_abdeckung(conn, conn_live, subject: str) -> float | None:
    h = perpdata.health()
    return h["aktuell"] / h["symbole"] if h["symbole"] else None


def _m_kostenfaktor(conn, conn_live, subject: str) -> float | None:
    st = ledger.quote_stats(conn_live, days=30)
    return float(st["faktor"]) if st.get("faktor") else None


def _m_net_sharpe(conn, conn_live, subject: str) -> float | None:
    return sharpe(ledger.curve(conn_live, subject))


def _m_bestandene_hypothesen(conn, conn_live, subject: str) -> float | None:
    """Wieviele der in `note` genannten Hypothesen das Gate bestanden haben."""
    return None          # wird in resolve_due() mit Zugriff auf die Zeile gefuellt


METRICS = {
    "abdeckung": _m_abdeckung,
    "kostenfaktor": _m_kostenfaktor,
    "net_sharpe": _m_net_sharpe,
    "sharpe": _m_net_sharpe,
    "bestandene_hypothesen": _m_bestandene_hypothesen,
}


def sharpe(curve: pd.Series, periods: int = 365) -> float | None:
    s = curve.dropna()
    if len(s) < 20 or not s.std():
        return None
    return float(s.mean() / s.std() * np.sqrt(periods))


def drawdown_in_vols(curve: pd.Series) -> float:
    """Maximaler Drawdown in Einheiten der eigenen Jahresvola.

    Ein absoluter Prozentwert waere ein Spezifikationsfehler: 15 % Drawdown auf
    einer Schattenkurve mit 20 % Jahresvola ist ein normales Quartal, auf einer
    mit 5 % ein Alarm. Derselbe Fehler steht bereits einmal in der Liste
    widerlegter eigener Annahmen.
    """
    s = curve.dropna()
    if len(s) < 20:
        return 0.0
    vol = float(s.std() * np.sqrt(365))
    if vol <= 0:
        return 0.0
    eq = (1 + s).cumprod()
    dd = float((eq / eq.cummax() - 1).min())
    return abs(dd) / vol


# --------------------------------------------------------------------------
# Evidenz
# --------------------------------------------------------------------------

def _divergences_for(conn_live, pod: str, since: str) -> int:
    rows = conn_live.execute(
        "SELECT payload FROM events WHERE kind = 'gap' AND ts >= ?",
        (since,)).fetchall()
    n = 0
    for r in rows:
        try:
            payload = json.loads(r["payload"] or "{}")
        except json.JSONDecodeError:
            continue
        n += sum(1 for a in payload.get("abweichend", [])
                 if a.get("pod") == pod)
    return n


def _spec_changed_since(conn, pod: str, since: str) -> bool:
    rows = conn.execute(
        "SELECT payload FROM findings WHERE kind = 'spec_changed' AND ts >= ?",
        (since,)).fetchall()
    for r in rows:
        try:
            if json.loads(r["payload"] or "{}").get("strategy") == pod:
                return True
        except json.JSONDecodeError:
            continue
    return False


def book_contribution(conn_live, pod: str, cfg=None) -> float:
    """Zielfunktion des Buches mit dem Pod minus ohne ihn.

    Naeherung auf Schattenkurven: das reale Buch nettet Positionen zwischen
    Pods weg, die Schattenkurven tun das nicht. Die Naeherung unterschaetzt den
    Beitrag daher systematisch — unter einer Gebuehr auf das Bruttoexposure ist
    die Nettung ein echter Ertrag. Als Befoerderungshuerde ist das die sichere
    Richtung: sie laesst niemanden faelschlich durch.
    """
    curves = ledger.curves(conn_live).drop(columns=[ledger.BOOK], errors="ignore")
    if pod not in curves.columns or curves.shape[1] < 2:
        return 0.0
    mit = curves.mean(axis=1).dropna()
    ohne = curves.drop(columns=[pod]).mean(axis=1).dropna()
    if len(mit) < 40 or len(ohne) < 40:
        return 0.0
    res = objective.book_contribution(mit, ohne, cfg or settings.objective())
    return float(res["beitrag"])


def gather_evidence(conn, conn_live, name: str, cfg=None) -> Evidence:
    row = store.get_strategy(conn, name)
    if row is None:
        return Evidence(name)

    curve = ledger.curve(conn_live, name)
    since = row["stage_since"]
    stage = row["stage"]

    ev = Evidence(
        strategy=name,
        stage=stage,
        days_in_stage=store.days_in_stage(conn, name),
        observations=int(curve.dropna().shape[0]),
        net_sharpe=sharpe(curve) or 0.0,
        dd_in_vols=drawdown_in_vols(curve),
        divergences=_divergences_for(conn_live, name, since),
        spec_changed=_spec_changed_since(conn, name, since),
        gate_passed=stage != "proposed",
    )

    st = ledger.quote_stats(conn_live, days=30)
    ev.cost_factor = float(st["faktor"]) if st.get("faktor") else 1.0

    # Teuer — nur rechnen, wenn die Huerde ueberhaupt zur Stufe gehoert.
    if stage == "probation":
        ev.book_contribution = book_contribution(conn_live, name, cfg)
    return ev


# --------------------------------------------------------------------------
# Lauf
# --------------------------------------------------------------------------

def resolve_due(conn, conn_live) -> list[dict]:
    out = []
    for row in store.due_predictions(conn):
        metric = row["metric"]
        fn = METRICS.get(metric)
        actual = None

        if metric == "bestandene_hypothesen":
            try:
                ids = json.loads(row["note"] or "[]")
            except json.JSONDecodeError:
                ids = []
            if ids:
                marks = ",".join("?" * len(ids))
                n = conn.execute(
                    f"SELECT COUNT(*) c FROM hypotheses WHERE hyp_id IN ({marks})"
                    " AND status IN ('testing','confirmed')", ids).fetchone()["c"]
                actual = float(n)
        elif fn is not None:
            try:
                actual = fn(conn, conn_live, row["subject"])
            except Exception:                                # noqa: BLE001
                actual = None

        outcome = store.resolve_prediction(conn, row["pred_id"], actual)
        out.append({"pred_id": row["pred_id"], "instance": row["instance"],
                    "claim": row["claim"], "outcome": outcome,
                    "actual": actual, "schwelle": row["threshold"]})
    return out


def run(conn, promote: bool = True) -> InstanceReport:
    rep = InstanceReport(INSTANCE)
    conn_live = ledger.connect()
    cfg = settings.objective()

    try:
        # --- 1. Vorhersagen aufloesen ---------------------------------------
        aufgeloest = resolve_due(conn, conn_live)
        rep.facts["aufgeloest"] = aufgeloest
        for a in aufgeloest:
            wert = f"{a['actual']:.4f}" if a["actual"] is not None else "n/a"
            rep.note(f"Vorhersage #{a['pred_id']} [{a['instance']}]: "
                     f"{a['outcome'].upper()} (gemessen {wert}, "
                     f"Schwelle {a['schwelle']:.4f})")
        if not aufgeloest:
            rep.note("Keine faelligen Vorhersagen.")

        # --- 2. Kalibrierung ------------------------------------------------
        fenster = int(settings.section("eval").get("kalibrierung_fenster_tage", 180))
        kal = store.calibration(conn, days=fenster)
        rep.facts["kalibrierung"] = kal
        min_n = int(settings.section("eval").get("min_vorhersagen_fuer_urteil", 20))
        for inst, d in sorted(kal.items()):
            if d["n"] == 0:
                continue
            urteil = ("" if d["n"] >= min_n
                      else f"  (noch kein Urteil, {d['n']}/{min_n})")
            rep.note(f"Kalibrierung {inst}: {d['trefferquote']:.0%} bei "
                     f"{d['n']} Vorhersagen, Ueberschaetzung "
                     f"{d['ueberschaetzung']:+.2f}{urteil}")
            if d["n"] >= min_n and (d["ueberschaetzung"] or 0) > 0.20:
                rep.finding("ueberschaetzung", "warn", instanz=inst, **d)

        # --- 3. Lebenszyklus ------------------------------------------------
        entscheidungen = []
        for row in store.strategies(conn):
            if row["stage"] == "retired":
                continue
            ev = gather_evidence(conn, conn_live, row["name"], cfg)
            d = decide(ev)
            entscheidungen.append({
                "strategie": d.strategy, "von": d.from_stage, "nach": d.to_stage,
                "grund": d.reason, "offen": d.failed,
                "evidenz": {"tage": ev.days_in_stage, "bars": ev.observations,
                            "sharpe": round(ev.net_sharpe, 3),
                            "dd_vols": round(ev.dd_in_vols, 2),
                            "divergenzen": ev.divergences,
                            "kostenfaktor": round(ev.cost_factor, 3),
                            "buchbeitrag": round(ev.book_contribution, 4)}})
            if d.moved and promote:
                store.apply_decision(conn, d, ev)
                rep.note(f"{d.strategy}: {d.from_stage} -> {d.to_stage} "
                         f"({d.reason}); Kapital jetzt "
                         f"{STAGES[d.to_stage].capital_pct:.0%}")
            elif d.moved:
                rep.note(f"{d.strategy}: WUERDE {d.from_stage} -> {d.to_stage} "
                         f"({d.reason}) — nur Vorschau")
            else:
                rep.note(f"{d.strategy} bleibt {d.from_stage}: {d.reason}"
                         + (f" [offen: {', '.join(d.failed)}]" if d.failed else ""))
        rep.facts["entscheidungen"] = entscheidungen

        # --- 4. Ueberzeugungen altern lassen --------------------------------
        n = store.expire_beliefs(conn)
        rep.facts["beliefs_abgelaufen"] = n
        if n:
            rep.note(f"{n} Ueberzeugungen abgelaufen — Kandidaten fuer eine "
                     "Nachpruefung durch die Researchinstanz")

        bewegt = sum(1 for e in entscheidungen if e["von"] != e["nach"])
        rep.summary = (f"{len(aufgeloest)} Vorhersagen aufgeloest, "
                       f"{bewegt} Stufenwechsel, {len(entscheidungen)} "
                       "Strategien geprueft")
        _persist(conn, rep)
        return rep
    finally:
        conn_live.close()


def _persist(conn, rep: InstanceReport) -> None:
    for f in rep.findings:
        store.add_finding(conn, INSTANCE, f["kind"], f["severity"], **f["payload"])
