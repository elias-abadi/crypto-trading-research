"""Der Tagesablauf. Ein Lauf = ein Handelstag.

Dieselben vier Schritte wie im Replay, in derselben Reihenfolge — der Replay
ist die Probe, das hier ist der Ernstfall:

    1. Data Ops     Daten fortschreiben, Gesundheit pruefen
    2. Bewerten     gestrige Positionen gegen die heutigen Kurse
    3. Pods         rechnen auf Daten bis heute, Signal gilt ab morgen
    4. Guard        Budget und Groesse aus dem Restraum, Orderliste

## Der Divergenz-Check ist der eigentliche Zweck der ersten Wochen

Nach dem Lauf wird dasselbe Datum noch einmal durch den Replay geschickt und
die Gewichte verglichen. Stimmen sie nicht ueberein, gibt es genau drei
Ursachen — und jede davon macht die Live-Zahlen wertlos:

    - Lookahead: der Live-Pfad sieht Daten, die der Replay nicht hatte
    - Datenrevision: eine Bar wurde nachtraeglich geaendert
    - Zustandsleck: der Pod haengt an etwas, das nicht im Panel steht

Diese Pruefung ist NUR live moeglich und nur zum Zeitpunkt des Laufs. Wer sie
nachtraeglich machen will, vergleicht zwei Replays.

## Was dieser Lauf NICHT tut

Er handelt nicht. Er gibt eine Orderliste aus. Die Ausfuehrung bleibt beim
Menschen, bis die Automatisierungsfrage mit Breakout geklaert ist.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from src.config import ROOT
from src.live import allocator as alloc_mod
from src.live import ledger, perpdata
from src.live.guard import GuardConfig, GuardState, PropGuard, day_key
from src.live.pods.base import POD_REGISTRY, Pod, PodContext

ORDER_DIR = ROOT / "runs" / "live"
MIN_TRADE = 0.005          # unter 0,5 % Gewichtsaenderung nicht handeln


@dataclass
class Order:
    symbol: str
    current: float
    target: float
    delta: float
    notional: float
    action: str


@dataclass
class DayResult:
    as_of: pd.Timestamp
    equity: float
    scale: float                   # Guard-Skalierung auf den Risikoraum
    risk_fraction: float = 1.0     # davon durch den Lebenszyklus freigegeben
    binding: str = ""
    orders: list[Order] = field(default_factory=list)
    guard_actions: list[str] = field(default_factory=list)
    health: dict = field(default_factory=dict)
    divergence: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


def _state_from_ledger(conn, trailing: bool = True) -> GuardState:
    """Kontozustand aus dem Ledger rekonstruieren — nicht aus einer Variablen,
    die zwischen zwei Laeufen im Speicher stand."""
    curve = ledger.curve(conn, ledger.BOOK)
    st = GuardState(trailing=trailing)
    if curve.empty:
        return st
    eq = (1 + curve.fillna(0)).cumprod()
    st.equity = float(eq.iloc[-1])
    st.peak = float(eq.cummax().iloc[-1])
    today = day_key(pd.Timestamp.now(tz="UTC"))
    same_day = eq[[day_key(t) == today for t in eq.index]]
    st.day = today
    st.day_start_equity = float(same_day.iloc[0] / (1 + curve.loc[same_day.index[0]])
                                ) if len(same_day) else st.equity
    return st


def divergence_check(conn, pods: list[Pod], frames: dict[str, pd.DataFrame],
                     lookback_days: int = 30, tol: float = 1e-6) -> dict:
    """VERGANGENE Signale gegen eine Neuberechnung mit der HEUTIGEN Datenlage.

    Das ist der entscheidende Punkt: ein Signal von vor zwei Wochen wurde mit
    den Daten gerechnet, die damals vorlagen. Rechnet man es heute nach — mit
    demselben `as_of`, aber der inzwischen gewachsenen und moeglicherweise
    korrigierten Datei — muss dasselbe herauskommen. Tut es das nicht, gibt es
    genau drei moegliche Ursachen, und alle drei entwerten die Live-Zahlen:

        Lookahead      der Pod liest Daten nach seinem `as_of`
        Datenrevision  die Boerse hat eine alte Bar geaendert
        Zustandsleck   der Pod haengt an etwas ausserhalb des Panels

    Eine sofortige Neuberechnung des heutigen Signals wuerde davon nichts
    finden — sie prueft nur, ob der Code deterministisch ist.
    """
    cutoff = (pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=lookback_days)).isoformat()
    rows = conn.execute(
        "SELECT pod, as_of, weights_json FROM signals WHERE as_of >= ?"
        " ORDER BY as_of", (cutoff,)).fetchall()

    by_name = {p.name: p for p in pods}
    syms = list(frames["close"].columns)
    classes = {s: "crypto_perp" for s in syms}
    out = {"geprueft": 0, "abweichend": [], "max_abweichung": 0.0,
           "fenster_tage": lookback_days}

    for r in rows:
        pod = by_name.get(r["pod"])
        if pod is None:
            continue
        as_of = pd.Timestamp(r["as_of"])
        recorded = json.loads(r["weights_json"])
        ctx = PodContext(as_of=as_of, history=_history_fn(frames, as_of),
                         symbols=syms, classes=classes,
                         meta={"features": tuple(frames)})
        try:
            now = pod.target_weights(ctx)
        except Exception as exc:                             # noqa: BLE001
            out["abweichend"].append({"pod": r["pod"], "as_of": r["as_of"],
                                      "fehler": f"{type(exc).__name__}: {exc}"})
            continue
        out["geprueft"] += 1
        diff = max((abs(now.get(s, 0.0) - recorded.get(s, 0.0))
                    for s in set(recorded) | set(now)), default=0.0)
        out["max_abweichung"] = max(out["max_abweichung"], float(diff))
        if diff > tol:
            out["abweichend"].append({"pod": r["pod"], "as_of": r["as_of"],
                                      "max_diff": round(float(diff), 8)})
    return out


def _history_fn(frames: dict[str, pd.DataFrame], as_of: pd.Timestamp):
    def history(feature: str, lookback: int | None = None) -> pd.DataFrame:
        frame = frames.get(feature)
        if frame is None:
            return pd.DataFrame()
        cut = frame.loc[:as_of]
        return cut.tail(lookback) if lookback else cut
    return history


def run_day(account: float = 5_000.0, pods: list[Pod] | None = None,
            method: str = "equal_weight", guard_cfg: GuardConfig | None = None,
            alloc_cfg: alloc_mod.AllocConfig | None = None,
            update_data: bool = True, db_path=None,
            pod_caps: dict[str, float] | None = None,
            verbose: bool = True) -> DayResult:
    """`pod_caps` deckelt das Risikobudget je Pod nach oben.

    Damit steuert der Lebenszyklus (`src/desk/contracts.py`) das Kapital, ohne
    dass der Allocator etwas davon wissen muss: ein Pod im Schattenstatus
    bekommt Deckel 0, seine Signale werden aber weiter aufgezeichnet und seine
    Schattenkurve laeuft auf vollem Notional weiter. Genau diese Trennung
    erlaubt es, einen abgeschalteten Pod spaeter wieder aufzuwecken — ohne sie
    fehlen ihm die Daten, an denen er sich haette bewaehren koennen.

    `None` heisst: kein Deckel (Verhalten wie zuvor).
    """
    conn = ledger.connect(db_path)
    guard = PropGuard(guard_cfg or GuardConfig())
    # Kaltstart: bei gleichgewichtetem, vorab entschiedenem Pod-Satz braucht der
    # Allocator keine Live-Historie — die Gewichte stehen fest. Die
    # `min_history`-Sperre gehoert zum adaptiven Fall, in dem aus Kurven
    # geschlossen wird. Wer sie hier stehen laesst, handelt den ersten Monat
    # nicht.
    alloc_cfg = alloc_cfg or alloc_mod.AllocConfig(
        min_history=0 if method == "equal_weight" else 30)
    alloc_fn = alloc_mod.METHODS[method]

    # --- 1. Data Ops -------------------------------------------------------
    notes = []
    if update_data:
        st = perpdata.update(verbose=verbose)
        notes.append(f"Daten: {st['aktualisiert']} aktualisiert, "
                     f"{st['neue_bars']} neue Bars, "
                     f"{st['fehlgeschlagen']} fehlgeschlagen")
    hlt = perpdata.health()
    if hlt["n_veraltet"]:
        notes.append(f"WARNUNG: {hlt['n_veraltet']} Symbole veraltet")
    if hlt["defekt"]:
        notes.append(f"WARNUNG: {len(hlt['defekt'])} Dateien defekt")

    frames = perpdata.load(shift_knowledge=False, min_dollar_volume=1e6,
                           min_days=500)
    close = frames["close"]
    as_of = close.index[-1]
    classes = {s: "crypto_perp" for s in close.columns}

    pods = pods or [p for p in POD_REGISTRY.values()]
    for p in pods:
        ledger.register_pod(conn, p.name, p.spec_hash(), p.asset_class,
                            p.rebalance, status="live", note=p.mandate[:200])

    # --- 2. Bewerten -------------------------------------------------------
    # ALLE unbewerteten Bars nachholen, nicht nur die letzte. War der Rechner
    # drei Tage aus, fehlen sonst zwei Tage in der Equity-Kurve — und der Guard
    # rechnet den Abstand zur Drawdown-Schranke aus einem Kontostand, den es nie
    # gab. Die Positionen standen in dieser Zeit im Markt; sie muessen bewertet
    # werden, auch wenn niemand hingeschaut hat.
    rets = close.pct_change(fill_method=None)
    row = conn.execute("SELECT MAX(as_of) AS m FROM marks WHERE pod = ?",
                       (ledger.BOOK,)).fetchone()
    last_marked = pd.Timestamp(row["m"]) if row and row["m"] else None
    offen = [t for t in close.index
             if (last_marked is None or t > last_marked) and t <= as_of]
    if last_marked is None:
        offen = [as_of]                    # Kaltstart: keine Vergangenheit buchen
    for t in offen:
        ledger.mark_bar(conn, t, rets.loc[t], classes)
    if len(offen) > 1:
        notes.append(f"{len(offen)} Bars nachgeholt "
                     f"({offen[0].date()} bis {offen[-1].date()}) — "
                     "vermutlich verpasste Laeufe")
    elif not offen:
        notes.append(f"Bar {as_of.date()} war bereits bewertet — "
                     "nicht doppelt gebucht")

    state = _state_from_ledger(conn)

    # --- 3. Pods -----------------------------------------------------------
    nxt = as_of + pd.Timedelta(days=1)
    ctx = PodContext(as_of=as_of, history=_history_fn(frames, as_of),
                     symbols=list(close.columns), classes=classes,
                     meta={"features": tuple(frames)})
    for p in pods:
        ok, why = p.can_run(ctx)
        if not ok:
            ledger.log_event(conn, "veto", "warn", p.name, {"grund": why})
            continue
        try:
            w = p.target_weights(ctx)
        except Exception as exc:                             # noqa: BLE001
            ledger.log_event(conn, "veto", "block", p.name,
                             {"fehler": f"{type(exc).__name__}: {exc}"})
            continue
        if w:
            ledger.record_signal(conn, p.name, as_of, nxt, w)

    # --- 4. Guard und Orderliste -------------------------------------------
    curves = ledger.curves(conn).drop(columns=[ledger.BOOK], errors="ignore")
    raw, _ = alloc_fn(curves, alloc_cfg) if not curves.empty else ({}, set())

    # Anteil des Risikobudgets, den der Lebenszyklus freigibt. Angewendet wird
    # er im Guard und dort ganz zuletzt — siehe `PropGuard.apply`. Hier wird er
    # nur berechnet und die Pod-Gewichte werden entsprechend beschnitten, damit
    # ein Pod ohne Freigabe gar nicht erst ins Zielbuch einfliesst.
    risk_fraction = 1.0
    if pod_caps is not None:
        vorher = dict(raw)
        raw = {p: a for p, a in raw.items() if pod_caps.get(p, 0.0) > 0}
        risk_fraction = min(1.0, sum(pod_caps.get(p, 0.0) for p in raw))
        raus = [p for p in vorher if p not in raw]
        if raus:
            notes.append(f"Lebenszyklus schliesst {len(raus)} Pods aus "
                         f"(kein Budget): {', '.join(raus[:5])}")
        if risk_fraction < 1.0:
            notes.append(f"Lebenszyklus gibt {risk_fraction:.0%} des "
                         "Risikobudgets frei")

    book_raw: dict[str, float] = {}
    for pod, a in raw.items():
        for sym, w in ledger.effective_weights(conn, pod, nxt).items():
            book_raw[sym] = book_raw.get(sym, 0.0) + a * w

    vols = rets.rolling(30).std().loc[as_of].dropna().to_dict()
    g = guard.apply(book_raw, state, vols, classes,
                    risk_fraction=risk_fraction)

    faktor = g.scale * risk_fraction
    ledger.set_allocation(conn, nxt, {p: a * faktor for p, a in raw.items()},
                          method)
    if g.scale == 0:
        ledger.log_event(conn, "kill", "block", "", {"actions": g.actions})

    current = ledger.effective_allocation_weights(conn, "", as_of)
    orders = []
    for sym in sorted(set(g.weights) | set(current)):
        tw, cw = g.weights.get(sym, 0.0), current.get(sym, 0.0)
        d = tw - cw
        if abs(d) < MIN_TRADE:
            continue
        action = ("OEFFNEN" if cw == 0 else "SCHLIESSEN" if tw == 0
                  else "DREHEN" if tw * cw < 0
                  else "AUFSTOCKEN" if abs(tw) > abs(cw) else "REDUZIEREN")
        orders.append(Order(sym, round(cw, 4), round(tw, 4), round(d, 4),
                            round(d * account, 2), action))
    orders.sort(key=lambda o: -abs(o.delta))

    # Spread zum Entscheidungszeitpunkt festhalten — bevor bekannt ist, wie der
    # Trade ausgeht. Ohne das misst die Paper-Phase nur das eigene Kostenmodell.
    quotes_note = ""
    if orders:
        try:
            bt = perpdata.book_ticker()
            modelled = ledger.COST_BPS.get("crypto_perp", 6.0)
            rows = []
            for o in orders:
                q = bt.loc[o.symbol] if o.symbol in bt.index else None
                rows.append({
                    "symbol": o.symbol, "delta_weight": o.delta,
                    "bid": float(q["bidPrice"]) if q is not None else None,
                    "ask": float(q["askPrice"]) if q is not None else None,
                    "mid": float(q["mid"]) if q is not None else None,
                    "half_spread_bps": (float(q["half_spread_bps"])
                                        if q is not None else None),
                    "modelled_bps": modelled})
            ledger.record_quotes(conn, as_of, rows)
            hit = [r["half_spread_bps"] for r in rows if r["half_spread_bps"]]
            if hit:
                quotes_note = (f"Spread erfasst: {len(hit)}/{len(orders)} Symbole, "
                               f"Median {sorted(hit)[len(hit) // 2]:.1f} bp "
                               f"gegen Modell {modelled:.0f} bp")
        except Exception as exc:                             # noqa: BLE001
            quotes_note = f"Spread-Erfassung fehlgeschlagen: {type(exc).__name__}"
    if quotes_note:
        notes.append(quotes_note)

    div = divergence_check(conn, pods, frames)
    if div["abweichend"]:
        ledger.log_event(conn, "gap", "block", "", div)
        notes.append(f"DIVERGENZ: {len(div['abweichend'])} Pods weichen ab — "
                     "Live-Zahlen bis zur Klaerung nicht verwenden")

    res = DayResult(as_of=as_of, equity=state.equity, scale=g.scale,
                    risk_fraction=risk_fraction, binding=g.binding,
                    orders=orders, guard_actions=g.actions,
                    health=hlt, divergence=div, notes=notes)

    ORDER_DIR.mkdir(parents=True, exist_ok=True)
    path = ORDER_DIR / f"orders_{as_of.strftime('%Y%m%d')}.json"
    path.write_text(json.dumps({
        "as_of": as_of.isoformat(),
        "generiert": pd.Timestamp.now(tz="UTC").isoformat(),
        "konto": account, "equity": state.equity, "scale": g.scale,
        "risikoanteil": risk_fraction, "effektiver_faktor": faktor,
        "binding": g.binding, "ziel": g.weights,
        "orders": [o.__dict__ for o in orders],
        "guard": g.actions, "divergenz": div,
        "gesundheit": {k: v for k, v in hlt.items() if k != "veraltet"},
        "notizen": notes,
    }, indent=1, default=str), encoding="utf-8")
    res.notes.append(f"gespeichert: {path.name}")
    conn.close()
    return res


def render(res: DayResult, account: float = 5_000.0) -> None:
    line = "-" * 92
    print(line)
    print(f"HANDELSTAG {str(res.as_of)[:10]}   Konto {account:,.0f} USD   "
          f"Equity {res.equity:.4f}"
          + (f"   Risikobudget {res.risk_fraction:.0%}"
             if res.risk_fraction < 1.0 else ""))
    print(line)
    for a in res.guard_actions:
        print(f"  GUARD  {a}")
    d = res.divergence
    mark = "OK" if not d.get("abweichend") else "ABWEICHUNG"
    print(f"  DIVERGENZ  {mark} — {d.get('geprueft', 0)} Pods geprueft, "
          f"max {d.get('max_abweichung', 0):.2e}")
    h = res.health
    print(f"  DATEN  {h.get('aktuell', 0)}/{h.get('symbole', 0)} aktuell, "
          f"{h.get('n_veraltet', 0)} veraltet, {len(h.get('defekt', []))} defekt")
    print()
    if res.scale == 0:
        print("  KEIN HANDEL — Guard hat das Buch flachgestellt.")
    elif not res.orders:
        print("  Keine Anpassung noetig.")
    else:
        print(f"{'AKTION':<12}{'SYMBOL':<14}{'IST':>9}{'ZIEL':>9}{'DELTA':>9}{'USD':>11}")
        for o in res.orders:
            print(f"{o.action:<12}{o.symbol:<14}{o.current:>+9.2%}{o.target:>+9.2%}"
                  f"{o.delta:>+9.2%}{o.notional:>+11,.0f}")
        turn = sum(abs(o.delta) for o in res.orders)
        print(f"\n  Umschlag {turn:.1%} (~{turn * account:,.0f} USD)")
    print()
    for n in res.notes:
        print(f"  {n}")
    print(line)


if __name__ == "__main__":
    import argparse

    from src.live.pods import crypto_tsmom, funding_carry  # noqa: F401

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--account", type=float, default=5_000.0)
    ap.add_argument("--pods", nargs="*", default=None)
    ap.add_argument("--no-update", action="store_true")
    a = ap.parse_args()

    selected = ([POD_REGISTRY[n] for n in a.pods] if a.pods else None)
    render(run_day(account=a.account, pods=selected,
                   update_data=not a.no_update), a.account)
