"""Paper-Ledger mit Schatten-Konten je Pod.

## Warum Schatten-Konten

Jeder Pod laeuft IMMER auf vollem Notional in einem eigenen Konto — auch wenn
der Allocator ihm 0 % gibt. Zwei Gruende:

1. Der Allocator braucht Daten ueber das, was er gerade nicht handelt. Ohne
   Schattenkurve kann ein abgeschalteter Pod nie wieder aufwachen.
2. Attribution. Im realen Buch netten sich Positionen verschiedener Pods weg;
   wer hinterher wissen will, welcher Pod verdient hat, braucht die ungenettete
   Kurve.

Das reale Buch ist die mit dem Risikobudget gewichtete Summe der Pod-Gewichte.
Die Nettung dort ist ein echter Vorteil der Instanz: zwei Pods, die gegenlaeufig
im selben Symbol stehen, erzeugen im Buch keinen Umschlag und keine Kosten.

## Entscheidung vor Ergebnis

`record_signal()` schreibt Gewichte fuer `as_of` und setzt `effective_from` auf
die naechste Bar. Gehandelt wird nie auf der Bar, aus der das Signal stammt.
Der SHA-256 ueber die Gewichte macht eine nachtraegliche Aenderung nachweisbar
(`verify()`). Ohne diese Disziplin ist ein Live-Test wertlos — es ist dasselbe
Prinzip wie `knowledge_date` im Panel, nur in Echtzeit.

## Kosten — zwei Arten, und die zweite wird meistens vergessen

**Umschlagkosten.** Umschlag mal Satz der Assetklasse, abgezogen auf der Bar,
auf der gehandelt wird. Kein Fill-Modell, kein Orderbuch: fuer ein Konto dieser
Groesse ist Spread-plus-Fee naeher an der Realitaet als eine Simulation, die
Tiefe unterstellt, die niemand misst.

**Haltekosten.** Ein Prop-Konto berechnet Finanzierung auf **offene
Positionen**, nicht auf Trades. Breakout: 0,033 % pro Tag, alle vier Stunden
anteilig — das sind rund **12 % p.a. auf das Bruttoexposure**.

Der Unterschied ist strukturell, nicht graduell:

| | Umschlagkosten | Haltekosten |
|---|---|---|
| Bemessung | gehandeltes Volumen | offenes Volumen |
| trifft | schnelle Strategien | gehebelte Strategien |
| Gegenmittel | seltener handeln | kleiner sein |

Und sie bestrafen **marktneutrale Bausteine doppelt**: ein Long/Short-Buch
braucht Brutto 2,0 fuer Netto 0 und zahlt damit doppelte Finanzierung fuer
dieselbe Positionsgroesse. Ein gerichteter Baustein zahlt sie einmal. Wer die
Haltekosten weglaesst, kommt systematisch zum falschen Bauplan.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from src.config import ROOT

LIVE_DB = ROOT / "db" / "live.db"
SCHEMA = Path(__file__).parent / "schema.sql"

BOOK = "__book__"

# Umschlagkosten je Assetklasse in Basispunkten, einseitig.
# Breakout/Kraken: Kommission 0,04 % je Seite = 4 bp, plus Slippage-Puffer.
COST_BPS: dict[str, float] = {
    "crypto_perp": 6.0,
    "crypto": 6.0,
    "etf": 3.0,
    "etf_bond": 3.0,
    "equity": 5.0,
    "": 10.0,
}

# Haltekosten in Basispunkten pro Tag auf das Bruttoexposure.
# Breakout: 0,033 % pro Tag = 3,3 bp = ~12 % p.a.
CARRY_BPS_DAY: dict[str, float] = {
    "crypto_perp": 3.3,
    "crypto": 3.3,
    "": 0.0,
}

# Fester Anteil von COST_BPS, der Kommission ist (Breakout: 0,04 % je Seite).
# Getrennt gefuehrt, weil nur der REST mit dem gemessenen Spread vergleichbar
# ist: eine Messung von 1,4 bp Halbspread gegen ein 6-bp-Modell zu stellen,
# das 4 bp Kommission enthaelt, waere ein Aepfel-Birnen-Vergleich.
COMMISSION_BPS: float = 4.0


def connect(path: Path | None = None) -> sqlite3.Connection:
    db = path or LIVE_DB
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA.read_text(encoding="utf-8"))
    return conn


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canon(weights: dict[str, float], places: int = 8) -> str:
    """Kanonische Darstellung: sortiert, gerundet, ohne Leerzeichen. Nur so ist
    der Hash reproduzierbar."""
    clean = {k: round(float(v), places) for k, v in sorted(weights.items())
             if abs(float(v)) > 10 ** -places}
    return json.dumps(clean, separators=(",", ":"))


def _hash(payload: str) -> str:
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


# --- Pods --------------------------------------------------------------------

def register_pod(conn: sqlite3.Connection, name: str, spec_hash: str,
                 asset_class: str = "", rebalance: str = "1d",
                 status: str = "shadow", note: str = "") -> None:
    """Aufnahme. Aendert sich `spec_hash` spaeter, war der Pod nicht eingefroren
    — dann ist die Schattenkurve ab diesem Punkt kein Track Record mehr."""
    row = conn.execute("SELECT spec_hash FROM pods WHERE name = ?", (name,)).fetchone()
    if row and row["spec_hash"] != spec_hash:
        log_event(conn, "admit", "warn", name,
                  {"msg": "spec_hash geaendert — Pod war nicht eingefroren",
                   "alt": row["spec_hash"], "neu": spec_hash})
    conn.execute(
        "INSERT INTO pods (name, spec_hash, admitted_at, status, asset_class,"
        " rebalance, note) VALUES (?,?,?,?,?,?,?)"
        " ON CONFLICT(name) DO UPDATE SET status=excluded.status,"
        " asset_class=excluded.asset_class, rebalance=excluded.rebalance,"
        " note=excluded.note",
        (name, spec_hash, _now(), status, asset_class, rebalance, note))
    conn.commit()


def pods(conn: sqlite3.Connection, status: str | None = None) -> list[sqlite3.Row]:
    if status:
        return conn.execute("SELECT * FROM pods WHERE status = ? ORDER BY name",
                            (status,)).fetchall()
    return conn.execute("SELECT * FROM pods ORDER BY name").fetchall()


# --- Signale (append-only) ---------------------------------------------------

def record_signal(conn: sqlite3.Connection, pod: str, as_of: pd.Timestamp,
                  effective_from: pd.Timestamp, weights: dict[str, float]) -> str:
    """Entscheidung festschreiben. Gibt den Hash zurueck.

    Wirft, wenn `effective_from <= as_of` — das waere Handel auf der eigenen
    Datenbar und damit Lookahead.
    """
    as_of, eff = pd.Timestamp(as_of), pd.Timestamp(effective_from)
    if eff <= as_of:
        raise ValueError(
            f"effective_from ({eff}) muss nach as_of ({as_of}) liegen — sonst "
            "wird auf der Bar gehandelt, aus der das Signal stammt.")
    payload = _canon(weights)
    h = _hash(f"{pod}|{as_of.isoformat()}|{payload}")
    try:
        conn.execute(
            "INSERT INTO signals (pod, as_of, effective_from, weights_json, hash,"
            " created_at) VALUES (?,?,?,?,?,?)",
            (pod, as_of.isoformat(), eff.isoformat(), payload, h, _now()))
    except sqlite3.IntegrityError:
        old = conn.execute("SELECT hash FROM signals WHERE pod=? AND as_of=?",
                           (pod, as_of.isoformat())).fetchone()
        if old and old["hash"] == h:
            return h                      # idempotent: gleicher Lauf, gleiches Signal
        raise ValueError(
            f"Signal fuer {pod}@{as_of} existiert bereits mit anderem Inhalt. "
            "Entscheidungen sind unveraenderlich.") from None
    conn.commit()
    return h


def effective_weights(conn: sqlite3.Connection, pod: str,
                      at: pd.Timestamp) -> dict[str, float]:
    """Die Gewichte, die auf Bar `at` tatsaechlich im Markt stehen: das letzte
    Signal, dessen `effective_from` nicht in der Zukunft liegt."""
    row = conn.execute(
        "SELECT weights_json FROM signals WHERE pod = ? AND effective_from <= ?"
        " ORDER BY effective_from DESC, signal_id DESC LIMIT 1",
        (pod, pd.Timestamp(at).isoformat())).fetchone()
    return json.loads(row["weights_json"]) if row else {}


def verify(conn: sqlite3.Connection) -> list[str]:
    """Alle Signal-Hashes nachrechnen. Leere Liste = Historie unveraendert."""
    bad = []
    for r in conn.execute("SELECT pod, as_of, weights_json, hash FROM signals"):
        if _hash(f"{r['pod']}|{r['as_of']}|{r['weights_json']}") != r["hash"]:
            bad.append(f"{r['pod']}@{r['as_of']}")
    return bad


# --- Allokation --------------------------------------------------------------

def set_allocation(conn: sqlite3.Connection, as_of: pd.Timestamp,
                   alloc: dict[str, float], method: str) -> None:
    ts = pd.Timestamp(as_of).isoformat()
    conn.executemany(
        "INSERT OR REPLACE INTO allocations (as_of, pod, weight, method, created_at)"
        " VALUES (?,?,?,?,?)",
        [(ts, pod, float(w), method, _now()) for pod, w in alloc.items()])
    conn.commit()


def effective_allocation(conn: sqlite3.Connection, at: pd.Timestamp) -> dict[str, float]:
    row = conn.execute("SELECT MAX(as_of) AS a FROM allocations WHERE as_of <= ?",
                       (pd.Timestamp(at).isoformat(),)).fetchone()
    if not row or not row["a"]:
        return {}
    rows = conn.execute("SELECT pod, weight FROM allocations WHERE as_of = ?",
                        (row["a"],)).fetchall()
    return {r["pod"]: r["weight"] for r in rows}


# --- Bewertung ---------------------------------------------------------------

@dataclass
class Mark:
    as_of: str
    pod: str
    gross: float
    turnover: float
    gross_ret: float
    cost: float
    net_ret: float
    equity: float


def _last_state(conn: sqlite3.Connection, pod: str) -> tuple[float, dict[str, float]]:
    """Letzter Equity-Stand und die Gewichte, die dabei im Markt standen."""
    row = conn.execute(
        "SELECT as_of, equity FROM marks WHERE pod = ? ORDER BY as_of DESC LIMIT 1",
        (pod,)).fetchone()
    if not row:
        return 1.0, {}
    prev = (effective_allocation_weights(conn, pod, pd.Timestamp(row["as_of"]))
            if pod == BOOK else effective_weights(conn, pod, pd.Timestamp(row["as_of"])))
    return float(row["equity"]), prev


def effective_allocation_weights(conn: sqlite3.Connection, _pod: str,
                                 at: pd.Timestamp) -> dict[str, float]:
    """Buch-Gewichte auf Bar `at`: Risikobudget mal Pod-Gewichte, ueber Pods
    aufsummiert. Genau hier passiert die Nettung."""
    alloc = effective_allocation(conn, at)
    book: dict[str, float] = {}
    for pod, a in alloc.items():
        if not a:
            continue
        for sym, w in effective_weights(conn, pod, at).items():
            book[sym] = book.get(sym, 0.0) + a * w
    return {k: v for k, v in book.items() if abs(v) > 1e-9}


def mark_bar(conn: sqlite3.Connection, as_of: pd.Timestamp,
             returns: pd.Series, classes: dict[str, str] | None = None,
             cost_bps: dict[str, float] | None = None,
             carry_bps_day: dict[str, float] | None = None) -> list[Mark]:
    """Eine Bar bewerten: alle Schatten-Pods plus das reale Buch.

    `returns` sind die Renditen DIESER Bar je Symbol. Die Gewichte kommen aus
    dem letzten Signal, das vor dieser Bar wirksam wurde — der Zeitversatz ist
    damit strukturell, nicht per Konvention.
    """
    as_of = pd.Timestamp(as_of)
    classes = classes or {}
    cost_bps = cost_bps or COST_BPS
    carry_bps_day = CARRY_BPS_DAY if carry_bps_day is None else carry_bps_day
    rets = returns.dropna().astype(float)
    out: list[Mark] = []

    names = [r["name"] for r in pods(conn) if r["status"] != "retired"] + [BOOK]
    for pod in names:
        equity, prev = _last_state(conn, pod)
        cur = (effective_allocation_weights(conn, pod, as_of) if pod == BOOK
               else effective_weights(conn, pod, as_of))

        gross_ret = sum(w * float(rets.get(sym, 0.0)) for sym, w in cur.items())

        turnover, cost = 0.0, 0.0
        for sym in set(cur) | set(prev):
            d = abs(cur.get(sym, 0.0) - prev.get(sym, 0.0))
            if d < 1e-9:
                continue
            turnover += d
            bps = cost_bps.get(classes.get(sym, ""), cost_bps[""])
            cost += d * bps / 10_000.0

        # Haltekosten auf das offene Bruttoexposure — unabhaengig vom Umschlag.
        for sym, w in cur.items():
            cb = carry_bps_day.get(classes.get(sym, ""), carry_bps_day.get("", 0.0))
            cost += abs(w) * cb / 10_000.0

        net = gross_ret - cost
        equity *= (1 + net)
        m = Mark(as_of.isoformat(), pod, round(sum(abs(w) for w in cur.values()), 6),
                 round(turnover, 6), round(gross_ret, 8), round(cost, 8),
                 round(net, 8), round(equity, 8))
        conn.execute(
            "INSERT OR REPLACE INTO marks (as_of, pod, gross, turnover, gross_ret,"
            " cost, net_ret, equity) VALUES (?,?,?,?,?,?,?,?)",
            (m.as_of, m.pod, m.gross, m.turnover, m.gross_ret, m.cost,
             m.net_ret, m.equity))
        out.append(m)
    conn.commit()
    return out


def curve(conn: sqlite3.Connection, pod: str = BOOK, field: str = "net_ret"
          ) -> pd.Series:
    rows = conn.execute(
        f"SELECT as_of, {field} AS v FROM marks WHERE pod = ? ORDER BY as_of",
        (pod,)).fetchall()
    if not rows:
        return pd.Series(dtype=float)
    s = pd.Series([r["v"] for r in rows],
                  index=pd.to_datetime([r["as_of"] for r in rows]), name=pod)
    return s


def curves(conn: sqlite3.Connection, field: str = "net_ret") -> pd.DataFrame:
    """Alle Schattenkurven als Matrix — der Input des Allocators."""
    names = [r["name"] for r in pods(conn)]
    data = {n: curve(conn, n, field) for n in names}
    return pd.DataFrame({k: v for k, v in data.items() if not v.empty})


# --- Ereignisse --------------------------------------------------------------

def log_event(conn: sqlite3.Connection, kind: str, severity: str, pod: str,
              payload: dict) -> None:
    conn.execute(
        "INSERT INTO events (ts, kind, severity, pod, payload) VALUES (?,?,?,?,?)",
        (_now(), kind, severity, pod, json.dumps(payload, default=str)))
    conn.commit()


def record_quotes(conn: sqlite3.Connection, as_of: pd.Timestamp,
                  rows: list[dict]) -> None:
    """Spread-Schnappschuss zum Entscheidungszeitpunkt festhalten."""
    ts = pd.Timestamp(as_of).isoformat()
    conn.executemany(
        "INSERT OR REPLACE INTO quotes (as_of, symbol, delta_weight, bid, ask,"
        " mid, half_spread_bps, modelled_bps, captured_at)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        [(ts, r["symbol"], r["delta_weight"], r.get("bid"), r.get("ask"),
          r.get("mid"), r.get("half_spread_bps"), r.get("modelled_bps"), _now())
         for r in rows])
    conn.commit()


def quote_stats(conn: sqlite3.Connection, days: int = 30) -> dict:
    """Gemessener Spread gegen Modellannahme — die Zahl, wegen der Paper laeuft."""
    cutoff = (pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=days)).isoformat()
    rows = conn.execute(
        "SELECT half_spread_bps, modelled_bps, ABS(delta_weight) AS w FROM quotes"
        " WHERE as_of >= ? AND half_spread_bps IS NOT NULL", (cutoff,)).fetchall()
    if not rows:
        return {"n": 0}
    spreads = [r["half_spread_bps"] for r in rows]
    weights = [r["w"] for r in rows]
    total_w = sum(weights) or 1.0
    # Umschlaggewichtet: ein Spread auf einer 0,1%-Anpassung zaehlt weniger als
    # einer auf einer 5%-Anpassung.
    gewichtet = sum(s * w for s, w in zip(spreads, weights)) / total_w
    ordered = sorted(spreads)
    modell = rows[0]["modelled_bps"] or 0.0
    # Vergleichbar ist Kommission + gemessener Spread gegen das Gesamtmodell.
    effektiv = COMMISSION_BPS + gewichtet
    return {
        "n": len(rows),
        "spread_median_bps": ordered[len(ordered) // 2],
        "spread_gewichtet_bps": gewichtet,
        "spread_p90_bps": ordered[int(len(ordered) * 0.9)],
        "kommission_bps": COMMISSION_BPS,
        "effektiv_bps": effektiv,
        "modell_bps": modell,
        "faktor": effektiv / modell if modell else None,
    }


def recent_events(conn: sqlite3.Connection, limit: int = 20) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM events ORDER BY event_id DESC LIMIT ?",
                        (limit,)).fetchall()
