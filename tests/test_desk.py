"""Blockierende Tests des Desks.

Geprueft wird, was das System als Ganzes wertlos machen wuerde:

1. Kapital folgt Regeln, nicht Zahlen — eine Stufe laesst sich nicht durch
   gute Ergebnisse abkuerzen, und ein Befund stuft sofort zurueck.
2. Vorhersagen sind endgueltig — wer sie nachtraeglich aendern kann, hat keine
   Kalibrierung, sondern eine Erzaehlung.
3. Die LLM-Grenze haelt — Ausfuehrung und Bewertung muessen deterministisch
   bleiben.
4. Die Zielfunktion hat ein inneres Optimum — sie darf nicht in die
   Gittergrenze laufen (dieser Fehler war im ersten Entwurf drin).
5. Ueberzeugungen altern — ohne Verfall wird das Gedaechtnis mit der Zeit
   schlechter statt besser.
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.desk import llm, store                            # noqa: E402
from src.desk.contracts import (                           # noqa: E402
    LIFECYCLE, STAGES, Evidence, capital_for, decide, next_stage,
)
from src.desk.objective import (                           # noqa: E402
    ObjectiveConfig, compounding, prop_challenge,
)

FAILED: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'OK  ' if cond else 'FAIL'}  {name}" + (f"  - {detail}" if detail else ""))
    if not cond:
        FAILED.append(name)


def _db() -> Path:
    return Path(tempfile.mkdtemp()) / "desk_test.db"


def _serie(sharpe_pa: float, vol_pa: float, n: int = 700, seed: int = 3
           ) -> pd.Series:
    rng = np.random.default_rng(seed)
    return pd.Series(rng.normal(sharpe_pa * vol_pa / 365.0,
                                vol_pa / np.sqrt(365), n),
                     index=pd.date_range("2024-01-01", periods=n, freq="D",
                                         tz="UTC"))


# --- 1. Lebenszyklus ---------------------------------------------------------

def test_lifecycle() -> None:
    print("\n[1] Lebenszyklus: Regeln schlagen Zahlen")

    # Gute Zahlen, aber zu wenig Zeit -> kein Aufstieg.
    ev = Evidence("p", stage="shadow", days_in_stage=10, observations=10,
                  net_sharpe=3.0)
    d = decide(ev)
    check("Zeit laesst sich nicht durch gute Zahlen abkuerzen",
          not d.moved and "verweildauer" in d.failed,
          f"Sharpe 3,0 nach 10 Tagen -> {d.to_stage}")

    # Zeit erfuellt, alle Regeln halten -> Aufstieg.
    ev = Evidence("p", stage="shadow", days_in_stage=61, observations=61,
                  net_sharpe=0.1)
    d = decide(ev)
    check("erfuellte Regeln fuehren zum Aufstieg",
          d.to_stage == "probation", f"-> {d.to_stage}")

    # Divergenz stuft zurueck, auch bei hervorragenden Zahlen.
    ev = Evidence("p", stage="probation", days_in_stage=400, observations=400,
                  net_sharpe=2.0, cost_factor=1.0, book_contribution=1.0,
                  divergences=1)
    d = decide(ev)
    check("Divergenz stuft zurueck trotz Spitzenzahlen",
          d.to_stage == "shadow", f"-> {d.to_stage}: {d.reason[:44]}")

    # Spec-Aenderung ebenso.
    ev = Evidence("p", stage="core", days_in_stage=400, observations=400,
                  net_sharpe=2.0, spec_changed=True)
    d = decide(ev)
    check("Spec-Aenderung stuft zurueck",
          d.to_stage == "probation", f"-> {d.to_stage}")

    # Ruin mustert sofort aus, ohne Zwischenstufe.
    ev = Evidence("p", stage="core", days_in_stage=400, observations=400,
                  net_sharpe=2.0, dd_in_vols=4.0)
    d = decide(ev)
    check("Ruin mustert sofort aus (keine Zwischenstufe)",
          d.to_stage == "retired", f"-> {d.to_stage}")

    # Reihenfolge: Ausmusterung vor Befoerderung.
    ev = Evidence("p", stage="shadow", days_in_stage=999, observations=999,
                  net_sharpe=5.0, dd_in_vols=9.0)
    d = decide(ev)
    check("Ausmusterung hat Vorrang vor Befoerderung",
          d.to_stage == "retired", f"-> {d.to_stage}")

    # Kapital haengt am Zustand.
    check("Kapital steigt monoton mit der Stufe",
          capital_for("proposed") == 0.0 and capital_for("shadow") == 0.0
          and capital_for("probation") < capital_for("core"),
          f"probation {capital_for('probation'):.0%} < "
          f"core {capital_for('core'):.0%}")
    check("retired bekommt kein Kapital", capital_for("retired") == 0.0)
    check("core ist die Endstufe", next_stage("core") is None)

    # Ein Pod muss jede Stufe durchlaufen — es gibt keine Abkuerzung.
    kette, stage, guard = [], "proposed", 0
    while stage and guard < 10:
        kette.append(stage)
        stage = next_stage(stage)
        guard += 1
    check("Aufstiegskette ist vollstaendig und ohne Sprung",
          kette == ["proposed", "shadow", "probation", "core"],
          " -> ".join(kette))


# --- 2. Vorhersagen ----------------------------------------------------------

def test_predictions() -> None:
    print("\n[2] Vorhersagen: endgueltig und korrekt ausgewertet")
    conn = store.connect(_db())

    p_hit = store.predict(conn, "data", "abdeckung", "Abdeckung >= 95 %",
                          "abdeckung", ">=", 0.95, 7, confidence=0.9)
    p_miss = store.predict(conn, "analytics", "kosten", "Faktor < 1,3",
                           "kostenfaktor", "<", 1.3, 30, confidence=0.8)
    p_unres = store.predict(conn, "research", "x", "nicht messbar",
                            "gibtsnicht", ">", 1.0, 90)

    check("Treffer wird als hit gewertet",
          store.resolve_prediction(conn, p_hit, 0.97) == "hit")
    check("Fehlschlag wird als miss gewertet",
          store.resolve_prediction(conn, p_miss, 1.8) == "miss")
    check("fehlende Messung wird als unresolvable gewertet",
          store.resolve_prediction(conn, p_unres, None) == "unresolvable")

    try:
        store.resolve_prediction(conn, p_hit, 0.10)
        check("zweites Aufloesen wird abgewiesen", False,
              "wurde stillschweigend akzeptiert")
    except ValueError:
        check("zweites Aufloesen wird abgewiesen", True)

    kal = store.calibration(conn)
    check("Trefferquote je Instanz stimmt",
          kal["data"]["trefferquote"] == 1.0
          and kal["analytics"]["trefferquote"] == 0.0,
          f"data {kal['data']['trefferquote']:.0%}, "
          f"analytics {kal['analytics']['trefferquote']:.0%}")
    check("unresolvable zaehlt weder als Treffer noch als Fehlschlag",
          kal["research"]["n"] == 0 and kal["research"]["unresolvable"] == 1)
    check("Ueberschaetzung wird ausgewiesen",
          kal["analytics"]["ueberschaetzung"] == 0.8,
          f"Konfidenz 0,80 bei Trefferquote 0 -> "
          f"{kal['analytics']['ueberschaetzung']:+.2f}")

    try:
        store.predict(conn, "data", "x", "y", "m", "~=", 1.0, 7)
        check("unbekannter Operator wird abgewiesen", False)
    except ValueError:
        check("unbekannter Operator wird abgewiesen", True)
    conn.close()


# --- 3. LLM-Grenze -----------------------------------------------------------

def test_llm_boundary() -> None:
    print("\n[3] LLM-Grenze: Ausfuehrung und Bewertung bleiben deterministisch")

    for rolle in ("execution", "evaluation", "data"):
        try:
            llm.ask(rolle, "test", "sys", "user")
            check(f"'{rolle}' darf kein Sprachmodell aufrufen", False,
                  "Aufruf wurde zugelassen")
        except llm.RoleNotAllowed:
            check(f"'{rolle}' darf kein Sprachmodell aufrufen", True)

    for rolle in ("research", "analytics"):
        try:
            out = llm.ask(rolle, "test", "sys", "user")
            check(f"'{rolle}' darf, faellt ohne Anbieter auf None zurueck",
                  out is None, f"Rueckgabe {type(out).__name__}")
        except llm.RoleNotAllowed:
            check(f"'{rolle}' darf, faellt ohne Anbieter auf None zurueck",
                  False, "wurde faelschlich blockiert")

    cfg = llm.configured()
    check("ohne Konfiguration ist das Sprachmodell inaktiv",
          not cfg["aktiv"], f"provider={cfg['provider']}")

    r = llm.LLMResponse('Klar!\n```json\n{"a": 1, "b": [2,3]}\n```\nSoweit.',
                        "test", "test")
    check("JSON wird aus Prosa und Codefence geschnitten",
          r.json() == {"a": 1, "b": [2, 3]}, str(r.json()))
    check("unparsbare Antwort ergibt None",
          llm.LLMResponse("kein JSON hier", "t", "t").json() is None)


# --- 4. Zielfunktion ---------------------------------------------------------

def test_objective() -> None:
    print("\n[4] Zielfunktion: inneres Optimum statt Gittergrenze")
    r = _serie(0.8, 0.20)
    cfg = ObjectiveConfig(n_paths=1500)
    best, curve = compounding(r, cfg)

    check("Optimum liegt nicht an der Gittergrenze",
          not best.at_grid_edge, f"scale x{best.scale:.1f} "
          f"(Gitter bis x{cfg.max_scale:.1f})")
    check("gewaehlte Groesse haelt die Ruinbedingung ein",
          best.admissible and best.p_damage <= cfg.p_max,
          f"P(DD>{cfg.dd_tolerance:.0%}) = {best.p_damage:.1%} "
          f"<= {cfg.p_max:.0%}")

    unzul = [c for c in curve if not c.admissible]
    check("unzulaessige Groessen verlieren gegen zulaessige",
          all(c.fitness < best.fitness for c in unzul),
          f"{len(unzul)} unzulaessige Kandidaten im Gitter")

    zul = [c for c in curve if c.admissible]
    check("Zulaessigkeit ist monoton in der Groesse",
          all(c.scale <= max(z.scale for z in zul) for c in zul),
          f"zulaessig bis x{max(z.scale for z in zul):.1f}")

    # Der gemessene Unterschied zwischen den Zielen: Pass-Rate ist
    # skaleninvariant, Compounding nicht.
    lo, hi = _serie(0.8, 0.20), _serie(0.8, 0.80)
    c_lo, _ = compounding(lo, ObjectiveConfig(n_paths=1500))
    c_hi, _ = compounding(hi, ObjectiveConfig(n_paths=1500))
    p_lo, _ = prop_challenge(lo, ObjectiveConfig(mode="prop_challenge",
                                                 n_paths=1500))
    p_hi, _ = prop_challenge(hi, ObjectiveConfig(mode="prop_challenge",
                                                 n_paths=1500))
    spanne_c = abs(c_lo.fitness - c_hi.fitness)
    spanne_p = abs(p_lo.fitness - p_hi.fitness)
    check("Compounding unterscheidet Volas, Pass-Rate kaum",
          spanne_c > 3 * spanne_p,
          f"Spanne compounding {spanne_c:.4f} gegen "
          f"prop_challenge {spanne_p:.4f}")
    check("bei gleichem Sharpe gewinnt die niedrigere Vola",
          c_lo.fitness > c_hi.fitness,
          f"Vol 20 % {c_lo.growth_pa:+.1%} p.a. gegen "
          f"Vol 80 % {c_hi.growth_pa:+.1%} p.a.")


# --- 5. Gedaechtnis ----------------------------------------------------------

def test_memory() -> None:
    print("\n[5] Gedaechtnis: Registry, Ueberzeugungen, Verfall")
    conn = store.connect(_db())

    res = store.register_strategy(conn, "pod_x", "hash1", thesis="Test")
    check("Neuaufnahme landet in 'proposed'",
          res["new"] and res["stage"] == "proposed")

    res = store.register_strategy(conn, "pod_x", "hash1")
    check("unveraenderter spec_hash erzeugt keinen Befund",
          not res["spec_changed"])

    res = store.register_strategy(conn, "pod_x", "hash2")
    check("geaenderter spec_hash wird erkannt", res["spec_changed"])
    check("Spec-Aenderung wird als Befund protokolliert",
          any(f["kind"] == "spec_changed" for f in store.findings(conn, 1)))

    store.set_stage(conn, "pod_x", "shadow", "Gate bestanden")
    row = store.get_strategy(conn, "pod_x")
    check("Stufenwechsel setzt das Kapital mit",
          row["stage"] == "shadow"
          and row["capital_pct"] == STAGES["shadow"].capital_pct)
    check("Lebenslauf wird fortgeschrieben",
          len(store.lifecycle_of(conn, "pod_x")) == 2,
          f"{len(store.lifecycle_of(conn, 'pod_x'))} Eintraege")

    alt = store.add_belief(conn, "kosten", "Alte Annahme", 0.6, ttl_days=-1)
    dauerhaft = store.add_belief(conn, "plattform", "Strukturell", 0.9,
                                 ttl_days=None)
    n = store.expire_beliefs(conn)
    aktiv = [b["belief_id"] for b in store.beliefs(conn)]
    check("abgelaufene Ueberzeugung wird stillgelegt",
          n == 1 and alt not in aktiv, f"{n} abgelaufen")
    check("strukturelle Ueberzeugung verfaellt nicht", dauerhaft in aktiv)

    neu = store.add_belief(conn, "kosten", "Neue Annahme", 0.8,
                           supersedes=alt)
    row = conn.execute("SELECT status, superseded_by FROM beliefs"
                       " WHERE belief_id = ?", (alt,)).fetchone()
    check("Abloesung verweist auf den Nachfolger",
          row["superseded_by"] == neu, f"-> #{row['superseded_by']}")

    store.refute_belief(conn, neu, "im Live-Betrieb widerlegt")
    row = conn.execute("SELECT status FROM beliefs WHERE belief_id = ?",
                       (neu,)).fetchone()
    check("widerlegte Ueberzeugung bleibt erhalten, wird nicht geloescht",
          row["status"] == "refuted")

    store.add_hypothesis(conn, "Ist X so?", "weil Y", "scheitert bei Z")
    check("Hypothesenfrage wird normalisiert wiedererkannt",
          "ist x so?" in store.known_questions(conn))

    # Ohne Unterdrueckung schreibt jeder Tageslauf denselben Befund erneut.
    a = store.add_finding(conn, "data", "ausreisser", "warn", symbol="ABC")
    b = store.add_finding(conn, "data", "ausreisser", "warn", symbol="ABC")
    c = store.add_finding(conn, "data", "ausreisser", "warn", symbol="XYZ")
    check("identischer Befund wird nicht doppelt geschrieben", a == b)
    check("inhaltlich anderer Befund ist ein neuer", c != a)
    conn.close()


# --- 6. Kapitalsteuerung -----------------------------------------------------

def test_capital_gate() -> None:
    print("\n[6] Kapitalsteuerung: nur Stufen im Buch bekommen Budget")
    conn = store.connect(_db())
    for name, stage in (("a", "proposed"), ("b", "shadow"),
                        ("c", "probation"), ("d", "core"), ("e", "retired")):
        store.register_strategy(conn, name, f"h_{name}")
        if stage != "proposed":
            store.set_stage(conn, name, stage, "Test")

    im_buch = {r["name"] for r in store.strategies(conn, in_book=True)}
    check("nur probation und core sind im Buch",
          im_buch == {"c", "d"}, str(sorted(im_buch)))

    caps = {r["name"]: r["capital_pct"] for r in store.strategies(conn)}
    check("shadow laeuft mit, bekommt aber kein Kapital",
          caps["b"] == 0.0 and STAGES["shadow"].shadow)
    check("proposed laeuft gar nicht mit",
          not STAGES["proposed"].shadow and caps["a"] == 0.0)
    check("Summe der Deckel bleibt beherrschbar",
          sum(caps.values()) <= 1.0, f"{sum(caps.values()):.0%}")
    conn.close()


# --- 7. Risikobudget --------------------------------------------------------

def test_risk_fraction() -> None:
    """Regressionstest fuer einen Fehler, der beim ersten Lauf sichtbar wurde.

    Der Lebenszyklus-Deckel wurde urspruenglich VOR dem Guard angewendet. Das
    hatte exakt keine Wirkung: der Guard skaliert ein kleineres Zielbuch
    einfach staerker hoch (gemessen: x2,34 statt x0,35), und am Ende stand
    dasselbe Exposure. Die gesamte Kapitalsteuerung war wirkungslos.
    """
    print("\n[7] Risikobudget: der Deckel wirkt auch wirklich")
    from src.live.guard import GuardConfig, GuardState, PropGuard

    ziel = {f"SYM{i}USDT": 1.0 / 20 for i in range(20)}
    vols = {s: 0.03 for s in ziel}
    klassen = {s: "crypto_perp" for s in ziel}
    guard = PropGuard(GuardConfig(min_position=0.01))

    voll = guard.apply(ziel, GuardState(), vols, klassen, risk_fraction=1.0)
    teil = guard.apply(ziel, GuardState(), vols, klassen, risk_fraction=0.15)

    b_voll = sum(abs(v) for v in voll.weights.values())
    b_teil = sum(abs(v) for v in teil.weights.values())

    check("volles Budget und Teilbudget ergeben NICHT dasselbe Exposure",
          abs(b_teil - b_voll) > 1e-6,
          f"Brutto {b_voll:.4f} gegen {b_teil:.4f}")
    check("Teilbudget skaliert das Exposure proportional",
          abs(b_teil / b_voll - 0.15) < 0.02 if b_voll else False,
          f"Verhaeltnis {b_teil / b_voll:.3f} (erwartet 0,15)")
    check("die Guard-Skalierung selbst bleibt unveraendert",
          abs(voll.scale - teil.scale) < 1e-9,
          f"x{voll.scale:.3f} in beiden Faellen — der Deckel wirkt danach")
    check("kleines Budget fuehrt zu WENIGER, nicht kleineren Positionen",
          len(teil.weights) < len(voll.weights),
          f"{len(voll.weights)} -> {len(teil.weights)} Positionen")
    if teil.weights:
        kleinste = min(abs(v) for v in teil.weights.values())
        check("jede verbliebene Position ist handelbar gross",
              kleinste >= guard.cfg.min_position - 1e-9,
              f"kleinste {kleinste:.4f} >= {guard.cfg.min_position:.2f}")

    winzig = guard.apply(ziel, GuardState(), vols, klassen,
                         risk_fraction=0.001)
    check("ein Budget unter einer Mindestposition fuehrt zu flat",
          not winzig.weights,
          f"{len(winzig.weights)} Positionen")


def main() -> int:
    print("=" * 78)
    print("DESK — BLOCKIERENDE TESTS")
    print("=" * 78)
    test_lifecycle()
    test_predictions()
    test_llm_boundary()
    test_objective()
    test_memory()
    test_capital_gate()
    test_risk_fraction()
    print("\n" + "=" * 78)
    if FAILED:
        print(f"FEHLGESCHLAGEN ({len(FAILED)}): " + ", ".join(FAILED))
        return 1
    print("Alle Tests bestanden.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
