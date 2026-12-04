"""Zielfunktion der Instanz: P(Pass) statt Sharpe.

## Warum das schneller konvergiert

Sharpe ist eine **Verteilungsstatistik**. Der Standardfehler der Schaetzung ist
rund `1/sqrt(T)` in Jahren — acht Wochen Live ergeben +-2,5 auf dem gemessenen
Sharpe. Damit ist in der Projektlaufzeit keine Aussage ueber Alpha moeglich.

Die Challenge-Pass-Rate ist eine **Pfadstatistik**: sie haengt an der Form der
Renditeverteilung und an der kurzfristigen Abhaengigkeitsstruktur, nicht an der
Praezision des Mittelwerts. Beides laesst sich aus derselben kurzen Historie per
Block-Bootstrap schaetzen. Aus 200 Tagen Historie lassen sich 10.000 plausible
60-Tage-Pfade ziehen — und ueber die konvergiert P(Pass) sauber.

Das ist keine Erschleichung von Information: die Unsicherheit ueber den Drift
bleibt bestehen und schlaegt voll auf die Pass-Rate durch. Was der Bootstrap
liefert, ist die korrekte **Pfadverteilung bei gegebener Renditeverteilung** —
also genau die Groesse, die ueber eine absorbierende Schranke entscheidet und
die eine Punktschaetzung wie Sharpe gar nicht ausdruecken kann.

## Stationaerer Bootstrap statt iid-Ziehung

Gezogen werden Bloecke geometrischer Laenge (Politis/Romano 1994), nicht
einzelne Tage. Grund: Drawdowns sind Pfadereignisse und haengen an
Vola-Clustern und Autokorrelation. Eine iid-Ziehung zerstoert diese Struktur
(nachgewiesen in `tests/test_live.py` an der Autokorrelation der absoluten
Renditen). In welche Richtung sich das auf die Pass-Rate auswirkt, haengt von
der Serie ab — verlaesslich ist nur, dass die iid-Schaetzung eine andere
Verteilung beschreibt als die, in der das Konto tatsaechlich laeuft.

`mean_block` ist damit ein Modellparameter, kein Detail: zu klein glaettet die
Cluster weg, zu gross reduziert die Zahl effektiv unabhaengiger Ziehungen. 5
Tage ist fuer taegliche Krypto-Renditen ein vertretbarer Startwert.

## Die Groesse ist ein Optimum, kein Maximum

P(Pass) ist in der Positionsgroesse **unimodal**: zu klein erreicht das
Profit-Target nie, zu gross reisst die Drawdown-Grenze. `optimal_scale()` sucht
den Scheitelpunkt. Das ist die eigentliche Entscheidung im Prop-Handel — nicht
die Strategie, sondern ihre Groesse.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from src.prop.rules import BREAKOUT_5K_STEP1, PropRules, to_daily


def stationary_bootstrap(returns: np.ndarray, n_paths: int, horizon: int,
                         mean_block: float = 5.0, seed: int = 7) -> np.ndarray:
    """(n_paths, horizon)-Matrix gebootstrappter Renditen.

    Geometrische Blocklaenge mit Erwartungswert `mean_block`. Am Ende der
    Historie wird zyklisch umgebrochen — das ist die uebliche Konstruktion und
    haelt die Ziehung stationaer.
    """
    r = np.asarray(returns, dtype=float)
    r = r[np.isfinite(r)]
    n = len(r)
    if n < 10:
        raise ValueError(f"zu wenig Historie fuer Bootstrap: {n} Beobachtungen")

    rng = np.random.default_rng(seed)
    p = 1.0 / max(mean_block, 1.0)

    idx = np.empty((n_paths, horizon), dtype=np.int64)
    idx[:, 0] = rng.integers(0, n, size=n_paths)
    for t in range(1, horizon):
        newblock = rng.random(n_paths) < p
        cont = (idx[:, t - 1] + 1) % n
        idx[:, t] = np.where(newblock, rng.integers(0, n, size=n_paths), cont)
    return r[idx]


@dataclass
class ChallengeStats:
    scale: float
    p_pass: float
    p_bust: float
    p_open: float
    fitness: float
    median_days_to_pass: float
    p_bust_daily: float          # Anteil der Busts durch die Tagesgrenze
    exp_max_dd: float            # Median des maximalen Drawdowns ueber die Pfade
    n_paths: int
    horizon: int

    def line(self) -> str:
        return (f"scale x{self.scale:<5.2f} pass {self.p_pass:6.1%}  "
                f"bust {self.p_bust:6.1%} (davon Tag {self.p_bust_daily:4.0%})  "
                f"offen {self.p_open:6.1%}  fitness {self.fitness:+6.3f}  "
                f"medDD {self.exp_max_dd:5.1%}  Tage bis Pass "
                f"{self.median_days_to_pass:.0f}")


def _first_hit(mask: np.ndarray) -> np.ndarray:
    """Index des ersten True je Zeile, sonst Zeilenlaenge."""
    n = mask.shape[1]
    return np.where(mask.any(axis=1), mask.argmax(axis=1), n)


def simulate(paths: np.ndarray, scale: float, rules: PropRules,
             trailing: bool = True, lam: float = 1.0) -> ChallengeStats:
    """Challenge auf jedem Pfad durchspielen. Vektorisiert ueber Pfade.

    Es genuegt, den ersten Treffer jeder Bedingung zu bestimmen und das
    frueheste Ereignis zu nehmen: der Pfad vor dem ersten Ereignis ist von den
    anderen Bedingungen unberuehrt.
    """
    r = paths * scale
    eq = np.cumprod(1.0 + r, axis=1)
    peak = np.maximum.accumulate(eq, axis=1) if trailing else np.ones_like(eq)

    i_day = _first_hit(r <= -rules.daily_loss)
    i_dd = _first_hit((eq / peak - 1.0) <= -rules.max_drawdown)
    i_win = _first_hit((eq - 1.0) >= rules.profit_target)

    i_bust = np.minimum(i_day, i_dd)
    passed = i_win < i_bust
    busted = i_bust < i_win
    n_paths, horizon = paths.shape

    p_pass = float(passed.mean())
    p_bust = float(busted.mean())
    days = i_win[passed] + 1
    bust_daily = (i_day <= i_dd)[busted]

    # Max-DD bis zum Ereignis — ohne Abschneiden waere er von Pfaden verzerrt,
    # die laengst ausgeschieden sind.
    stop = np.minimum(np.minimum(i_bust, i_win), horizon - 1)
    dd_curve = eq / peak - 1.0
    med_dd = float(np.median([dd_curve[i, :s + 1].min() for i, s in enumerate(stop)]))

    return ChallengeStats(
        scale=float(scale), p_pass=p_pass, p_bust=p_bust,
        p_open=float(1.0 - p_pass - p_bust),
        fitness=float(p_pass - lam * p_bust),
        median_days_to_pass=float(np.median(days)) if len(days) else float("nan"),
        p_bust_daily=float(bust_daily.mean()) if busted.any() else 0.0,
        exp_max_dd=med_dd, n_paths=n_paths, horizon=horizon)


def evaluate(returns: pd.Series, rules: PropRules = BREAKOUT_5K_STEP1,
             scale: float = 1.0, horizon: int = 60, n_paths: int = 10_000,
             mean_block: float = 5.0, trailing: bool = True, lam: float = 1.0,
             seed: int = 7) -> ChallengeStats:
    """Eine Renditeserie gegen ein Prop-Regelwerk bewerten."""
    daily = to_daily(returns).dropna()
    paths = stationary_bootstrap(daily.to_numpy(), n_paths, horizon,
                                 mean_block, seed)
    return simulate(paths, scale, rules, trailing, lam)


def optimal_scale(returns: pd.Series, rules: PropRules = BREAKOUT_5K_STEP1,
                  horizon: int = 60, n_paths: int = 10_000,
                  scales: np.ndarray | None = None, mean_block: float = 5.0,
                  trailing: bool = True, lam: float = 1.0, seed: int = 7
                  ) -> tuple[ChallengeStats, list[ChallengeStats]]:
    """Groessensuche. Alle Kandidaten auf DENSELBEN Pfaden — sonst vergleicht
    man Ziehungsrauschen statt Groessen."""
    daily = to_daily(returns).dropna()
    paths = stationary_bootstrap(daily.to_numpy(), n_paths, horizon,
                                 mean_block, seed)
    grid = scales if scales is not None else np.round(np.arange(0.1, 4.01, 0.1), 2)
    curve = [simulate(paths, float(s), rules, trailing, lam) for s in grid]
    best = max(curve, key=lambda c: c.fitness)
    return best, curve


def report(returns: pd.Series, name: str = "",
           rules: PropRules = BREAKOUT_5K_STEP1, horizon: int = 60,
           n_paths: int = 10_000, lam: float = 1.0) -> ChallengeStats:
    best, curve = optimal_scale(returns, rules, horizon, n_paths, lam=lam)
    daily = to_daily(returns).dropna()
    ann = daily.mean() * 365
    vol = daily.std() * np.sqrt(365)

    line = "-" * 100
    print(line)
    print(f"PASS-RATE  {name or 'unbenannt'}  |  {rules.name}  |  "
          f"Horizont {horizon} Tage  |  {n_paths:,} Pfade")
    print(f"Historie: {len(daily)} Tage, {ann:+.1%} p.a., Vol {vol:.1%} p.a., "
          f"Sharpe {ann / vol if vol else 0:.2f}")
    print(f"Regeln: Target {rules.profit_target:.0%}, "
          f"Max-DD {rules.max_drawdown:.0%}, Daily-Loss {rules.daily_loss:.0%}")
    print(line)
    for c in curve:
        mark = "  <<< OPTIMUM" if c.scale == best.scale else ""
        print(c.line() + mark)
    print(line)
    print(f"Beste Groesse x{best.scale:.2f}: Pass {best.p_pass:.1%}, "
          f"Bust {best.p_bust:.1%}, Fitness {best.fitness:+.3f}")
    print(line)
    return best


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("csv", help="CSV mit Spalten date,ret (taegliche Renditen)")
    ap.add_argument("--col", default="ret")
    ap.add_argument("--horizon", type=int, default=60)
    ap.add_argument("--paths", type=int, default=10_000)
    ap.add_argument("--lam", type=float, default=1.0,
                    help="Gewicht des Busts in der Fitness")
    a = ap.parse_args()

    df = pd.read_csv(a.csv, parse_dates=[0], index_col=0)
    report(df[a.col], name=a.csv, horizon=a.horizon, n_paths=a.paths, lam=a.lam)
