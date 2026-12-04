-- Desk-Gedaechtnis (db/desk.db). Getrennt von live.db und runs.db:
--
--   live.db   Entscheidungen und Bewertungen des Buches (Signale, Marks, Quotes)
--   runs.db   Forschungslaeufe und Trial-Zaehlung
--   desk.db   das GEDAECHTNIS: Lebenslaeufe, Ueberzeugungen, Vorhersagen
--
-- Grundregel: alles, was eine Behauptung ueber die Zukunft ist, wird VOR dem
-- Ergebnis geschrieben und danach nur noch aufgeloest, nie geaendert. Deshalb
-- sind predictions, lifecycle_events und findings append-only.

-- --------------------------------------------------------------------------
-- Strategien und ihr Lebenslauf
-- --------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS strategies (
    name          TEXT PRIMARY KEY,
    kind          TEXT NOT NULL DEFAULT 'pod',   -- pod | overlay | allocator
    spec_hash     TEXT NOT NULL,                 -- Hash der Quelldatei
    stage         TEXT NOT NULL DEFAULT 'proposed',
    created_at    TEXT NOT NULL,
    stage_since   TEXT NOT NULL,                 -- fuer die Mindestverweildauer
    thesis        TEXT NOT NULL DEFAULT '',      -- was der Pod behauptet
    reference     TEXT NOT NULL DEFAULT '',      -- Literaturquelle, a priori
    asset_class   TEXT NOT NULL DEFAULT '',
    capital_pct   REAL NOT NULL DEFAULT 0.0,     -- Anteil am Risikobudget
    retired_reason TEXT NOT NULL DEFAULT ''
);

-- Jeder Zustandswechsel mit Begruendung und Belegen. Append-only: der
-- Lebenslauf einer Strategie ist ihr wertvollstes Attribut und darf nicht
-- nachtraeglich geglaettet werden.
CREATE TABLE IF NOT EXISTS lifecycle_events (
    event_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT NOT NULL,
    strategy    TEXT NOT NULL,
    from_stage  TEXT NOT NULL,
    to_stage    TEXT NOT NULL,
    reason      TEXT NOT NULL,
    evidence    TEXT NOT NULL DEFAULT '{}',
    decided_by  TEXT NOT NULL DEFAULT 'evaluation'
);
CREATE INDEX IF NOT EXISTS ix_lc_strategy ON lifecycle_events (strategy, ts);

-- --------------------------------------------------------------------------
-- Vorhersagen — der Motor der Kalibrierung
-- --------------------------------------------------------------------------
-- Eine Instanz behauptet vor dem Ergebnis etwas Falsifizierbares. Die
-- Evalinstanz loest auf, sobald resolve_after erreicht ist. Die Trefferquote
-- je Instanz ueber viele Vorhersagen ist die einzige Groesse, an der sich in
-- Wochen ablesen laesst, ob eine Instanz besser wird.
CREATE TABLE IF NOT EXISTS predictions (
    pred_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    ts            TEXT NOT NULL,
    instance      TEXT NOT NULL,        -- data|research|analytics|execution|evaluation
    subject       TEXT NOT NULL,        -- worueber (Strategie, Symbol, Modell)
    claim         TEXT NOT NULL,        -- Klartext
    metric        TEXT NOT NULL,        -- messbare Groesse
    operator      TEXT NOT NULL,        -- > | >= | < | <= | ==
    threshold     REAL NOT NULL,
    horizon_days  INTEGER NOT NULL,
    resolve_after TEXT NOT NULL,        -- ts + horizon
    confidence    REAL NOT NULL DEFAULT 0.5,
    resolved_at   TEXT,
    outcome       TEXT,                 -- hit | miss | unresolvable
    actual        REAL,
    note          TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_pred_open ON predictions (resolve_after, resolved_at);

-- --------------------------------------------------------------------------
-- Ueberzeugungen — was das Desk zu wissen glaubt
-- --------------------------------------------------------------------------
-- Mit Verfallsdatum. Ein Marktfakt von vor vier Jahren ist heute eine
-- Behauptung, kein Wissen. Ohne Verfall wird das Ledger ein Friedhof alter
-- Gewissheiten und das System wird mit der Zeit SCHLECHTER.
CREATE TABLE IF NOT EXISTS beliefs (
    belief_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    ts            TEXT NOT NULL,
    domain        TEXT NOT NULL,        -- kosten|daten|regime|strategie|plattform
    claim         TEXT NOT NULL,
    confidence    REAL NOT NULL,        -- 0..1
    evidence      TEXT NOT NULL DEFAULT '{}',
    source        TEXT NOT NULL DEFAULT '',
    expires_at    TEXT,                 -- NULL = strukturell, verfaellt nicht
    superseded_by INTEGER,              -- belief_id der Nachfolge
    status        TEXT NOT NULL DEFAULT 'active'   -- active|expired|refuted|superseded
);
CREATE INDEX IF NOT EXISTS ix_belief_domain ON beliefs (domain, status);

-- Widerlegte Hypothesen sind wertvoller als bestaetigte: sie verhindern, dass
-- dieselbe Sackgasse mehrfach getestet wird. Deshalb eigene Tabelle statt
-- Loeschen.
CREATE TABLE IF NOT EXISTS hypotheses (
    hyp_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    ts           TEXT NOT NULL,
    question     TEXT NOT NULL,
    rationale    TEXT NOT NULL,         -- WARUM a priori plausibel
    testable     TEXT NOT NULL,         -- woran es scheitern wuerde
    reference    TEXT NOT NULL DEFAULT '',
    origin       TEXT NOT NULL DEFAULT 'backlog',  -- backlog|llm|analytics|human
    status       TEXT NOT NULL DEFAULT 'open',     -- open|testing|confirmed|refuted|dropped
    result_note  TEXT NOT NULL DEFAULT '',
    trial_nr     INTEGER
);

-- --------------------------------------------------------------------------
-- Betrieb
-- --------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS findings (
    finding_id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts         TEXT NOT NULL,
    instance   TEXT NOT NULL,
    kind       TEXT NOT NULL,
    severity   TEXT NOT NULL DEFAULT 'info',   -- info|warn|block
    payload    TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS ix_finding_ts ON findings (ts);

CREATE TABLE IF NOT EXISTS cycle_runs (
    run_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    ts         TEXT NOT NULL,
    kind       TEXT NOT NULL,        -- daily | weekly | monthly
    status     TEXT NOT NULL,        -- ok | blocked | error
    instances  TEXT NOT NULL DEFAULT '{}',
    note       TEXT NOT NULL DEFAULT ''
);

-- Jeder LLM-Aufruf wird protokolliert: Rolle, Kosten, Erfolg. Ohne das ist
-- weder die Rechnung nachvollziehbar noch die Frage beantwortbar, ob das
-- Modell ueberhaupt etwas beitraegt.
CREATE TABLE IF NOT EXISTS llm_calls (
    call_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT NOT NULL,
    provider    TEXT NOT NULL,
    model       TEXT NOT NULL DEFAULT '',
    role        TEXT NOT NULL,        -- research | analytics
    purpose     TEXT NOT NULL DEFAULT '',
    prompt_hash TEXT NOT NULL,
    in_tokens   INTEGER NOT NULL DEFAULT 0,
    out_tokens  INTEGER NOT NULL DEFAULT 0,
    cost_usd    REAL NOT NULL DEFAULT 0.0,
    ok          INTEGER NOT NULL DEFAULT 1,
    error       TEXT NOT NULL DEFAULT ''
);
