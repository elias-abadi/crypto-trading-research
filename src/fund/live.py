"""Live-Signale: was soll HEUTE im Buch stehen?

Zwischen Backtest und echtem Handel klafft eine Luecke: das System konnte bisher
Vergangenheit auswerten, aber keine aktuelle Order-Liste ausgeben. Genau das
macht dieses Modul.

## Verhaeltnis zum Holdout

Live-Betrieb ist KEIN Backtest. Hier werden aktuelle Gewichte berechnet, nicht
Performance auf gesperrten Daten gemessen. Deshalb laeuft der Live-Pfad bewusst
mit `allow_holdout=True` — und protokolliert das.

Die Trennung ist wichtig: aktuelle Signale rechnen ist erlaubt, die
Holdout-Periode als Bewertungsmassstab zu benutzen nicht. Wer beides vermischt,
optimiert am Ende doch auf dem Holdout.

## Delta statt Zielbuch

Ausgegeben wird nicht nur das Zielbuch, sondern die DIFFERENZ zum letzten
gespeicherten Stand. Das ist, was tatsaechlich gehandelt werden muss — und es
macht den Umschlag sichtbar, der im Backtest nur als Kostenposten auftaucht.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from src.config import ROOT
from src.fund.committee import run_committee
from src.fund.desks import DESKS
from src.fund.risk import RiskLimits
from src.fund.session import PanelSession
from src.fund.universe import load_universe

BOOK_DIR = ROOT / "runs" / "books"
MIN_TRADE_FRACTION = 0.005     # unter 0.5% Gewichtsaenderung nicht handeln


@dataclass
class Order:
    symbol: str
    asset_class: str
    current_weight: float
    target_weight: float
    delta_weight: float
    notional: float
    action: str
    thesis: str = ""


@dataclass
class LiveBook:
    as_of: str
    generated_at: str
    account: float
    positions: dict[str, float]
    orders: list[Order] = field(default_factory=list)
    book_stats: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


def _latest_book() -> dict:
    BOOK_DIR.mkdir(parents=True, exist_ok=True)
    files = sorted(BOOK_DIR.glob("book_*.json"))
    if not files:
        return {}
    return json.loads(files[-1].read_text(encoding="utf-8")).get("positions", {})


def generate(account: float = 10_000.0, desks: list[str] | None = None,
             limits: RiskLimits | None = None, dry_run: bool = False,
             verbose: bool = True) -> LiveBook:
    cfg = load_universe()
    limits = limits or RiskLimits(
        max_gross=1.0, max_name=0.15, target_vol=0.15, max_vol_scale=6.0,
        min_weight=0.005, max_positions=40,
        target_portfolio_vol=0.10, max_leverage=2.0)
    names = desks or ["tsmom", "liquidity"]
    desk_objs = [DESKS[n] for n in names if n in DESKS]

    # Live-Pfad: aktuelle Daten sind noetig, deshalb ohne Holdout-Deckel.
    session = PanelSession(providers=["prices", "macro", "derived"],
                           cfg=cfg, allow_holdout=True)
    session.build(verbose=verbose)
    panel = session.panel(pd.Timestamp.now(tz="UTC"))

    proposal = run_committee(panel, cfg, {n: 1.0 for n in DESKS}, limits, desk_objs)
    target = proposal.weights()
    current = _latest_book()

    thesis_by_symbol: dict[str, str] = {}
    for call in proposal.calls:
        if call.views:
            thesis_by_symbol[call.symbol] = call.views[0].thesis

    orders: list[Order] = []
    for symbol in sorted(set(target) | set(current)):
        tw = float(target.get(symbol, 0.0))
        cw = float(current.get(symbol, 0.0))
        delta = tw - cw
        if abs(delta) < MIN_TRADE_FRACTION:
            continue
        if cw == 0:
            action = "OEFFNEN"
        elif tw == 0:
            action = "SCHLIESSEN"
        elif tw * cw < 0:
            action = "DREHEN"
        else:
            action = "AUFSTOCKEN" if abs(tw) > abs(cw) else "REDUZIEREN"
        orders.append(Order(
            symbol=symbol,
            asset_class=panel.assets[symbol].asset_class
            if symbol in panel.assets else "?",
            current_weight=round(cw, 4), target_weight=round(tw, 4),
            delta_weight=round(delta, 4), notional=round(delta * account, 2),
            action=action, thesis=thesis_by_symbol.get(symbol, "")))
    orders.sort(key=lambda o: -abs(o.delta_weight))

    book = LiveBook(
        as_of=str(panel.as_of), generated_at=datetime.now(timezone.utc).isoformat(),
        account=account, positions=target, orders=orders,
        book_stats=proposal.book,
        notes=[f"Desks: {', '.join(names)}",
               f"Datenstand bis {panel.as_of.date()}",
               "Live-Pfad laeuft ohne Holdout-Deckel (kein Backtest)"])
    if panel.degraded:
        book.notes.append(f"degradierte Quellen: {panel.degraded}")

    if not dry_run:
        BOOK_DIR.mkdir(parents=True, exist_ok=True)
        stamp = pd.Timestamp.now(tz="UTC").strftime("%Y%m%d_%H%M")
        path = BOOK_DIR / f"book_{stamp}.json"
        path.write_text(json.dumps({
            "as_of": book.as_of, "generated_at": book.generated_at,
            "account": account, "positions": target,
            "book_stats": proposal.book,
            "orders": [o.__dict__ for o in orders],
            "manifest": proposal.manifest,
        }, indent=1, default=str), encoding="utf-8")
        book.notes.append(f"gespeichert: {path.name}")
    return book


def render(book: LiveBook) -> None:
    line = "-" * 96
    print(line)
    print(f"ZIELBUCH  Datenstand {book.as_of[:10]}  |  Konto {book.account:,.0f} USD")
    print(line)
    b = book.book_stats
    print(f"Brutto {b.get('gross', 0):.0%} | Netto {b.get('net', 0):+.0%} | "
          f"{b.get('n_positions', 0)} Positionen | "
          f"ex-ante Vol {b.get('port_vol_exante') or 0:.1%} -> "
          f"Skalierung x{b.get('vol_target_scale', 1)}")
    if b.get("by_class"):
        print("Nach Klasse: " + ", ".join(f"{k} {v:.0%}"
                                          for k, v in sorted(b["by_class"].items())))
    print()
    if not book.orders:
        print("Keine Anpassung noetig — Buch entspricht dem Ziel.")
    else:
        print(f"{'AKTION':<12}{'SYMBOL':<14}{'IST':>8}{'ZIEL':>8}{'DELTA':>8}"
              f"{'USD':>11}  BEGRUENDUNG")
        for o in book.orders:
            print(f"{o.action:<12}{o.symbol:<14}{o.current_weight:>+8.1%}"
                  f"{o.target_weight:>+8.1%}{o.delta_weight:>+8.1%}"
                  f"{o.notional:>+11,.0f}  {o.thesis[:44]}")
        turnover = sum(abs(o.delta_weight) for o in book.orders)
        print(f"\nUmschlag {turnover:.1%} des Kontos "
              f"(~{turnover * book.account:,.0f} USD zu handeln)")
    print()
    for n in book.notes:
        print(f"  {n}")
    print(line)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--account", type=float, default=10_000.0)
    ap.add_argument("--desks", nargs="*", default=None)
    ap.add_argument("--dry-run", action="store_true",
                    help="nur anzeigen, Buch nicht speichern")
    a = ap.parse_args()
    render(generate(account=a.account, desks=a.desks, dry_run=a.dry_run))
