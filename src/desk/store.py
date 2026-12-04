"""Zugriff auf das Desk-Gedaechtnis (db/desk.db).

Duenne Schicht ueber SQLite. Keine Logik ausser der, die die Append-only-
Zusagen des Schemas durchsetzt: eine aufgeloeste Vorhersage wird nicht noch
einmal aufgeloest, ein Belief wird nicht geaendert sondern abgeloest.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.config import ROOT
from src.desk.contracts import STAGES, Decision, Evidence, capital_for

DESK_DB = ROOT / "db" / "desk.db"
SCHEMA = Path(__file__).parent / "schema.sql"


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ts(value: str | datetime | None) -> str:
    if value is None:
        return now()
    return value if isinstance(value, str) else value.isoformat()


def connect(path: Path | None = None) -> sqlite3.Connection:
    db = Path(path) if path else DESK_DB
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA.read_text(encoding="utf-8"))
    return conn


# --------------------------------------------------------------------------
# Strategien
# --------------------------------------------------------------------------

def register_strategy(conn: sqlite3.Connection, name: str, spec_hash: str,
                      thesis: str = "", reference: str = "", kind: str = "pod",
                      asset_class: str = "", stage: str = "proposed") -> dict:
    """Aufnahme oder Wiedersehen.

    Wichtig: ein bereits registrierter Pod behaelt seine Stufe. Was hier
    passieren KANN, ist der Befund `spec_changed` — der Code hat sich geaendert,
    waehrend die Kurve lief. Das ist keine Nebensaechlichkeit: ab diesem Punkt
    ist die Schattenkurve kein Track Record mehr, sondern zwei halbe.
    """
    row = conn.execute("SELECT * FROM strategies WHERE name = ?", (name,)).fetchone()
    if row is None:
        conn.execute(
            "INSERT INTO strategies (name, kind, spec_hash, stage, created_at,"
            " stage_since, thesis, reference, asset_class, capital_pct)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (name, kind, spec_hash, stage, now(), now(), thesis, reference,
             asset_class, capital_for(stage)))
        conn.commit()
        log_lifecycle(conn, name, "-", stage, "aufgenommen", {}, "registry")
        return {"name": name, "stage": stage, "spec_changed": False, "new": True}

    changed = row["spec_hash"] != spec_hash
    if changed:
        conn.execute("UPDATE strategies SET spec_hash = ? WHERE name = ?",
                     (spec_hash, name))
        conn.commit()
        add_finding(conn, "evaluation", "spec_changed", "warn", strategy=name,
                    alt=row["spec_hash"][:12], neu=spec_hash[:12],
                    wirkung="Track Record ab hier unterbrochen")
    return {"name": name, "stage": row["stage"], "spec_changed": changed,
            "new": False}


def strategies(conn: sqlite3.Connection, stage: str | None = None,
               in_book: bool | None = None) -> list[sqlite3.Row]:
    rows = (conn.execute("SELECT * FROM strategies WHERE stage = ? ORDER BY name",
                         (stage,)).fetchall() if stage
            else conn.execute("SELECT * FROM strategies ORDER BY name").fetchall())
    if in_book is None:
        return rows
    return [r for r in rows if STAGES[r["stage"]].in_book is in_book]


def get_strategy(conn: sqlite3.Connection, name: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM strategies WHERE name = ?", (name,)).fetchone()


def days_in_stage(conn: sqlite3.Connection, name: str) -> int:
    row = get_strategy(conn, name)
    if row is None:
        return 0
    since = datetime.fromisoformat(row["stage_since"])
    if since.tzinfo is None:
        since = since.replace(tzinfo=timezone.utc)
    return max(0, (datetime.now(timezone.utc) - since).days)


def set_stage(conn: sqlite3.Connection, name: str, stage: str, reason: str,
              evidence: dict | None = None, decided_by: str = "evaluation") -> None:
    row = get_strategy(conn, name)
    old = row["stage"] if row else "-"
    conn.execute(
        "UPDATE strategies SET stage = ?, stage_since = ?, capital_pct = ?,"
        " retired_reason = ? WHERE name = ?",
        (stage, now(), capital_for(stage),
         reason if stage == "retired" else "", name))
    conn.commit()
    log_lifecycle(conn, name, old, stage, reason, evidence or {}, decided_by)


def apply_decision(conn: sqlite3.Connection, d: Decision,
                   ev: Evidence | None = None) -> bool:
    if not d.moved:
        return False
    set_stage(conn, d.strategy, d.to_stage, d.reason,
              ev.to_dict() if ev else {})
    return True


def log_lifecycle(conn: sqlite3.Connection, strategy: str, frm: str, to: str,
                  reason: str, evidence: dict, decided_by: str) -> None:
    conn.execute(
        "INSERT INTO lifecycle_events (ts, strategy, from_stage, to_stage,"
        " reason, evidence, decided_by) VALUES (?,?,?,?,?,?,?)",
        (now(), strategy, frm, to, reason, json.dumps(evidence, default=str),
         decided_by))
    conn.commit()


def lifecycle_of(conn: sqlite3.Connection, strategy: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM lifecycle_events WHERE strategy = ? ORDER BY event_id",
        (strategy,)).fetchall()


# --------------------------------------------------------------------------
# Vorhersagen
# --------------------------------------------------------------------------

def predict(conn: sqlite3.Connection, instance: str, subject: str, claim: str,
            metric: str, operator: str, threshold: float, horizon_days: int,
            confidence: float = 0.5, note: str = "") -> int:
    """Eine falsifizierbare Behauptung festschreiben.

    Der Wert steckt im Zeitpunkt: sie wird VOR dem Ergebnis geschrieben. Eine
    nachtraeglich formulierte Vorhersage ist eine Erzaehlung.
    """
    if operator not in (">", ">=", "<", "<=", "=="):
        raise ValueError(f"unbekannter Operator: {operator}")
    resolve_after = (datetime.now(timezone.utc)
                     + timedelta(days=int(horizon_days))).isoformat()
    cur = conn.execute(
        "INSERT INTO predictions (ts, instance, subject, claim, metric,"
        " operator, threshold, horizon_days, resolve_after, confidence, note)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (now(), instance, subject, claim, metric, operator, float(threshold),
         int(horizon_days), resolve_after, float(confidence), note))
    conn.commit()
    return int(cur.lastrowid)


def due_predictions(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM predictions WHERE resolved_at IS NULL"
        " AND resolve_after <= ? ORDER BY pred_id", (now(),)).fetchall()


def open_predictions(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM predictions WHERE resolved_at IS NULL"
        " ORDER BY resolve_after").fetchall()


def _compare(actual: float, operator: str, threshold: float) -> bool:
    return {">": actual > threshold, ">=": actual >= threshold,
            "<": actual < threshold, "<=": actual <= threshold,
            "==": abs(actual - threshold) < 1e-9}[operator]


def resolve_prediction(conn: sqlite3.Connection, pred_id: int,
                       actual: float | None, note: str = "") -> str:
    """Aufloesen. Ein zweites Mal aufloesen ist ein Fehler, kein Update."""
    row = conn.execute("SELECT * FROM predictions WHERE pred_id = ?",
                       (pred_id,)).fetchone()
    if row is None:
        raise ValueError(f"Vorhersage {pred_id} existiert nicht")
    if row["resolved_at"]:
        raise ValueError(
            f"Vorhersage {pred_id} ist bereits als '{row['outcome']}' "
            "aufgeloest. Aufloesungen sind endgueltig.")
    if actual is None:
        outcome = "unresolvable"
    else:
        outcome = "hit" if _compare(float(actual), row["operator"],
                                    row["threshold"]) else "miss"
    conn.execute(
        "UPDATE predictions SET resolved_at = ?, outcome = ?, actual = ?,"
        " note = ? WHERE pred_id = ?",
        (now(), outcome, actual, note or row["note"], pred_id))
    conn.commit()
    return outcome


def calibration(conn: sqlite3.Connection, instance: str | None = None,
                days: int | None = None) -> dict:
    """Trefferquote je Instanz — die Groesse, an der Selbstverbesserung
    ueberhaupt ablesbar ist.

    `unresolvable` zaehlt NICHT als Treffer und nicht als Fehlschlag, wird aber
    ausgewiesen: eine Instanz, die vorwiegend unpruefbare Vorhersagen macht,
    hat ein anderes Problem als eine, die falsch liegt.
    """
    q = ("SELECT instance, outcome, confidence FROM predictions"
         " WHERE resolved_at IS NOT NULL")
    args: list = []
    if instance:
        q += " AND instance = ?"
        args.append(instance)
    if days:
        q += " AND resolved_at >= ?"
        args.append((datetime.now(timezone.utc)
                     - timedelta(days=days)).isoformat())
    rows = conn.execute(q, args).fetchall()

    out: dict[str, dict] = {}
    for r in rows:
        d = out.setdefault(r["instance"], {"hit": 0, "miss": 0,
                                           "unresolvable": 0, "conf_sum": 0.0})
        d[r["outcome"]] = d.get(r["outcome"], 0) + 1
        if r["outcome"] in ("hit", "miss"):
            d["conf_sum"] += float(r["confidence"] or 0.0)
    for name, d in out.items():
        n = d["hit"] + d["miss"]
        d["n"] = n
        d["trefferquote"] = round(d["hit"] / n, 4) if n else None
        # Ueberzeugung minus Trefferquote: positiv = zu selbstsicher.
        d["ueberzeugung"] = round(d["conf_sum"] / n, 4) if n else None
        d["ueberschaetzung"] = (round(d["ueberzeugung"] - d["trefferquote"], 4)
                                if n else None)
        d.pop("conf_sum", None)
    return out


# --------------------------------------------------------------------------
# Ueberzeugungen
# --------------------------------------------------------------------------

def add_belief(conn: sqlite3.Connection, domain: str, claim: str,
               confidence: float, evidence: dict | None = None,
               source: str = "", ttl_days: int | None = 365,
               supersedes: int | None = None) -> int:
    """Neue Ueberzeugung. `ttl_days=None` heisst strukturell — etwas, das sich
    nur mit der Plattform aendert, nicht mit dem Markt."""
    expires = ((datetime.now(timezone.utc)
                + timedelta(days=ttl_days)).isoformat() if ttl_days else None)
    cur = conn.execute(
        "INSERT INTO beliefs (ts, domain, claim, confidence, evidence, source,"
        " expires_at) VALUES (?,?,?,?,?,?,?)",
        (now(), domain, claim, float(confidence),
         json.dumps(evidence or {}, default=str), source, expires))
    new_id = int(cur.lastrowid)
    if supersedes:
        conn.execute(
            "UPDATE beliefs SET status = 'superseded', superseded_by = ?"
            " WHERE belief_id = ?", (new_id, supersedes))
    conn.commit()
    return new_id


def beliefs(conn: sqlite3.Connection, domain: str | None = None,
            status: str = "active") -> list[sqlite3.Row]:
    q = "SELECT * FROM beliefs WHERE 1=1"
    args: list = []
    if status:
        q += " AND status = ?"
        args.append(status)
    if domain:
        q += " AND domain = ?"
        args.append(domain)
    return conn.execute(q + " ORDER BY domain, belief_id", args).fetchall()


def expire_beliefs(conn: sqlite3.Connection) -> int:
    """Abgelaufene Ueberzeugungen stilllegen. Laeuft in jedem Monatszyklus.

    Sie werden nicht geloescht — eine abgelaufene Ueberzeugung ist ein
    Kandidat fuer eine Nachpruefung, kein Muell.
    """
    cur = conn.execute(
        "UPDATE beliefs SET status = 'expired' WHERE status = 'active'"
        " AND expires_at IS NOT NULL AND expires_at <= ?", (now(),))
    conn.commit()
    return cur.rowcount


def refute_belief(conn: sqlite3.Connection, belief_id: int, note: str) -> None:
    """Widerlegen statt loeschen. Eine widerlegte Ueberzeugung ist der
    wertvollste Eintrag im Ledger — sie verhindert einen Rueckfall."""
    row = conn.execute("SELECT evidence FROM beliefs WHERE belief_id = ?",
                       (belief_id,)).fetchone()
    if row is None:
        raise ValueError(f"Belief {belief_id} existiert nicht")
    try:
        ev = json.loads(row["evidence"] or "{}")
    except json.JSONDecodeError:
        ev = {}
    ev["widerlegt"] = {"grund": note, "am": now()}
    conn.execute(
        "UPDATE beliefs SET status = 'refuted', evidence = ? WHERE belief_id = ?",
        (json.dumps(ev, default=str), belief_id))
    conn.commit()


# --------------------------------------------------------------------------
# Hypothesen
# --------------------------------------------------------------------------

def add_hypothesis(conn: sqlite3.Connection, question: str, rationale: str,
                   testable: str, reference: str = "",
                   origin: str = "backlog") -> int:
    cur = conn.execute(
        "INSERT INTO hypotheses (ts, question, rationale, testable, reference,"
        " origin) VALUES (?,?,?,?,?,?)",
        (now(), question, rationale, testable, reference, origin))
    conn.commit()
    return int(cur.lastrowid)


def hypotheses(conn: sqlite3.Connection, status: str | None = "open"
               ) -> list[sqlite3.Row]:
    if status:
        return conn.execute(
            "SELECT * FROM hypotheses WHERE status = ? ORDER BY hyp_id",
            (status,)).fetchall()
    return conn.execute("SELECT * FROM hypotheses ORDER BY hyp_id").fetchall()


def close_hypothesis(conn: sqlite3.Connection, hyp_id: int, status: str,
                     note: str, trial_nr: int | None = None) -> None:
    conn.execute(
        "UPDATE hypotheses SET status = ?, result_note = ?, trial_nr = ?"
        " WHERE hyp_id = ?", (status, note, trial_nr, hyp_id))
    conn.commit()


def known_questions(conn: sqlite3.Connection) -> set[str]:
    """Normalisierte Fragen aller Hypothesen — verhindert, dass dieselbe
    Sackgasse ein zweites Mal als neue Idee auftaucht."""
    return {" ".join(r["question"].lower().split())
            for r in conn.execute("SELECT question FROM hypotheses")}


# --------------------------------------------------------------------------
# Befunde, Laeufe, LLM
# --------------------------------------------------------------------------

def add_finding(conn: sqlite3.Connection, instance: str, kind: str,
                severity: str = "info", dedupe_hours: int = 24,
                **payload) -> int:
    """Befund protokollieren, identische Wiederholungen unterdruecken.

    Ohne die Unterdrueckung schreibt jeder Lauf denselben Befund erneut — nach
    einem Monat taeglicher Laeufe stehen dreissig identische Warnungen in der
    Liste und die eine neue geht darin unter. Verglichen wird der volle
    Payload: aendert sich der Befund inhaltlich, ist er ein neuer.

    `dedupe_hours=0` schaltet die Unterdrueckung ab.
    """
    body = json.dumps(payload, default=str)
    if dedupe_hours > 0:
        cutoff = (datetime.now(timezone.utc)
                  - timedelta(hours=dedupe_hours)).isoformat()
        row = conn.execute(
            "SELECT finding_id FROM findings WHERE instance = ? AND kind = ?"
            " AND payload = ? AND ts >= ? ORDER BY finding_id DESC LIMIT 1",
            (instance, kind, body, cutoff)).fetchone()
        if row:
            return int(row["finding_id"])
    cur = conn.execute(
        "INSERT INTO findings (ts, instance, kind, severity, payload)"
        " VALUES (?,?,?,?,?)", (now(), instance, kind, severity, body))
    conn.commit()
    return int(cur.lastrowid)


def findings(conn: sqlite3.Connection, days: int = 7,
             severity: str | None = None) -> list[sqlite3.Row]:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    q = "SELECT * FROM findings WHERE ts >= ?"
    args: list = [cutoff]
    if severity:
        q += " AND severity = ?"
        args.append(severity)
    return conn.execute(q + " ORDER BY finding_id DESC", args).fetchall()


def log_cycle(conn: sqlite3.Connection, kind: str, status: str,
              instances: dict, note: str = "") -> int:
    cur = conn.execute(
        "INSERT INTO cycle_runs (ts, kind, status, instances, note)"
        " VALUES (?,?,?,?,?)",
        (now(), kind, status, json.dumps(instances, default=str), note))
    conn.commit()
    return int(cur.lastrowid)


def last_cycle(conn: sqlite3.Connection, kind: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM cycle_runs WHERE kind = ? ORDER BY run_id DESC LIMIT 1",
        (kind,)).fetchone()


def log_llm(conn: sqlite3.Connection, provider: str, model: str, role: str,
            purpose: str, prompt_hash: str, in_tokens: int = 0,
            out_tokens: int = 0, cost_usd: float = 0.0, ok: bool = True,
            error: str = "") -> None:
    conn.execute(
        "INSERT INTO llm_calls (ts, provider, model, role, purpose,"
        " prompt_hash, in_tokens, out_tokens, cost_usd, ok, error)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (now(), provider, model, role, purpose, prompt_hash, int(in_tokens),
         int(out_tokens), float(cost_usd), 1 if ok else 0, error))
    conn.commit()


def llm_spend(conn: sqlite3.Connection, days: int = 30) -> dict:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    row = conn.execute(
        "SELECT COUNT(*) n, COALESCE(SUM(cost_usd),0) usd,"
        " COALESCE(SUM(in_tokens+out_tokens),0) tok,"
        " COALESCE(SUM(ok),0) ok FROM llm_calls WHERE ts >= ?",
        (cutoff,)).fetchone()
    return {"aufrufe": row["n"], "kosten_usd": round(row["usd"], 4),
            "tokens": row["tok"], "erfolgreich": row["ok"], "tage": days}
