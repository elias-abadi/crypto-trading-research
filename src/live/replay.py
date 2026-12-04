"""Replay: die Instanz Bar fuer Bar durch die Historie fahren.

Kein Backtest-Framework, sondern **dieselbe Maschine wie live**, nur mit
gespeicherten statt frischen Daten. Pods, Allocator, Guard und Ledger sind
identisch; der einzige Unterschied ist, woher die Kurse kommen. Das ist der
Punkt: was hier laeuft, laeuft live genauso — inklusive der Verzoegerungen und
der Kosten.

## Reihenfolge je Bar — hier steckt die ganze Lookahead-Frage

    1. Bar T bewerten mit den Positionen, die zu T im Markt stehen
       (entschieden am Ende von T-1)
    2. Guard-Zustand aus der Buchrendite von T fortschreiben
    3. Pods rechnen auf Daten bis EINSCHLIESSLICH T, Signal gilt ab T+1
    4. Allocator rechnet auf Kurven bis T, Budget gilt ab T+1

Schritt 3 und 4 kommen nach Schritt 1, und beide stempeln auf T+1. Der Versatz
kommt aus dem Ledger (`effective_from > as_of`), nicht aus einer Konvention im
Analysecode — deshalb kann er nicht versehentlich verschwinden.

## Segmente

Perp-Daten sind neu im Projekt, es wurde noch nichts darauf gesucht. Damit
gelten die Betriebsregeln von Anfang an:

    train      bis 2024-06-30      hier wird entschieden
    validation 2024-07 .. 2025-12  einmal, keine Rueckoptimierung
    holdout    ab 2026-01-01       GESPERRT

`--segment holdout` verlangt `--allow-holdout` und wird protokolliert.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from src.live import allocator as alloc_mod
from src.live import ledger
from src.live.guard import GuardConfig, GuardState, PropGuard
from src.live.pods.base import POD_REGISTRY, Pod, PodContext, blend_weights

SEGMENTS = {
    "train": (None, "2024-06-30"),
    "validation": ("2024-07-01", "2025-12-31"),
    "holdout": ("2026-01-01", None),
}

REBALANCE_DAYS = {"4h": 1, "1d": 1, "1w": 7}


@dataclass
class ReplayResult:
    conn: sqlite3.Connection
    book: pd.Series
    pods: pd.DataFrame
    guard_scales: pd.Series
    allocations: pd.DataFrame
    stats: dict = field(default_factory=dict)


def _history_fn(frames: dict[str, pd.DataFrame], as_of: pd.Timestamp):
    def history(feature: str, lookback: int | None = None) -> pd.DataFrame:
        frame = frames.get(feature)
        if frame is None:
            return pd.DataFrame()
        cut = frame.loc[:as_of]
        return cut.tail(lookback) if lookback else cut
    return history


def _annual(s: pd.Series) -> tuple[float, float, float, float]:
    r = s.dropna()
    if len(r) < 5 or r.std() == 0:
        return 0.0, 0.0, 0.0, 0.0
    ann = float(r.mean() * 365)
    vol = float(r.std() * np.sqrt(365))
    eq = (1 + r).cumprod()
    dd = float((eq / eq.cummax() - 1).min())
    return ann, vol, ann / vol if vol else 0.0, dd


def run(frames: dict[str, pd.DataFrame], pods: list[Pod] | None = None,
        segment: str = "train", method: str = "risk_parity",
        guard_cfg: GuardConfig | None = None,
        alloc_cfg: alloc_mod.AllocConfig | None = None,
        adjust: float = 1.0, rescale_band: float = 0.25, db_path=None,
        allow_holdout: bool = False, verbose: bool = True) -> ReplayResult:
    """`adjust` < 1 = partielle Anpassung Richtung Ziel (Gaerleanu/Pedersen).
    `rescale_band` = relative Schwelle, ab der die Guard-Groesse nach OBEN
    angepasst wird; nach unten wirkt sie immer sofort."""
    if segment == "holdout" and not allow_holdout:
        raise PermissionError(
            "Holdout ist gesperrt. Nur einmal am Projektende, bewusst und "
            "protokolliert (allow_holdout=True).")

    pods = pods or list(POD_REGISTRY.values())
    guard = PropGuard(guard_cfg or GuardConfig())
    alloc_cfg = alloc_cfg or alloc_mod.AllocConfig()
    alloc_fn = alloc_mod.METHODS[method]

    close = frames["close"]
    start, end = SEGMENTS[segment]
    # Vorlauf, damit die Pods am ersten Handelstag des Segments schon rechnen
    # koennen — bewertet wird trotzdem erst ab `start`.
    warmup = 120
    idx = close.index
    lo = 0 if start is None else max(int(idx.searchsorted(pd.Timestamp(start, tz="UTC"))) - warmup, 0)
    hi = len(idx) if end is None else int(idx.searchsorted(pd.Timestamp(end, tz="UTC"), side="right"))
    dates = idx[lo:hi]
    eval_from = dates[warmup] if start is not None and len(dates) > warmup else dates[0]

    conn = ledger.connect(db_path)
    for p in pods:
        ledger.register_pod(conn, p.name, p.spec_hash(), p.asset_class,
                            p.rebalance, status="live", note=p.mandate[:200])

    rets = close.pct_change()
    vol30 = rets.rolling(30).std()
    classes = {s: "crypto_perp" for s in close.columns}

    state = GuardState()
    suspended: set[str] = set()
    last_rebalance: dict[str, pd.Timestamp] = {}
    applied: dict[str, dict[str, float]] = {}
    last_scale: float | None = None
    scales, alloc_rows = {}, {}

    for i, T in enumerate(dates):
        nxt = dates[i + 1] if i + 1 < len(dates) else T + pd.Timedelta(days=1)

        # 1. Bar bewerten mit dem, was zu T im Markt steht.
        ledger.mark_bar(conn, T, rets.loc[T], classes)

        # 2. Guard-Zustand fortschreiben.
        book_row = conn.execute(
            "SELECT net_ret FROM marks WHERE as_of = ? AND pod = ?",
            (T.isoformat(), ledger.BOOK)).fetchone()
        state.roll_day(T)
        if book_row:
            state.update(float(book_row["net_ret"]))

        # 3. Pods rechnen auf Daten bis einschliesslich T, Signal gilt ab T+1.
        ctx = PodContext(as_of=T, history=_history_fn(frames, T),
                         symbols=list(close.columns), classes=classes,
                         meta={"features": tuple(frames)})
        for p in pods:
            due = REBALANCE_DAYS.get(p.rebalance, 1)
            last = last_rebalance.get(p.name)
            if last is not None and (T - last).days < due:
                continue
            ok, _ = p.can_run(ctx)
            if not ok:
                continue
            try:
                w = p.target_weights(ctx)
            except Exception:                      # noqa: BLE001
                continue
            if not w:
                continue
            w = blend_weights(w, applied.get(p.name, {}), adjust)
            if not w:
                continue
            ledger.record_signal(conn, p.name, T, nxt, w)
            applied[p.name] = w
            last_rebalance[p.name] = T

        # 4. Budget aus den Kurven bis T, Guard-skaliert, gilt ab T+1.
        curves = ledger.curves(conn).drop(columns=[ledger.BOOK], errors="ignore")
        if not curves.empty:
            raw, suspended = alloc_fn(curves, alloc_cfg, suspended)
            if raw:
                book_raw: dict[str, float] = {}
                for pod, a in raw.items():
                    for sym, w in ledger.effective_weights(conn, pod, nxt).items():
                        book_raw[sym] = book_raw.get(sym, 0.0) + a * w
                v = vol30.loc[T].dropna().to_dict()
                g = guard.apply(book_raw, state, v, classes)

                # Schwellwert statt taeglicher Neuskalierung: nach oben nur bei
                # spuerbarer Aenderung, nach unten IMMER sofort — Schutz darf
                # nie warten.
                #
                # Gemessener Effekt auf TRAIN: Buch-Sharpe brutto 0,48 (Band 0)
                # -> 0,50 (Band 0,25) -> 0,45 (Band 0,50). Also im Rauschen.
                # Die Konstruktion bleibt trotzdem, weil taegliches Nachfuehren
                # einer Vola-Schaetzung Umschlag ohne Informationsgehalt ist;
                # sie loest aber nichts. Der Verlust des Buches gegenueber der
                # statischen 50/50-Referenz (brutto 0,57) kommt aus dem
                # Zusammenspiel von min_scale-Flatdays und Allocator, nicht aus
                # der Skalierungsfrequenz.
                scale = g.scale
                if (last_scale is not None and scale > 0 and last_scale > 0
                        and scale > last_scale
                        and abs(scale / last_scale - 1.0) < rescale_band):
                    scale = last_scale
                last_scale = scale

                scales[T] = scale
                final = {p: a * scale for p, a in raw.items()}
                ledger.set_allocation(conn, nxt, final, method)
                alloc_rows[T] = final

        if verbose and i % 250 == 0:
            print(f"    {T.date()}  {i}/{len(dates)}  equity {state.equity:.3f}",
                  flush=True)

    book = ledger.curve(conn, ledger.BOOK).loc[eval_from:]
    pod_curves = ledger.curves(conn).drop(columns=[ledger.BOOK], errors="ignore").loc[eval_from:]
    ann, vol, sharpe, dd = _annual(book)
    result = ReplayResult(
        conn=conn, book=book, pods=pod_curves,
        guard_scales=pd.Series(scales).loc[eval_from:] if scales else pd.Series(dtype=float),
        allocations=pd.DataFrame(alloc_rows).T.loc[eval_from:] if alloc_rows else pd.DataFrame(),
        stats={"segment": segment, "method": method, "days": len(book),
               "symbols": close.shape[1], "cagr": ann, "vol": vol,
               "sharpe": sharpe, "max_dd": dd,
               "suspended": sorted(suspended)})
    return result


def summarize(res: ReplayResult) -> None:
    s = res.stats
    line = "-" * 92
    print(line)
    print(f"REPLAY  {s['segment']}  |  {s['method']}  |  {s['days']} Tage  |  "
          f"{s['symbols']} Symbole")
    print(line)
    print(f"{'':<18}{'CAGR':>10}{'Vol':>9}{'Sharpe':>9}{'maxDD':>9}"
          f"{'Umschlag/Tag':>15}")

    def row(name: str, curve: pd.Series, pod: str | None) -> None:
        ann, vol, sharpe, dd = _annual(curve)
        if pod:
            t = res.conn.execute(
                "SELECT AVG(turnover) AS t FROM marks WHERE pod = ?", (pod,)).fetchone()
            turn = f"{(t['t'] or 0):.1%}"
        else:
            turn = ""
        print(f"{name:<18}{ann:>10.1%}{vol:>9.1%}{sharpe:>9.2f}{dd:>9.1%}{turn:>15}")

    row("BUCH", res.book, ledger.BOOK)
    for c in res.pods.columns:
        row(f"  {c}", res.pods[c], c)
    print(line)
    if len(res.pods.columns) > 1:
        print("Korrelation der Pods:")
        print(res.pods.corr().round(2).to_string())
        print(line)
    if len(res.guard_scales):
        g = res.guard_scales
        print(f"Guard-Skalierung: Median x{g.median():.2f}, "
              f"Spanne x{g.min():.2f}-x{g.max():.2f}, "
              f"{(g == 0).mean():.0%} der Tage flat")
    if s["suspended"]:
        print(f"Ausgesetzt (Drawdown-Kill): {', '.join(s['suspended'])}")
    print(line)
