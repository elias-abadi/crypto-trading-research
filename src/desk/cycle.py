"""Der Takt — wer wann laeuft, und wer wen aufhalten darf.

    taeglich      Daten -> Analytik(kurz) -> Ausfuehrung -> Eval(aufloesen)
    woechentlich  + Analytik(tief) -> Research -> Eval(befoerdern)
    monatlich     + Ueberzeugungen altern, Kalibrierungsbericht

## Warum drei Takte und nicht einer

Jede Frage hat ihre eigene Antwortzeit. Datenqualitaet ist taeglich
beantwortbar, Kostenkalibrierung braucht ein paar Dutzend Messpunkte, und eine
Stufenentscheidung braucht Monate. Wer alles taeglich laufen laesst, trifft
Kapitalentscheidungen auf Tagesrauschen — die haeufigste Art, ein an sich
korrektes System kaputtzumachen.

Umgekehrt gilt: die Ausfuehrung MUSS taeglich laufen. Ein ausgelassener Tag ist
eine Luecke in der Equity-Kurve, und der Guard rechnet den Abstand zur
Drawdown-Schranke dann aus einem Kontostand, den es nie gab.

## Die Dateninstanz darf blockieren, sonst niemand

Ist der Datenstand nicht gut genug, wird nicht gehandelt. Nicht *vorsichtiger*
gehandelt — gar nicht. Ein Buch, das auf zweifelhaften Daten entsteht, ist
schlimmer als kein Buch: es erzeugt eine Kurve, die spaeter wie ein Ergebnis
aussieht.

Analytik, Research und Eval laufen trotzdem. Sie brauchen keinen frischen
Marktdatenstand, um Vergangenes auszuwerten, und ausgerechnet an einem Tag mit
Datenproblemen ist ihre Arbeit besonders nuetzlich.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from src.desk import settings, store
from src.desk.contracts import InstanceReport
from src.desk.instances import analytics, data, evaluation, execution, research

KINDS = ("daily", "weekly", "monthly")


@dataclass
class CycleResult:
    kind: str
    status: str = "ok"
    reports: list[InstanceReport] = field(default_factory=list)
    note: str = ""

    def by_instance(self, name: str) -> InstanceReport | None:
        return next((r for r in self.reports if r.instance == name), None)

    def to_dict(self) -> dict:
        return {"kind": self.kind, "status": self.status, "note": self.note,
                "reports": {r.instance: r.to_dict() for r in self.reports}}


def run(kind: str = "daily", conn=None, update_data: bool = True,
        promote: bool = True, use_llm: bool = True,
        verbose: bool = False) -> CycleResult:
    if kind not in KINDS:
        raise ValueError(f"unbekannter Takt '{kind}', erlaubt: {KINDS}")

    settings.load_secrets()        # vor allem anderen: Schluessel in die Umgebung
    own = conn is None
    conn = conn or store.connect()
    res = CycleResult(kind)
    deep = kind in ("weekly", "monthly")

    try:
        # --- Daten (darf blockieren) ---------------------------------------
        r_data = data.run(conn, update=update_data, verbose=verbose,
                          predict_weekly=deep)
        res.reports.append(r_data)

        # --- Analytik -------------------------------------------------------
        res.reports.append(analytics.run(conn, deep=deep, predict=deep))

        # --- Ausfuehrung ----------------------------------------------------
        # `update_data=False`: die Dateninstanz hat gerade fortgeschrieben,
        # ein zweiter Durchlauf waere reine Wartezeit.
        r_exec = execution.run(conn, data_ok=not r_data.blocking,
                               update_data=False, verbose=verbose)
        res.reports.append(r_exec)
        if r_data.blocking:
            res.status = "blocked"
            res.note = "Dateninstanz hat den Handelstag blockiert"

        # --- Research (nur im Wochentakt) ------------------------------------
        if deep:
            res.reports.append(research.run(conn, use_llm=use_llm))

        # --- Bewertung -------------------------------------------------------
        # Taeglich werden nur faellige Vorhersagen aufgeloest; Stufenwechsel
        # gibt es im Wochentakt. Sonst haengt eine Kapitalentscheidung am
        # Zufall, an welchem Tag ein Schwellwert gerade ueberschritten wird.
        res.reports.append(evaluation.run(conn, promote=promote and deep))

        if kind == "monthly":
            n = store.expire_beliefs(conn)
            if n:
                res.note = (res.note + "; " if res.note else "") + \
                           f"{n} Ueberzeugungen abgelaufen"

        store.log_cycle(conn, kind, res.status,
                        {r.instance: r.to_dict() for r in res.reports}, res.note)
        return res
    except Exception as exc:                                 # noqa: BLE001
        res.status = "error"
        res.note = f"{type(exc).__name__}: {exc}"
        store.log_cycle(conn, kind, "error",
                        {r.instance: r.to_dict() for r in res.reports}, res.note)
        raise
    finally:
        if own:
            conn.close()


def render(res: CycleResult) -> str:
    L = "=" * 92
    out = [L, f"ZYKLUS {res.kind.upper()}   Status: {res.status.upper()}"
              + (f"   ({res.note})" if res.note else ""), L]

    modus = "LIVE" if settings.is_live() else "PAPER"
    out.append(f"Konto {settings.account_size():,.0f} USD  |  Modus {modus}  |  "
               f"Ziel {settings.objective().label()}")
    out.append("")

    for r in res.reports:
        mark = "OK" if r.ok else ("BLOCKIERT" if r.blocking else "WARNUNG")
        out.append(f"--- {r.instance.upper():<12} [{mark}]  {r.summary}")
        for line in r.lines:
            out.append(f"      {line}")
        out.append("")

    warn = [f for r in res.reports for f in r.findings
            if f["severity"] in ("warn", "block")]
    if warn:
        out.append("BEFUNDE, die Aufmerksamkeit brauchen:")
        for f in warn:
            out.append(f"  [{f['severity'].upper():<5}] {f['kind']}")
        out.append("")

    out.append(L)
    return "\n".join(out)


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--kind", default="daily", choices=KINDS)
    ap.add_argument("--no-update", action="store_true",
                    help="Marktdaten nicht fortschreiben")
    ap.add_argument("--no-promote", action="store_true",
                    help="Stufenwechsel nur anzeigen, nicht anwenden")
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()

    print(render(run(a.kind, update_data=not a.no_update,
                     promote=not a.no_promote, use_llm=not a.no_llm,
                     verbose=a.verbose)))
