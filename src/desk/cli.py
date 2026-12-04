"""Bedienung des Desks.

    python -m src.desk.cli status                 Gesamtbild
    python -m src.desk.cli cycle --kind daily     einen Takt fahren
    python -m src.desk.cli registry               Strategien und Stufen
    python -m src.desk.cli lifecycle <strategie>  Lebenslauf einer Strategie
    python -m src.desk.cli beliefs                Ueberzeugungen
    python -m src.desk.cli predictions            offen und aufgeloest
    python -m src.desk.cli hypotheses             Backlog-Stand
    python -m src.desk.cli calibration            Trefferquote je Instanz
    python -m src.desk.cli submit --pod ...       Aufnahmeprotokoll
    python -m src.desk.cli stage --pod ... --to shadow --reason "..."
"""
from __future__ import annotations

import argparse
import json

from src.desk import cycle, llm, settings, store
from src.desk.contracts import LIFECYCLE, STAGES
from src.desk.instances import research

L = "-" * 92


def _hr(title: str) -> None:
    print(L)
    print(title)
    print(L)


def cmd_status(conn, a) -> None:
    _hr("DESK — GESAMTBILD")
    modus = "LIVE" if settings.is_live() else "PAPER"
    cfgllm = llm.configured()
    print(f"Konto      {settings.account_size():,.0f} USD   Modus {modus}")
    print(f"Ziel       {settings.objective().label()}")
    print(f"Sprachmod. {cfgllm['provider']}"
          + (f" ({cfgllm['model']})" if cfgllm["model"] else "")
          + ("  aktiv" if cfgllm["aktiv"] else "  inaktiv"))
    spend = store.llm_spend(conn, 30)
    if spend["aufrufe"]:
        print(f"           {spend['aufrufe']} Aufrufe / "
              f"{spend['kosten_usd']:.4f} USD in 30 Tagen "
              f"(Deckel {cfgllm['budget_usd']:.2f})")
    print()

    print("STRATEGIEN")
    rows = store.strategies(conn)
    if rows:
        print(f"  {'Name':<20}{'Stufe':<12}{'Kapital':>9}{'Tage':>7}  Thesis")
        for r in rows:
            print(f"  {r['name']:<20}{r['stage']:<12}"
                  f"{r['capital_pct']:>8.0%}"
                  f"{store.days_in_stage(conn, r['name']):>7}  "
                  f"{r['thesis'][:38]}")
    else:
        print("  (keine registriert — 'cycle' aufrufen)")
    print()

    print("VORHERSAGEN")
    offen = store.open_predictions(conn)
    kal = store.calibration(conn)
    print(f"  {len(offen)} offen")
    for inst, d in sorted(kal.items()):
        if d["n"]:
            print(f"  {inst:<12} {d['trefferquote']:>6.0%} Treffer bei "
                  f"{d['n']} aufgeloest  (Ueberschaetzung "
                  f"{d['ueberschaetzung']:+.2f})")
    if not kal:
        print("  noch keine aufgeloest")
    print()

    print("UEBERZEUGUNGEN")
    bl = store.beliefs(conn)
    for b in bl[:8]:
        print(f"  [{b['domain']:<10}] {b['confidence']:.2f}  {b['claim'][:64]}")
    print(f"  {len(bl)} aktiv" if bl else "  (noch keine)")
    print()

    print("LETZTE BEFUNDE (7 Tage)")
    fs = [f for f in store.findings(conn, days=7)
          if f["severity"] in ("warn", "block")]
    for f in fs[:10]:
        print(f"  [{f['severity']:<5}] {f['ts'][:16]}  {f['instance']:<10} "
              f"{f['kind']}")
    if not fs:
        print("  keine Warnungen")
    print(L)


def cmd_cycle(conn, a) -> None:
    res = cycle.run(a.kind, conn=conn, update_data=not a.no_update,
                    promote=not a.no_promote, use_llm=not a.no_llm,
                    verbose=a.verbose)
    print(cycle.render(res))


