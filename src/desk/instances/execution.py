"""Ausfuehrungsinstanz — deterministisch, und das ist ihr Mandat.

Sie fuehrt den Handelstag aus: Daten lesen, gestrige Positionen bewerten, Pods
rechnen lassen, Guard anwenden, Orderliste schreiben. Sie trifft dabei genau
eine eigene Entscheidung — welcher Pod wieviel Budget bekommt — und auch die
trifft sie nicht selbst, sondern liest sie aus dem Lebenszyklus.

## Kein Sprachmodell, kein Ermessen, keine Ausnahme

`llm.ask()` wirft, wenn diese Instanz es aufruft. Der Grund ist nicht
Prinzipienreiterei:

    Determinismus     derselbe Datenstand muss dieselbe Orderliste ergeben
    Divergenz-Check   nur so laesst sich ein Signal von vor zwei Wochen mit der
                      heutigen Datenlage nachrechnen
    Attribution       ein Verlust muss einem Baustein zuzuordnen sein

Ein Sprachmodell im Handelsloop zerstoert alle drei auf einmal — unbemerkt,
weil die Orderliste danach genauso plausibel aussieht wie vorher.

## Der Lebenszyklus steuert das Kapital

Jeder registrierte Pod rechnet und schreibt sein Signal, unabhaengig von seiner
Stufe. Was die Stufe steuert, ist ausschliesslich der Deckel auf sein
Risikobudget:

    proposed   0 %    kein Signal, laeuft nicht mit
    shadow     0 %    Signal wird aufgezeichnet, Schattenkurve laeuft
    probation  15 %
    core       50 %

Der Unterschied zwischen `proposed` und `shadow` ist der wichtigste im ganzen
System: ab `shadow` laeuft die Uhr, und ohne laufende Uhr gibt es nie einen
Track Record.

## Es wird nichts gehandelt

Solange `konto.modus` in `config/desk.yaml` auf `paper` steht, entsteht eine
Orderliste und sonst nichts. Die Ausfuehrung bleibt beim Menschen, bis die
Automatisierungsfrage mit dem Broker geklaert ist.
"""
from __future__ import annotations

from src.desk import settings, store
from src.desk.contracts import STAGES, InstanceReport
from src.live import instance as live_instance
from src.live.pods.base import POD_REGISTRY

INSTANCE = "execution"


def _import_pods() -> None:
    """Alle Pod-Module laden, damit `POD_REGISTRY` gefuellt ist."""
    from src.live.pods import crypto_tsmom, funding_carry, xs_momentum  # noqa: F401


def sync_registry(conn) -> dict:
    """Pods aus dem Code mit der Registry abgleichen.

    Neue Pods landen als `proposed` — sie laufen damit NICHT mit. Das ist
    Absicht: ein Pod, der durch blosses Anlegen einer Datei ins Buch kaeme,
    waere genau die Luecke, die das Aufnahmeprotokoll schliessen soll.
    """
    _import_pods()
    out = {"neu": [], "geaendert": [], "bekannt": 0}
    for name, pod in POD_REGISTRY.items():
        res = store.register_strategy(
            conn, name, pod.spec_hash(), thesis=pod.mandate,
            reference=pod.reference, asset_class=pod.asset_class)
        if res["new"]:
            out["neu"].append(name)
        elif res["spec_changed"]:
            out["geaendert"].append(name)
        else:
            out["bekannt"] += 1
    return out


def active_pods(conn) -> tuple[list, dict[str, float]]:
    """Pods, die heute mitlaufen, und ihre Budgetdeckel."""
    _import_pods()
    pods, caps = [], {}
    for row in store.strategies(conn):
        stage = STAGES.get(row["stage"])
        if stage is None or row["stage"] == "proposed":
            continue
        pod = POD_REGISTRY.get(row["name"])
        if pod is None:
            continue                       # in der Registry, aber nicht im Code
        if stage.shadow or stage.in_book:
            pods.append(pod)
            caps[row["name"]] = stage.capital_pct
    return pods, caps


def run(conn, data_ok: bool = True, update_data: bool = False,
        verbose: bool = False) -> InstanceReport:
    rep = InstanceReport(INSTANCE)

    if not data_ok:
        rep.ok = False
        rep.summary = "uebersprungen — Datenstand blockiert"
        rep.note("Kein Handelstag: die Dateninstanz hat den Zyklus blockiert.")
        return rep

    sync = sync_registry(conn)
    rep.facts["registry"] = sync
    if sync["neu"]:
        rep.note(f"Registry: {len(sync['neu'])} neue Pods als 'proposed' "
                 f"aufgenommen ({', '.join(sync['neu'])}) — sie laufen erst "
                 "nach bestandenem Gate mit")
    if sync["geaendert"]:
        rep.finding("spec_geaendert", "warn", pods=sync["geaendert"])
        rep.note(f"WARNUNG: spec_hash geaendert bei {', '.join(sync['geaendert'])}"
                 " — Track Record ab hier unterbrochen")

    pods, caps = active_pods(conn)
    rep.facts["pods"] = {p.name: caps.get(p.name, 0.0) for p in pods}
    if not pods:
        rep.summary = "kein aktiver Pod — nichts auszufuehren"
        rep.note("Keine Strategie jenseits von 'proposed'. Das Desk laeuft, "
                 "handelt aber nichts.")
        _persist(conn, rep)
        return rep

    aus = settings.section("ausfuehrung")
    res = live_instance.run_day(
        account=settings.account_size(),
        pods=pods,
        method=str(aus.get("allokation", "equal_weight")),
        update_data=update_data,
        pod_caps=caps,
        verbose=verbose)

    brutto = sum(abs(o.target) for o in res.orders)
    rep.facts.update({
        "as_of": str(res.as_of.date()),
        "equity": round(res.equity, 6),
        "scale": round(res.scale, 4),
        "risikoanteil": round(res.risk_fraction, 4),
        "effektiver_faktor": round(res.scale * res.risk_fraction, 4),
        "binding": res.binding,
        "orders": len(res.orders),
        "brutto": round(brutto, 4),
        "umschlag": round(sum(abs(o.delta) for o in res.orders), 4),
        "divergenz": res.divergence.get("abweichend", []),
    })
    rep.lines.extend(res.notes)
    rep.note(f"Handelstag {res.as_of.date()}: {len(res.orders)} Orders, "
             f"Guard x{res.scale:.2f} (bindend: {res.binding}) "
             f"x Risikobudget {res.risk_fraction:.0%} = effektiv "
             f"x{res.scale * res.risk_fraction:.3f}")

    if res.divergence.get("abweichend"):
        rep.finding("divergenz", "block",
                    faelle=res.divergence["abweichend"][:10])
        rep.note("DIVERGENZ — Live-Zahlen bis zur Klaerung nicht verwenden")

    modus = "LIVE" if settings.is_live() else "Paper"
    rep.summary = (f"{len(res.orders)} Orders, Brutto {brutto:.2f} "
                   f"({res.binding}, Budget {res.risk_fraction:.0%}), {modus}")
    _persist(conn, rep)
    return rep


def _persist(conn, rep: InstanceReport) -> None:
    for f in rep.findings:
        store.add_finding(conn, INSTANCE, f["kind"], f["severity"], **f["payload"])
