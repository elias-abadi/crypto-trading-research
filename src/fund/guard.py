"""Holdout-Riegel fuer den Fund-Layer.

Betriebsregel #2: Holdout wird nie angefasst — nur einmal am Projektende, Zugriff
wird geloggt. Der Fund-Layer arbeitet auf Kalenderdaten statt auf Segmentnamen und
laeuft damit an `get_segment()` vorbei; er braucht einen eigenen Riegel.

Der Deckel sitzt im PanelSession (src/fund/session.py) an derselben Stelle wie der
as_of-Schnitt. Kein Desk, kein Committee und kein Scoring kann ihn umgehen, ohne
ihn explizit zu oeffnen.

Grenzen kommen aus config/fund_universe.yaml (kalendarisch global). Fuer den alten
TA-Layer auf Krypto-Bars gilt weiterhin die prozentuale Aufteilung pro Symbol —
`legacy_holdout_start()` liefert die.
"""
from __future__ import annotations

from functools import lru_cache

import pandas as pd

from src.fund.universe import load_universe


class HoldoutViolation(Exception):
    pass


def holdout_start() -> pd.Timestamp:
    """Erster Tag des gesperrten Segments."""
    return load_universe().splits["holdout"][0]


def segment_of(ts: pd.Timestamp | str) -> str:
    return load_universe().segment_of(ts)


@lru_cache(maxsize=8)
def legacy_holdout_start(timeframe: str = "4h", symbol: str | None = None
                         ) -> pd.Timestamp:
    """Segmentgrenze des Krypto-Research-Teils (prozentual pro Symbol).

    Nur noch fuer den alten TA-Layer relevant.
    """
    from src.config import load_config
    from src.data.fetch import fetch_ohlcv
    from src.data.splits import split_bounds

    cfg = load_config()
    symbol = symbol or cfg.get("primary_symbol", "BTCUSDT")
    splits = cfg.get("splits", {})
    df = fetch_ohlcv(symbol, timeframe, start=cfg.get("data_start", "2021-01-01"))
    bounds = split_bounds(df, splits.get("train", 0.6), splits.get("validation", 0.2))
    return bounds["holdout"][0]


def log_access(reason: str) -> None:
    """Holdout-Zugriff in runs.db protokollieren (Tabelle holdout_access)."""
    from src.logdb.runlog import connect, log_holdout_access
    conn = connect()
    log_holdout_access(conn, None, f"[fund] {reason}")
    conn.close()
