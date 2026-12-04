-- Jeder Run wird geloggt, auch gescheiterte (nötig für Deflated Sharpe + ehrliche Doku).

CREATE TABLE IF NOT EXISTS runs (
    run_id          TEXT PRIMARY KEY,
    timestamp       TEXT NOT NULL,
    hypothesis      TEXT NOT NULL,
    strategy_family TEXT NOT NULL,
    strategy_name   TEXT NOT NULL,
    symbol          TEXT NOT NULL,
    timeframe       TEXT NOT NULL,
    parameter_set   TEXT,            -- JSON der finalen Auswahl
    data_window     TEXT,            -- train / validation / holdout + Datumsgrenzen
    n_folds         INTEGER,
    n_trades        INTEGER,
    wins            INTEGER,
    losses          INTEGER,
    win_rate        REAL,
    rr              REAL,            -- CRV: Ø Gewinn / Ø Verlust
    profit_factor   REAL,            -- Summe Gewinne / Summe Verluste
    expectancy      REAL,            -- Ø Ergebnis pro Trade
    sharpe          REAL,            -- Walk-Forward-OOS-Sharpe (annualisiert)
    max_drawdown    REAL,
    total_return    REAL,
    val_sharpe      REAL,            -- Validation-Segment (nur wenn Train bestanden)
    val_n_trades    INTEGER,
    deflated_sharpe REAL,            -- DSR-Wahrscheinlichkeit nach n_trials_total
    n_trials_total  INTEGER,         -- kumulierte Trials über alle Runs zum Zeitpunkt
    sensitivity_passed INTEGER,
    status          TEXT NOT NULL,   -- passed_train / passed_validation / rejected
    rejection_reason TEXT,
    notes_agent     TEXT,
    notes_elias     TEXT
);

-- Jede einzelne getestete Parameter-Kombination (Basis für DSR-Trial-Count).
CREATE TABLE IF NOT EXISTS trials (
    trial_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id        TEXT NOT NULL,
    strategy_name TEXT NOT NULL,
    parameter_set TEXT NOT NULL,
    segment       TEXT NOT NULL,
    sharpe        REAL,
    n_trades      INTEGER,
    total_return  REAL,
    max_drawdown  REAL,
    FOREIGN KEY (run_id) REFERENCES runs(run_id)
);

-- Audit-Trail: Holdout darf nur einmal am Ende angefasst werden.
CREATE TABLE IF NOT EXISTS holdout_access (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id    TEXT,
    timestamp TEXT NOT NULL,
    reason    TEXT
);
