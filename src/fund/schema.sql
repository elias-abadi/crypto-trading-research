-- Fund-Log: Views, Vorschlaege, Entscheidungen, Scores.
-- Getrennt von runs.db, damit die Research-Trial-Zaehlung (DSR-Latte) sauber bleibt.

CREATE TABLE IF NOT EXISTS sessions (
    session_id   TEXT PRIMARY KEY,
    created_at   TEXT NOT NULL,
    as_of        TEXT NOT NULL,
    timeframe    TEXT NOT NULL,
    universe     TEXT NOT NULL,
    manifest     TEXT NOT NULL
);

-- Jede Desk-View mit Zeitstempel. Basis fuer das spaetere Scoring:
-- geloggt bei t, bewertet bei t+horizon -> out-of-sample by construction.
CREATE TABLE IF NOT EXISTS views (
    view_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id   TEXT NOT NULL,
    as_of        TEXT NOT NULL,
    desk         TEXT NOT NULL,
    symbol       TEXT NOT NULL,
    timeframe    TEXT NOT NULL,
    kind         TEXT NOT NULL,
    direction    REAL NOT NULL,
    conviction   REAL NOT NULL,
    horizon_bars INTEGER NOT NULL,
    thesis       TEXT,
    evidence     TEXT,
    sources      TEXT,
    FOREIGN KEY (session_id) REFERENCES sessions(session_id)
);
CREATE INDEX IF NOT EXISTS idx_views_desk ON views(desk, symbol);

CREATE TABLE IF NOT EXISTS proposals (
    session_id   TEXT PRIMARY KEY,
    as_of        TEXT NOT NULL,
    payload      TEXT NOT NULL,
    FOREIGN KEY (session_id) REFERENCES sessions(session_id)
);

-- Menschliche Entscheidung. 'final' haelt das tatsaechlich beschlossene Buch,
-- das kann vom Vorschlag abweichen (Veto/Anpassung).
CREATE TABLE IF NOT EXISTS decisions (
    decision_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id   TEXT NOT NULL,
    decided_at   TEXT NOT NULL,
    action       TEXT NOT NULL,          -- approve | reject | amend
    operator     TEXT NOT NULL,
    note         TEXT,
    vetoed_desks TEXT,
    final_book   TEXT,
    FOREIGN KEY (session_id) REFERENCES sessions(session_id)
);

-- Ergebnis einer View nach Ablauf ihres Horizonts.
CREATE TABLE IF NOT EXISTS view_scores (
    view_id      INTEGER PRIMARY KEY,
    scored_at    TEXT NOT NULL,
    fwd_return   REAL NOT NULL,          -- Rendite des Symbols ueber horizon_bars
    signed_ret   REAL NOT NULL,          -- direction * fwd_return
    hit          INTEGER NOT NULL,       -- 1 wenn Richtung stimmte
    FOREIGN KEY (view_id) REFERENCES views(view_id)
);

-- Aktuelle Desk-Gewichte (das 'Gelernte'). Historie bleibt ueber updated_at-Zeilen
-- in desk_weight_history nachvollziehbar.
CREATE TABLE IF NOT EXISTS desk_weights (
    desk         TEXT PRIMARY KEY,
    weight       REAL NOT NULL,
    n_scored     INTEGER NOT NULL,
    hit_rate     REAL,
    avg_signed   REAL,
    info_ratio   REAL,
    updated_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS desk_weight_history (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    desk         TEXT NOT NULL,
    weight       REAL NOT NULL,
    n_scored     INTEGER NOT NULL,
    updated_at   TEXT NOT NULL
);
