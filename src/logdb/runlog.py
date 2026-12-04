import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from src.config import DB_PATH

SCHEMA = Path(__file__).parent / "schema.sql"


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(SCHEMA.read_text(encoding="utf-8"))
    return conn


def total_trials(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM trials").fetchone()[0]


def log_run(conn: sqlite3.Connection, run: dict) -> None:
    cols = ", ".join(run.keys())
    placeholders = ", ".join("?" * len(run))
    conn.execute(f"INSERT INTO runs ({cols}) VALUES ({placeholders})",
                 list(run.values()))
    conn.commit()


def log_trials(conn: sqlite3.Connection, run_id: str, strategy_name: str,
               segment: str, trials: list[dict]) -> None:
    conn.executemany(
        "INSERT INTO trials (run_id, strategy_name, parameter_set, segment, "
        "sharpe, n_trades, total_return, max_drawdown) VALUES (?,?,?,?,?,?,?,?)",
        [(run_id, strategy_name, json.dumps(t["parameter_set"]), segment,
          t["sharpe"], t["n_trades"], t["total_return"], t["max_drawdown"])
         for t in trials])
    conn.commit()


def log_holdout_access(conn: sqlite3.Connection, run_id: str | None, reason: str) -> None:
    conn.execute(
        "INSERT INTO holdout_access (run_id, timestamp, reason) VALUES (?,?,?)",
        (run_id, datetime.now(timezone.utc).isoformat(), reason))
    conn.commit()