def cmd_registry(conn, a) -> None:
    _hr("REGISTRY — Strategien und Stufen")
    for s in LIFECYCLE:
        rows = store.strategies(conn, stage=s.name)
        print(f"\n{s.name.upper()}  ({s.capital_pct:.0%} Kapital, "
              f"min. {s.min_days} Tage)")
        print(f"  {s.description}")
        for r in rows:
            print(f"    - {r['name']:<20} seit {r['stage_since'][:10]}  "
                  f"({store.days_in_stage(conn, r['name'])} Tage)")
        if not rows:
            print("    (leer)")
    print(L)


def cmd_lifecycle(conn, a) -> None:
    _hr(f"LEBENSLAUF — {a.strategy}")
    row = store.get_strategy(conn, a.strategy)
    if row is None:
        print("  nicht registriert")
        return
    print(f"  Stufe     {row['stage']} ({row['capital_pct']:.0%} Kapital)")
    print(f"  Thesis    {row['thesis']}")
    print(f"  Referenz  {row['reference']}")
    print(f"  spec_hash {row['spec_hash'][:16]}")
    print()
    for e in store.lifecycle_of(conn, a.strategy):
        print(f"  {e['ts'][:16]}  {e['from_stage']:>10} -> {e['to_stage']:<10}"
              f"  {e['reason'][:52]}  [{e['decided_by']}]")
    print(L)


def cmd_beliefs(conn, a) -> None:
    _hr(f"UEBERZEUGUNGEN ({a.status})")
    for b in store.beliefs(conn, domain=a.domain, status=a.status):
        exp = b["expires_at"][:10] if b["expires_at"] else "strukturell"
        print(f"\n  #{b['belief_id']} [{b['domain']}]  Konfidenz "
              f"{b['confidence']:.2f}  gueltig bis {exp}")
        print(f"     {b['claim']}")
        if b["source"]:
            print(f"     Quelle: {b['source']}")
    print(L)


def cmd_predictions(conn, a) -> None:
    _hr("VORHERSAGEN")
    offen = store.open_predictions(conn)
    print(f"\nOFFEN ({len(offen)})")
    for p in offen:
        print(f"  #{p['pred_id']:<4} [{p['instance']:<10}] faellig "
              f"{p['resolve_after'][:10]}  Konf {p['confidence']:.0%}")
        print(f"        {p['claim']}")
    rows = conn.execute(
        "SELECT * FROM predictions WHERE resolved_at IS NOT NULL"
        " ORDER BY pred_id DESC LIMIT 20").fetchall()
    print(f"\nAUFGELOEST (letzte {len(rows)})")
    for p in rows:
        wert = f"{p['actual']:.4f}" if p["actual"] is not None else "n/a"
        print(f"  #{p['pred_id']:<4} [{p['instance']:<10}] "
              f"{p['outcome'].upper():<13} gemessen {wert} gegen "
              f"{p['operator']}{p['threshold']:.4f}")
    print(L)


def cmd_hypotheses(conn, a) -> None:
    _hr("HYPOTHESEN")
    for h in store.hypotheses(conn, status=a.status):
        print(f"\n  #{h['hyp_id']} [{h['status']}/{h['origin']}] "
              f"{h['ts'][:10]}")
        print(f"     FRAGE:   {h['question']}")
        print(f"     GRUND:   {h['rationale'][:200]}")
        print(f"     TEST:    {h['testable'][:200]}")
        if h["reference"]:
            print(f"     QUELLE:  {h['reference']}")
        if h["result_note"]:
            print(f"     ERGEBNIS: {h['result_note']}")
    print(L)


