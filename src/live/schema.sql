-- Live-Instanz (db/live.db). Getrennt von runs.db und fund.db:
-- hier stehen Entscheidungen, keine Forschungsergebnisse.
--
-- Grundregel des Schemas: signals und marks sind APPEND-ONLY. Eine Entscheidung
-- wird vor dem Ergebnis geschrieben und danach nie wieder angefasst. Der
-- Hash-Spalte sei Dank ist eine nachtraegliche Aenderung nachweisbar.

CREATE TABLE IF NOT EXISTS pods (
    name         TEXT PRIMARY KEY,
    spec_hash    TEXT NOT NULL,           -- Hash der Pod-Quelldatei bei Aufnahme
    admitted_at  TEXT NOT NULL,
    status       TEXT NOT NULL DEFAULT 'shadow',  -- shadow | live | retired
    asset_class  TEXT NOT NULL DEFAULT '',
    rebalance    TEXT NOT NULL DEFAULT '1d',
    note         TEXT NOT NULL DEFAULT ''
);

-- Die Entscheidung. as_of = Datenstand, effective_from = Bar, ab dem sie gilt.
-- Nie identisch: dazwischen liegt immer mindestens eine Bar.
CREATE TABLE IF NOT EXISTS signals (
    signal_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    pod             TEXT NOT NULL,
    as_of           TEXT NOT NULL,
    effective_from  TEXT NOT NULL,
    weights_json    TEXT NOT NULL,
    hash            TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    UNIQUE (pod, as_of)
);
CREATE INDEX IF NOT EXISTS ix_signals_eff ON signals (pod, effective_from);

-- Risikobudget je Pod. Kommt vom Allocator, gilt fuer das reale Buch.
-- Die Schattenkurven laufen davon unabhaengig immer auf vollem Notional.
CREATE TABLE IF NOT EXISTS allocations (
    as_of      TEXT NOT NULL,
    pod        TEXT NOT NULL,
    weight     REAL NOT NULL,
    method     TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (as_of, pod)
);

-- Eine Zeile je Bar und Pod. pod = '__book__' ist das reale Buch.
CREATE TABLE IF NOT EXISTS marks (
    as_of     TEXT NOT NULL,
    pod       TEXT NOT NULL,
    gross     REAL NOT NULL,
    turnover  REAL NOT NULL,
    gross_ret REAL NOT NULL,
    cost      REAL NOT NULL,
    net_ret   REAL NOT NULL,
    equity    REAL NOT NULL,
    PRIMARY KEY (as_of, pod)
);

-- Der tatsaechliche Spread zum Entscheidungszeitpunkt, festgehalten BEVOR
-- bekannt ist, wie der Trade ausgeht. Das ist die einzige ehrliche
-- Kostenmessung ohne echtes Geld — ein Paper-Ledger, der mit dem eigenen
-- Kostenmodell rechnet, bestaetigt nur sich selbst.
CREATE TABLE IF NOT EXISTS quotes (
    as_of           TEXT NOT NULL,
    symbol          TEXT NOT NULL,
    delta_weight    REAL NOT NULL,      -- was gehandelt werden sollte
    bid             REAL,
    ask             REAL,
    mid             REAL,
    half_spread_bps REAL,
    modelled_bps    REAL,               -- was das Kostenmodell unterstellt
    captured_at     TEXT NOT NULL,
    PRIMARY KEY (as_of, symbol)
);

-- Alles, was der Guard tut, und alles, was Data Ops meldet.
CREATE TABLE IF NOT EXISTS events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts       TEXT NOT NULL,
    kind     TEXT NOT NULL,        -- veto | scale | kill | gap | admit | retire
    severity TEXT NOT NULL,        -- info | warn | block
    pod      TEXT NOT NULL DEFAULT '',
    payload  TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS ix_events_ts ON events (ts);
