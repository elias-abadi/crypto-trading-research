"""Point-in-Time-Korrektheit. BLOCKIEREND: schlaegt einer dieser Tests fehl,
ist jedes Backtest-Ergebnis wertlos.

Laeuft mit pytest oder direkt:
    .venv\\Scripts\\python -m pytest tests/test_pit.py -v
    .venv\\Scripts\\python tests/test_pit.py
"""
from __future__ import annotations

import sys
import warnings
from pathlib import Path

import pandas as pd

warnings.filterwarnings("ignore")

# Direkter Aufruf (`python tests/test_pit.py`) setzt sys.path[0] auf tests/,
# nicht auf das Projektwurzelverzeichnis. Ohne diese Zeile laeuft nur der
# pytest-Weg, obwohl der Docstring beide verspricht.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import src.fund.core.providers  # noqa: F401,E402 - Registrierung
from src.fund.core.panel import Asset, Panel  # noqa: E402
from src.fund.core.providers.fundamentals_sec import (  # noqa: E402
    _series_from_facts, download_facts, _facts_for, TAGS)
from src.fund.guard import holdout_start  # noqa: E402
from src.fund.session import PanelSession  # noqa: E402


def _panel_session() -> PanelSession:
    if not hasattr(_panel_session, "_cache"):
        _panel_session._cache = PanelSession(
            providers=["prices", "macro", "derived"]).build(verbose=False)
    return _panel_session._cache


def test_panel_has_no_future_rows():
    """Kein Merkmal darf Zeilen nach as_of enthalten."""
    s = _panel_session()
    as_of = pd.Timestamp("2015-06-30", tz="UTC")
    p = s.panel(as_of)
    for feature in p.feature_names:
        hist = p.history(feature)
        if hist.empty:
            continue
        assert hist.index.max() <= as_of, (
            f"{feature} enthaelt Daten bis {hist.index.max()}, as_of war {as_of}")


def test_price_needs_execution_lag():
    """Der Schluss von Tag D darf erst ab D+1 sichtbar sein.

    Sonst wuerde das Buch die Bewegung des Tages mitnehmen, auf dessen Schluss
    es entschieden wurde.
    """
    s = _panel_session()
    full = s.builder.features["close"]
    probe = full.index[len(full) // 2]           # ein knowledge_date aus der Mitte
    bar_date = probe - pd.Timedelta(days=1)      # der zugehoerige Handelstag

    before = s.panel(bar_date).history("close")
    assert probe not in before.index, (
        f"Kurs vom {bar_date.date()} war schon am selben Tag sichtbar")

    after = s.panel(probe).history("close")
    assert probe in after.index, "Kurs fehlt am Tag nach dem Bar-Datum"


def test_macro_respects_publication_lag():
    """FRED-Beobachtungen erst nach ihrem Publikations-Lag."""
    s = _panel_session()
    macro = s.builder.features["macro"]
    assert "CPIAUCSL" in macro.columns, "CPI fehlt im Panel"

    cpi = macro["CPIAUCSL"].dropna()
    known_at = cpi.index[-20]
    day_before = known_at - pd.Timedelta(days=1)

    seen = s.panel(day_before).macro_history("CPIAUCSL")
    assert known_at not in seen.index, (
        f"CPI-Wert war am {day_before.date()} sichtbar, bekannt erst {known_at.date()}")


def test_sec_fundamentals_hidden_before_filing():
    """Der eigentliche Test: ein Quartalswert darf vor seinem filed-Datum nicht
    existieren. Hier wuerde klassisch der 34-Tage-Lookahead entstehen."""
    facts = download_facts(320193)  # AAPL
    assert facts, "SEC companyfacts nicht abrufbar"

    series = _series_from_facts(_facts_for(facts, TAGS["net_income"]), is_flow=True)
    assert len(series) > 8, "zu wenige TTM-Punkte fuer den Test"

    filed = series.index[-5]
    value = series.iloc[-5]

    frame = pd.DataFrame({"EQ:AAPL": series})
    assets = {"EQ:AAPL": Asset("EQ:AAPL", "AAPL", "equity", cik="320193")}

    before = Panel({"net_income": frame}, assets, filed - pd.Timedelta(days=1))
    xs_before = before.cross_section(["net_income"])
    if not xs_before.empty and "EQ:AAPL" in xs_before.index:
        seen = xs_before.loc["EQ:AAPL", "net_income"]
        assert seen != value, (
            f"Gewinn von {filed.date()} war einen Tag vorher schon sichtbar")

    after = Panel({"net_income": frame}, assets, filed)
    assert after.cross_section(["net_income"]).loc["EQ:AAPL", "net_income"] == value, (
        "Wert fehlt am Einreichungstag")


def test_ttm_known_at_last_filing():
    """TTM darf erst bekannt sein, wenn das LETZTE der vier Quartale eingereicht ist."""
    facts = download_facts(320193)
    rows = _facts_for(facts, TAGS["revenue"])
    series = _series_from_facts(rows, is_flow=True)
    assert len(series) > 4

    quarter_filings = sorted({pd.Timestamp(r["filed"], tz="UTC") for r in rows
                              if "start" in r and r.get("val") is not None})
    for known_at in series.index[:20]:
        assert known_at in quarter_filings, (
            f"TTM-Zeitpunkt {known_at.date()} entspricht keiner Einreichung")


def test_holdout_is_locked():
    """Betriebsregel #2: as_of im Holdout wird gedeckelt."""
    s = _panel_session()
    limit = holdout_start()
    p = s.panel(limit + pd.Timedelta(days=400))
    assert p.as_of < limit, f"Holdout offen: Panel bei {p.as_of}, Grenze {limit}"
    assert s.capped_calls > 0

    dates = s.rebalance_dates("2019-01-01", "2026-01-01", "1ME")
    assert all(d < limit for d in dates), "Rebalance-Termine reichen in den Holdout"


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for fn in tests:
        try:
            fn()
            print(f"  PASS  {fn.__name__}")
        except AssertionError as exc:
            failed += 1
            print(f"  FAIL  {fn.__name__}\n        {exc}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"  ERROR {fn.__name__}\n        {type(exc).__name__}: {exc}")
    print(f"\n{len(tests) - failed}/{len(tests)} bestanden")
    raise SystemExit(1 if failed else 0)