def cmd_calibration(conn, a) -> None:
    _hr(f"KALIBRIERUNG (Fenster {a.days} Tage)")
    kal = store.calibration(conn, days=a.days)
    if not kal:
        print("  Noch keine aufgeloesten Vorhersagen.")
        print("  Die Trefferquote ist die Groesse, an der Verbesserung in")
        print("  Wochen ablesbar ist — sie braucht aber erst einmal Eintraege.")
        print(L)
        return
    print(f"  {'Instanz':<14}{'n':>5}{'Treffer':>9}{'Konfidenz':>11}"
          f"{'Ueberschaetzung':>17}{'unpruefbar':>12}")
    for inst, d in sorted(kal.items()):
        if not d["n"]:
            continue
        print(f"  {inst:<14}{d['n']:>5}{d['trefferquote']:>9.0%}"
              f"{d['ueberzeugung']:>11.2f}{d['ueberschaetzung']:>+17.2f}"
              f"{d['unresolvable']:>12}")
    print()
    print("  Ueberschaetzung > 0 heisst: die Instanz ist selbstsicherer als")
    print("  ihre Trefferquote rechtfertigt. Das ist der eigentliche Lernwert.")
    print(L)


def cmd_submit(conn, a) -> None:
    res = research.submit(conn, a.pod, a.begruendung, a.referenz,
                          a.bestanden or [], a.gescheitert or [], a.hypothese)
    _hr(f"AUFNAHMEPROTOKOLL — {a.pod}")
    print(json.dumps(res, indent=1, ensure_ascii=False))
    print()
    print(f"  Trial Nr. {res['trial_nr']} — die Latte fuer den naechsten")
    print("  Kandidaten steigt dadurch. Auch dieser Antrag zaehlt.")
    print(L)


def cmd_stage(conn, a) -> None:
    if a.to not in STAGES:
        raise SystemExit(f"unbekannte Stufe '{a.to}', erlaubt: {list(STAGES)}")
    row = store.get_strategy(conn, a.pod)
    if row is None:
        raise SystemExit(f"'{a.pod}' ist nicht registriert")
    store.set_stage(conn, a.pod, a.to, a.reason, decided_by="mensch")
    print(f"{a.pod}: {row['stage']} -> {a.to}  ({a.reason})")
    print(f"Kapital jetzt {STAGES[a.to].capital_pct:.0%}. Eintrag im "
          "Lebenslauf als 'mensch' markiert.")


def main() -> None:
    ap = argparse.ArgumentParser(prog="desk", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status")

    c = sub.add_parser("cycle")
    c.add_argument("--kind", default="daily", choices=cycle.KINDS)
    c.add_argument("--no-update", action="store_true")
    c.add_argument("--no-promote", action="store_true")
    c.add_argument("--no-llm", action="store_true")
    c.add_argument("-v", "--verbose", action="store_true")

    sub.add_parser("registry")

    lc = sub.add_parser("lifecycle")
    lc.add_argument("strategy")

    b = sub.add_parser("beliefs")
    b.add_argument("--domain")
    b.add_argument("--status", default="active")

    sub.add_parser("predictions")

    h = sub.add_parser("hypotheses")
    h.add_argument("--status", default="open")

    k = sub.add_parser("calibration")
    k.add_argument("--days", type=int, default=180)

    s = sub.add_parser("submit")
    s.add_argument("--pod", required=True)
    s.add_argument("--begruendung", required=True)
    s.add_argument("--referenz", default="")
    s.add_argument("--bestanden", nargs="*")
    s.add_argument("--gescheitert", nargs="*")
    s.add_argument("--hypothese", type=int)

    st = sub.add_parser("stage")
    st.add_argument("--pod", required=True)
    st.add_argument("--to", required=True)
    st.add_argument("--reason", required=True)

    a = ap.parse_args()
    settings.load_secrets()
    conn = store.connect()
    try:
        {"status": cmd_status, "cycle": cmd_cycle, "registry": cmd_registry,
         "lifecycle": cmd_lifecycle, "beliefs": cmd_beliefs,
         "predictions": cmd_predictions, "hypotheses": cmd_hypotheses,
         "calibration": cmd_calibration, "submit": cmd_submit,
         "stage": cmd_stage}[a.cmd](conn, a)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
