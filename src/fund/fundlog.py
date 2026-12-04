"""Persistenz des Fund-Layers (db/fund.db).

Eigene DB, nicht runs.db: die Trial-Zaehlung dort ist Basis der Deflated-Sharpe-
Latte und darf nicht durch Fund-Sitzungen verwaessert werden.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from src.config import ROOT

FUND_DB = ROOT / "db" / "fund.db"
SCHEMA = Path(__file__).parent / "schema.sql"


def connect() -> sqlite3.Connection:
    FUND_DB.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(FUND_DB)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA.read_text(encoding="utf-8"))
    return conn


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def log_session(conn: sqlite3.Connection, proposal, universe: list[str]) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO sessions (session_id, created_at, as_of, timeframe,"
        " universe, manifest) VALUES (?,?,?,?,?,?)",
        (proposal.session_id, now(), proposal.as_of, proposal.timeframe,
         json.dumps(universe), json.dumps(proposal.manifest)))

    rows = []
    for call in proposal.calls:
        rows.extend(call.views)
    rows.extend(proposal.overlay)
    conn.executemany(
        "INSERT INTO views (session_id, as_of, desk, symbol, timeframe, kind,"
        " direction, conviction, horizon_bars, thesis, evidence, sources)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        [(proposal.session_id, proposal.as_of, v.desk, v.symbol, proposal.timeframe,
          v.kind, v.direction, v.conviction, v.horizon_bars, v.thesis,
          json.dumps(v.evidence, default=str), json.dumps(list(v.sources)))
         for v in rows])

    conn.execute("INSERT OR REPLACE INTO proposals (session_id, as_of, payload)"
                 " VALUES (?,?,?)",
                 (proposal.session_id, proposal.as_of,
                  json.dumps(proposal.to_dict(), default=str)))
    conn.commit()


def log_decision(conn: sqlite3.Connection, session_id: str, action: str,
                 operator: str, note: str, vetoed: list[str],
                 final_book: dict) -> int:
    cur = conn.execute(
        "INSERT INTO decisions (session_id, decided_at, action, operator, note,"
        " vetoed_desks, final_book) VALUES (?,?,?,?,?,?,?)",
        (session_id, now(), action, operator, note, json.dumps(vetoed),
         json.dumps(final_book, default=str)))
    conn.commit()
    return cur.lastrowid


def unscored_views(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT v.* FROM views v LEFT JOIN view_scores s ON v.view_id = s.view_id"
        " WHERE s.view_id IS NULL AND v.kind = 'directional'"
        " ORDER BY v.as_of").fetchall()


def log_scores(conn: sqlite3.Connection, scores: list[dict]) -> None:
    conn.executemany(
        "INSERT OR REPLACE INTO view_scores (view_id, scored_at, fwd_return,"
        " signed_ret, hit) VALUES (?,?,?,?,?)",
        [(s["view_id"], now(), s["fwd_return"], s["signed_ret"], s["hit"])
         for s in scores])
    conn.commit()


def save_weights(conn: sqlite3.Connection, stats: dict[str, dict]) -> None:
    ts = now()
    for desk, s in stats.items():
        conn.execute(
            "INSERT OR REPLACE INTO desk_weights (desk, weight, n_scored, hit_rate,"
            " avg_signed, info_ratio, updated_at) VALUES (?,?,?,?,?,?,?)",
            (desk, s["weight"], s["n_scored"], s.get("hit_rate"),
             s.get("avg_signed"), s.get("info_ratio"), ts))
        conn.execute(
            "INSERT INTO desk_weight_history (desk, weight, n_scored, updated_at)"
            " VALUES (?,?,?,?)", (desk, s["weight"], s["n_scored"], ts))
    conn.commit()


def load_weights(conn: sqlite3.Connection, default: float = 1.0) -> dict[str, float]:
    rows = conn.execute("SELECT desk, weight FROM desk_weights").fetchall()
    return {r["desk"]: r["weight"] for r in rows}


def recent_sessions(conn: sqlite3.Connection, limit: int = 10) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT s.session_id, s.as_of, s.timeframe,"
        " (SELECT COUNT(*) FROM views v WHERE v.session_id = s.session_id) AS n_views,"
        " (SELECT action FROM decisions d WHERE d.session_id = s.session_id"
        "  ORDER BY d.decision_id DESC LIMIT 1) AS action"
        " FROM sessions s ORDER BY s.created_at DESC LIMIT ?", (limit,)).fetchall()
