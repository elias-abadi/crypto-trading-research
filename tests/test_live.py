"""Blockierende Tests der Live-Instanz.

Drei Dinge werden geprueft, und zwar genau die drei, deren Bruch den ganzen
Live-Test wertlos machen wuerde:

1. Entscheidung vor Ergebnis — kein Signal darf auf seiner eigenen Bar wirken.
2. Die Schranken halten — der Guard darf kein Buch durchlassen, das ein
   k-Sigma-Tag ueber die Tagesgrenze traegt.
3. Der Bootstrap zerstoert die Abhaengigkeitsstruktur nicht.
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.live import ledger, passrate                      # noqa: E402
from src.live.guard import GuardConfig, GuardState, PropGuard, day_key  # noqa: E402
from src.live.pods.base import Pod, PodContext             # noqa: E402
from src.prop.rules import BREAKOUT_5K_STEP1               # noqa: E402

FAILED: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'OK  ' if cond else 'FAIL'}  {name}" + (f"  — {detail}" if detail else ""))
    if not cond:
        FAILED.append(name)


# --- 1. Ledger ---------------------------------------------------------------

def test_ledger() -> None:
    print("\n[1] Ledger: Entscheidung vor Ergebnis, Nettung, Integritaet")
    db = Path(tempfile.mkdtemp()) / "live_test.db"
    conn = ledger.connect(db)

    ledger.register_pod(conn, "pod_a", "hash_a", "crypto_perp", status="live")
    ledger.register_pod(conn, "pod_b", "hash_b", "crypto_perp", status="live")

    days = pd.date_range("2026-01-01", periods=4, freq="D", tz="UTC")

    # Lookahead muss hart scheitern.
    try:
        ledger.record_signal(conn, "pod_a", days[0], days[0], {"BTCUSDT": 1.0})
        check("Signal auf eigener Bar wird abgelehnt", False)
    except ValueError:
        check("Signal auf eigener Bar wird abgelehnt", True)

    ledger.record_signal(conn, "pod_a", days[0], days[1], {"BTCUSDT": 1.0})
    ledger.record_signal(conn, "pod_b", days[0], days[1], {"BTCUSDT": -1.0, "SOLUSDT": 1.0})
    ledger.set_allocation(conn, days[0], {"pod_a": 0.5, "pod_b": 0.5}, "test")

    # Auf Bar 0 darf noch nichts im Markt stehen.
    check("keine Position vor effective_from",
          ledger.effective_weights(conn, "pod_a", days[0]) == {})
    check("Position ab effective_from",
          ledger.effective_weights(conn, "pod_a", days[1]) == {"BTCUSDT": 1.0})

    # Nettung: pod_a long BTC, pod_b short BTC, je 50 % -> BTC netto flat.
    book = ledger.effective_allocation_weights(conn, "", days[1])
    check("Nettung im Buch loescht gegenlaeufige Positionen",
          "BTCUSDT" not in book and abs(book.get("SOLUSDT", 0) - 0.5) < 1e-9,
          f"Buch = {book}")

    classes = {"BTCUSDT": "crypto_perp", "SOLUSDT": "crypto_perp"}
    ledger.mark_bar(conn, days[0], pd.Series({"BTCUSDT": 0.05, "SOLUSDT": 0.10}), classes)
    marks = {m.pod: m for m in
             ledger.mark_bar(conn, days[1],
                             pd.Series({"BTCUSDT": 0.02, "SOLUSDT": -0.01}), classes)}

    check("Bar 0 ohne Position ergibt keine Rendite",
          abs(ledger.curve(conn, "pod_a").iloc[0]) < 1e-12)
    check("pod_a verdient Bar 1 brutto 2 %",
          abs(marks["pod_a"].gross_ret - 0.02) < 1e-9,
          f"{marks['pod_a'].gross_ret:.4f}")
    # Zwei Kostenarten: Umschlag (6 bp auf 1.0 gehandelt) plus Haltekosten
    # (3,3 bp/Tag auf 1.0 offen). Die zweite trifft auch, wer nicht handelt.
    erwartet = 1.0 * 6 / 10_000 + 1.0 * 3.3 / 10_000
    check("Umschlag- UND Haltekosten gebucht",
          abs(marks["pod_a"].cost - erwartet) < 1e-9,
          f"{marks['pod_a'].cost:.6f} erwartet {erwartet:.6f}")

    # Haltekosten ohne jeden Handel: dritte Bar, Gewichte unveraendert.
    ledger.mark_bar(conn, days[2], pd.Series({"BTCUSDT": 0.0, "SOLUSDT": 0.0}),
                    classes)
    m2 = {m.pod: m for m in ledger.mark_bar(
        conn, days[3], pd.Series({"BTCUSDT": 0.0, "SOLUSDT": 0.0}), classes)}
    check("Haltekosten fallen auch ohne Umschlag an",
          m2["pod_a"].turnover == 0 and abs(m2["pod_a"].cost - 3.3e-4) < 1e-9,
          f"Umschlag {m2['pod_a'].turnover}, Kosten {m2['pod_a'].cost:.6f}")
    check("Buch handelt weniger als die Summe der Pods",
          marks[ledger.BOOK].turnover < marks["pod_a"].turnover + marks["pod_b"].turnover,
          f"Buch {marks[ledger.BOOK].turnover:.2f} vs "
          f"{marks['pod_a'].turnover + marks['pod_b'].turnover:.2f}")

    # Unveraenderlichkeit
    try:
        ledger.record_signal(conn, "pod_a", days[0], days[1], {"BTCUSDT": 0.5})
        check("Aenderung einer Entscheidung wird abgelehnt", False)
    except ValueError:
        check("Aenderung einer Entscheidung wird abgelehnt", True)
    check("identischer Wiederholungslauf ist idempotent",
          bool(ledger.record_signal(conn, "pod_a", days[0], days[1], {"BTCUSDT": 1.0})))
    check("Hash-Kette intakt", ledger.verify(conn) == [])

    conn.execute("UPDATE signals SET weights_json = '{\"BTCUSDT\":9.0}' WHERE pod='pod_a'")
    check("Manipulation wird erkannt", len(ledger.verify(conn)) > 0)
    conn.close()


# --- 2. Guard ----------------------------------------------------------------

def test_guard() -> None:
    print("\n[2] Guard: Schranken, Tagesgrenze, Kill-Switch")
    g = PropGuard(GuardConfig(rules=BREAKOUT_5K_STEP1))
    classes = {"BTCUSDT": "crypto_perp", "SOLUSDT": "crypto_perp",
               "DOGEUSDT": "crypto_perp"}
    vols = {"BTCUSDT": 0.03, "SOLUSDT": 0.06, "DOGEUSDT": 0.08}
    target = {"BTCUSDT": 0.4, "SOLUSDT": -0.3, "DOGEUSDT": 0.3}

    check("00:30 UTC trennt die Handelstage",
          day_key(pd.Timestamp("2026-01-02 00:15", tz="UTC")) == "2026-01-01"
          and day_key(pd.Timestamp("2026-01-02 00:45", tz="UTC")) == "2026-01-02")

    fresh = GuardState()
    res = g.apply(target, fresh, vols, classes)
    worst = res.exante_vol_day * res.scale * g.cfg.sigma_day
    check("frisches Konto handelt", res.scale > 0, f"x{res.scale:.2f}")
    check(f"{g.cfg.sigma_day}-Sigma-Tag passt in die Tagesgrenze",
          worst <= BREAKOUT_5K_STEP1.daily_loss + 1e-9,
          f"{worst:.2%} vs {BREAKOUT_5K_STEP1.daily_loss:.2%}")

    # Konto 4 % im Minus vom Hoch: DD-Raum 2 % von 6 %.
    hurt = GuardState(equity=0.96, peak=1.0, day_start_equity=0.96, day=day_key(pd.Timestamp.utcnow()))
    res_hurt = g.apply(target, hurt, vols, classes)
    check("naeher an der Schranke wird kleiner gehandelt",
          res_hurt.scale < res.scale,
          f"x{res_hurt.scale:.2f} < x{res.scale:.2f}")

    dead = GuardState(equity=0.945, peak=1.0, day_start_equity=0.945)
    res_dead = g.apply(target, dead, vols, classes)
    check("Kill-Switch bei < 15 % Restraum",
          res_dead.weights == {} and res_dead.binding == "kill_switch")

    # Genug Altcoins, dass die Klassengrenze vor `max_name` bindet:
    # 8 x 0.35 = 2.8 Brutto gegen ein Limit von 2.0.
    alts = {f"ALT{i}USDT": 1.0 for i in range(8)}
    alt_classes = {s: "crypto_perp" for s in alts}
    alt_vols = {s: 0.05 for s in alts}
    res_big = g.apply(alts, GuardState(), alt_vols, alt_classes)
    check("Altcoin-Hebelgrenze greift vor der Groessensteuerung",
          any("class_cap crypto_alt" in a for a in res_big.actions),
          "; ".join(res_big.actions))
    check("Positionsgrenze je Symbol greift",
          any("max_name" in a for a in res_big.actions))
    gross = sum(abs(v) for v in res_big.weights.values())
    check("Bruttogrenze haelt", gross <= g.cfg.max_gross + 1e-6, f"{gross:.2f}")


# --- 3. Pass-Rate ------------------------------------------------------------

def test_passrate() -> None:
    print("\n[3] Pass-Rate: Bootstrap, Optimum, Monotonie")
    rng = np.random.default_rng(0)
    n = 400
    idx = pd.date_range("2025-01-01", periods=n, freq="D", tz="UTC")

    # Vola-Cluster: GARCH-artig, damit der Blockbootstrap etwas zu erhalten hat.
    vol = np.empty(n)
    vol[0] = 0.02
    shock = rng.standard_normal(n)
    for t in range(1, n):
        vol[t] = np.sqrt(0.00002 + 0.10 * (vol[t - 1] * shock[t - 1]) ** 2
                         + 0.85 * vol[t - 1] ** 2)
    good = pd.Series(0.0012 + vol * shock, index=idx)

    paths = passrate.stationary_bootstrap(good.to_numpy(), 2000, 60, mean_block=5.0)
    check("Bootstrap liefert die richtige Form", paths.shape == (2000, 60))
    check("Bootstrap erhaelt die Verteilungsbreite",
          abs(paths.std() / good.std() - 1) < 0.15,
          f"{paths.std():.4f} vs {good.std():.4f}")
    # Der Punkt des Blockbootstraps ist die Erhaltung der Vola-Cluster. Gemessen
    # wird das an der Autokorrelation der absoluten Renditen — iid zerstoert sie.
    def acf1_abs(x: np.ndarray) -> float:
        a = np.abs(x - x.mean(axis=-1, keepdims=True))
        a = a - a.mean(axis=-1, keepdims=True)
        num = (a[..., 1:] * a[..., :-1]).sum(axis=-1)
        den = (a ** 2).sum(axis=-1)
        return float(np.mean(num / np.where(den == 0, np.nan, den)))

    # Gemessen an langen Pfaden: bei 60 Beobachtungen verdeckt der
    # Kleinstichproben-Bias der ACF (~ -1/n) den Effekt. Geprueft wird die
    # Eigenschaft des Samplers, nicht die der Challenge-Laenge.
    long_block = passrate.stationary_bootstrap(good.to_numpy(), 500, 500, mean_block=5.0)
    long_iid = passrate.stationary_bootstrap(good.to_numpy(), 500, 500, mean_block=1.0)
    acf_orig = acf1_abs(good.to_numpy())
    acf_block, acf_iid = acf1_abs(long_block), acf1_abs(long_iid)
    check("Blockziehung erhaelt die Vola-Cluster",
          acf_block > 0.6 * acf_orig, f"{acf_block:.3f} vs Original {acf_orig:.3f}")
    check("iid-Ziehung zerstoert sie",
          abs(acf_iid) < 0.2 * acf_orig,
          f"iid {acf_iid:.3f} | Block {acf_block:.3f} | Original {acf_orig:.3f}")

    best, curve = passrate.optimal_scale(good, horizon=60, n_paths=3000)
    check("Optimum ist ein Scheitelpunkt, kein Rand",
          curve[0].fitness < best.fitness and curve[-1].fitness < best.fitness,
          f"x{best.scale:.1f}: pass {best.p_pass:.1%}, bust {best.p_bust:.1%}")
    # Bei maximaler Groesse wird die Challenge zum Muenzwurf: hohe Bust-Rate,
    # aber eben auch hohe Pass-Rate, weil das Target am ersten Tag fallen kann.
    # Genau deshalb ist P(Pass) allein (lambda=0) eine untaugliche Zielfunktion.
    check("Bust-Rate waechst mit der Groesse",
          curve[-1].p_bust > best.p_bust + 0.2,
          f"x{curve[-1].scale:.1f}: {curve[-1].p_bust:.1%} vs "
          f"x{best.scale:.1f}: {best.p_bust:.1%}")
    check("maximale Groesse hat negative Fitness",
          curve[-1].fitness < 0,
          f"pass {curve[-1].p_pass:.1%} / bust {curve[-1].p_bust:.1%} "
          f"= {curve[-1].fitness:+.3f}")

    bad = pd.Series(-0.0015 + 0.02 * rng.standard_normal(n), index=idx)
    best_bad, _ = passrate.optimal_scale(bad, horizon=60, n_paths=3000)
    check("Verlierer bekommt keine positive Fitness",
          best_bad.fitness <= 0, f"{best_bad.fitness:+.3f}")


# --- 4. Pod-Vertrag ----------------------------------------------------------

def test_pod() -> None:
    print("\n[4] Pod-Vertrag: Brutto 1.0, Marktneutralitaet, Einfrieren")

    class Dummy(Pod):
        name = "dummy"
        market_neutral = True
        quantile = 0.34
        min_breadth = 3

        def signal(self, ctx: PodContext) -> pd.Series:
            return pd.Series({"A": 3.0, "B": 2.0, "C": 1.0,
                              "X": 3.0, "Y": 2.0, "Z": 1.0})

    ctx = PodContext(as_of=pd.Timestamp("2026-01-01", tz="UTC"),
                     history=lambda *a, **k: pd.DataFrame(),
                     symbols=list("ABCXYZ"),
                     classes={"A": "k1", "B": "k1", "C": "k1",
                              "X": "k2", "Y": "k2", "Z": "k2"})
    w = Dummy().target_weights(ctx)
    check("Brutto ist 1.0", abs(sum(abs(v) for v in w.values()) - 1.0) < 1e-9)
    check("je Klasse netto null (marktneutral)",
          abs(w.get("A", 0) + w.get("B", 0) + w.get("C", 0)) < 1e-9
          and abs(w.get("X", 0) + w.get("Y", 0) + w.get("Z", 0)) < 1e-9,
          f"{ {k: round(v, 3) for k, v in w.items()} }")
    check("spec_hash ist stabil", Dummy.spec_hash() == Dummy.spec_hash())

    # Regression: ein gepegtes Produkt mit fast null Vola darf den Pod nicht
    # uebernehmen. Ohne Untergrenze bekam USDCUSDT (0,81 % Jahresvola) das
    # Hundertfache an Gewicht und war die einzige Position im Buch.
    from src.live.pods.crypto_tsmom import CryptoTsmomPod

    rng = np.random.default_rng(3)
    n = 400
    idx = pd.date_range("2025-01-01", periods=n, freq="D", tz="UTC")
    normal = {f"C{i}": 100 * np.cumprod(1 + 0.04 * rng.standard_normal(n))
              for i in range(10)}
    pegged = 1 + 0.00005 * np.cumsum(rng.standard_normal(n))   # quasi konstant
    prices = pd.DataFrame({**normal, "PEG": pegged}, index=idx)

    ctx2 = PodContext(as_of=idx[-1],
                      history=lambda f, lookback=None: (
                          prices.tail(lookback) if lookback else prices),
                      symbols=list(prices.columns),
                      classes={s: "crypto_perp" for s in prices.columns},
                      meta={"features": ("close",)})
    w2 = CryptoTsmomPod().target_weights(ctx2)
    peg_share = abs(w2.get("PEG", 0.0))
    check("Vola-Untergrenze verhindert Uebernahme durch gepegtes Produkt",
          peg_share < 0.35,
          f"PEG haelt {peg_share:.1%} von {len(w2)} Positionen")


if __name__ == "__main__":
    print("=" * 78)
    print("LIVE-INSTANZ — blockierende Tests")
    print("=" * 78)
    test_ledger()
    test_guard()
    test_passrate()
    test_pod()
    print("\n" + "=" * 78)
    if FAILED:
        print(f"{len(FAILED)} FEHLGESCHLAGEN: {', '.join(FAILED)}")
        sys.exit(1)
    print("Alle Tests gruen.")
