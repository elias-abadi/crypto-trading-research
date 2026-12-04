-- Every run is logged, failed ones too (needed for the Deflated Sharpe + honest documentation).

CREATE TABLE IF NOT EXISTS runs (
    run_id          TEXT PRIMARY KEY,
    timestamp       TEXT NOT NULL,
    hypothesis      TEXT NOT NULL,
    strategy_family TEXT NOT NULL,
    strategy_name   TEXT NOT NULL,
    symbol          TEXT NOT NULL,
    timeframe       TEXT NOT NULL,
    parameter_set   TEXT,            -- JSON of the final selection
    data_window     TEXT,            -- train / validation / holdout + Datumsgrenzen
    n_folds         INTEGER,
    n_trades        INTEGER,
    wins            INTEGER,
    losses          INTEGER,
    win_rate        REAL,
    rr              REAL,            -- reward-to-risk: avg win / avg loss
    profit_factor   REAL,            -- sum of wins / sum of losses
    expectancy      REAL,            -- average result per trade
    sharpe          REAL,            -- Walk-Forward-OOS-Sharpe (annualisiert)
    max_drawdown    REAL,
    total_return    REAL,
    val_sharpe      REAL,            -- validation segment (only if train passed)
    val_n_trades    INTEGER,
    deflated_sharpe REAL,            -- DSR probability given n_trials_total
    n_trials_total  INTEGER,         -- cumulative trials across all runs at that time
    sensitivity_passed INTEGER,
    status          TEXT NOT NULL,   -- passed_train / passed_validation / rejected
    rejection_reason TEXT,
    notes_agent     TEXT,
    notes_elias     TEXT
);

-- Every single tested parameter combination (basis for the DSR trial count).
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

-- Audit trail: the holdout may be touched only once, at the end.
CREATE TABLE IF NOT EXISTS holdout_access (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id    TEXT,
    timestamp TEXT NOT NULL,
    reason    TEXT
);
