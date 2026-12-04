"""Die Zielfunktion — und warum die bisherige die falsche war.

## Zwei Ziele, und der Unterschied liegt woanders als erwartet

Das System hat bisher auf `P(Pass) - lambda * P(Bust)` optimiert: die
Wahrscheinlichkeit, eine Prop-Challenge zu bestehen. Das ist die richtige
Groesse fuer *eine Challenge* mit fester Frist. Fuer ein Buch, das ueber Jahre
laufen soll, ist es die falsche.

Die naheliegende Vermutung war, dass sich das in der **Groesse** zeigt — dass
die Pass-Rate zu aggressiv hebelt. Nachgemessen (drei Serien, stationaerer
Bootstrap, 4.000 Pfade) stimmt das nicht: beide Ziele landen bei nahezu
derselben Groesse. Der Unterschied steckt in der **Rangfolge zwischen
Strategien**, und dort ist er deutlich.

Die Pass-Rate ist naeherungsweise **skaleninvariant**. Sie skaliert jede Serie
auf dieselbe Risikoform und ist danach blind gegenueber der Vola: bei gleichem
Sharpe bekommt eine Strategie mit 20 % Jahresvola praktisch dieselbe Bewertung
wie eine mit 80 %.

    Serie (gleicher Sharpe 0,8)   Pass-Rate-Fitness   Compounding-Wachstum
    Vol 20 %                            0,3027               19,2 % p.a.
    Vol 40 %                            0,3027               16,4 % p.a.
    Vol 80 %                            0,2938               10,8 % p.a.
    Spanne                              0,0090                8,4 Punkte

Beim Aufzinsen verschwindet die Vola nicht durch Skalierung — der Varianzdrag
bleibt, und er frisst bei gleichem Sharpe ueber die Haelfte des Wachstums. Ein
Auswahlverfahren auf Basis der Pass-Rate sieht diesen Unterschied nicht und
waehlt zwischen den drei Serien praktisch per Muenzwurf. Genau das ist der
Grund, die Zielfunktion zu wechseln: nicht weil sie andere Groessen liefert,
sondern weil sie andere STRATEGIEN auswaehlt.

## Was hier optimiert wird

    zulaessig(s) :=  P(maxDD > dd_toleranz | Groesse s)  <=  p_max
    scale*       =  groesste zulaessige Groesse
    fitness      =  Median(Wachstum p.a.) bei scale*

Der Ruin steht als **harte Nebenbedingung** da, nicht als Abzug. Der erste
Entwurf dieses Moduls hatte ihn als Strafterm `- lambda * P(Schaden)`, und das
war falsch: bei einer Strategie mit moderater Vola wird die Toleranz nie
erreicht, die Strafe ist null, und das Median-Wachstum steigt monoton mit der
Hebelung. Die Zielfunktion hatte damit gar kein inneres Optimum — sie lief in
die Gittergrenze und haette jede Groesse gerechtfertigt, die man ihr erlaubt.
Genau der Fehler, gegen den dieses Modul geschrieben wurde.

Mit der Nebenbedingung ist das Optimum wohldefiniert: die groesste Groesse, die
die Ruinbedingung noch einhaelt. Damit wird auch der richtige Vergleich
zwischen Strategien moeglich — *wieviel Wachstum liefert sie, wenn beide auf
dasselbe Ruinrisiko gestellt werden*. Eine Strategie mit gleichem Sharpe, aber
halber Vola darf doppelt so gross laufen und gewinnt diesen Vergleich. Das ist
kein Rechentrick, sondern dieselbe Einsicht, die im Prop-Kontext schon
festgehalten wurde: niedrige Vola ist Hebelspielraum.

Median statt Mittelwert, weil geometrisches Wachstum multiplikativ ist: der
Mittelwert des Endvermoegens wird von wenigen Gluecks-Pfaden dominiert, die
niemand erlebt. Der Median-Pfad ist der, den man tatsaechlich bekommt.

## Beide Modi bleiben verfuegbar

`prop_challenge` wird gebraucht, solange ein Challenge-Konto im Spiel ist. Der
Unterschied ist nur, dass er nicht mehr die Vorgabe ist. Welcher Modus gilt,
steht in `config/desk.yaml` und wird bei jeder Bewertung mitprotokolliert —
zwei Ergebnisse aus verschiedenen Modi sind nicht vergleichbar.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from src.live.passrate import simulate, stationary_bootstrap
from src.prop.rules import BREAKOUT_5K_STEP1, PropRules, to_daily

MODES = ("compounding", "prop_challenge")


@dataclass
class ObjectiveConfig:
    mode: str = "compounding"
    # --- compounding ---
    horizon_days: int = 252          # ein Jahr
    n_paths: int = 5_000
    mean_block: float = 5.0
    dd_tolerance: float = 0.15       # Drawdown, den das Buch verkraften soll
    p_max: float = 0.10              # zulaessige Wahrscheinlichkeit dafuer
    lam: float = 5.0                 # Strafe NUR fuer unzulaessige Groessen
    max_scale: float = 3.0
    # --- prop_challenge ---
    rules: PropRules = field(default_factory=lambda: BREAKOUT_5K_STEP1)
    challenge_horizon: int = 60
    seed: int = 7

    def label(self) -> str:
        return (f"{self.mode}(h={self.horizon_days}d, P(DD>"
                f"{self.dd_tolerance:.0%}) <= {self.p_max:.0%})"
                if self.mode == "compounding"
                else f"{self.mode}({self.rules.name})")


@dataclass
class ObjectiveResult:
    mode: str
    fitness: float
    scale: float
    growth_pa: float = 0.0           # Median-Wachstum p.a. bei dieser Groesse
    p_damage: float = 0.0            # P(Drawdown > Toleranz)
    admissible: bool = True          # haelt die Ruin-Nebenbedingung
    at_grid_edge: bool = False       # Optimum am Rand des Suchgitters
    p_pass: float = 0.0              # nur prop_challenge
    p_bust: float = 0.0
    median_dd: float = 0.0
    n_obs: int = 0
    label: str = ""
    detail: dict = field(default_factory=dict)

    def line(self) -> str:
        if self.mode == "compounding":
            mark = "" if self.admissible else "  UNZULAESSIG"
            return (f"scale x{self.scale:<5.2f} Wachstum {self.growth_pa:+8.1%} p.a.  "
                    f"P(DD>Toleranz) {self.p_damage:6.1%}  medDD {self.median_dd:6.1%}"
                    f"  fitness {self.fitness:+8.4f}{mark}")
        return (f"scale x{self.scale:<5.2f} pass {self.p_pass:6.1%}  "
                f"bust {self.p_bust:6.1%}  medDD {self.median_dd:6.1%}  "
                f"fitness {self.fitness:+7.4f}")


# --------------------------------------------------------------------------
# Compounding
# --------------------------------------------------------------------------

def _compound_stats(paths: np.ndarray, scale: float, cfg: ObjectiveConfig
                    ) -> ObjectiveResult:
    """Ein Groessenkandidat auf einem festen Pfadsatz.

    Gerechnet wird mit `log1p`, nicht mit Produkten: bei 252 Schritten und
    gehebelten Renditen laeuft ein Produkt in numerische Probleme, und die
    Groesse, die interessiert, ist ohnehin die logarithmische.
    """
    r = paths * scale
    # Eine gehebelte Serie kann rechnerisch unter -100 % gehen. Oekonomisch ist
    # das der Totalverlust; ohne Deckel liefert log1p NaN und die Strafe
    # verschwindet stillschweigend aus der Rechnung — der gefaehrlichste Fall
    # waere dann der unauffaelligste.
    ruined = (r <= -1.0).any(axis=1)
    r = np.clip(r, -0.999, None)

    log_eq = np.cumsum(np.log1p(r), axis=1)
    peak = np.maximum.accumulate(log_eq, axis=1)
    dd = np.expm1(log_eq - peak)                 # relativer Drawdown je Schritt
    max_dd = dd.min(axis=1)

    years = paths.shape[1] / 365.0
    growth = np.expm1(log_eq[:, -1] / years)     # annualisiert, je Pfad
    growth[ruined] = -1.0

    damaged = (max_dd <= -cfg.dd_tolerance) | ruined
    med_growth = float(np.median(growth))
    p_damage = float(damaged.mean())
    admissible = p_damage <= cfg.p_max

    # Zulaessig: das Wachstum IST die Fitness. Unzulaessig: die Ueberschreitung
    # der Ruinbedingung wird so bestraft, dass eine unzulaessige Groesse nie
    # gegen eine zulaessige gewinnt — sie bleibt aber vergleichbar, damit im
    # Grenzfall die kleinere Verletzung erkennbar ist.
    fitness = (med_growth if admissible
               else med_growth - cfg.lam * (p_damage - cfg.p_max) - 10.0)

    return ObjectiveResult(
        mode="compounding", fitness=float(fitness), scale=float(scale),
        growth_pa=med_growth, p_damage=p_damage, admissible=admissible,
        median_dd=float(np.median(max_dd)), n_obs=paths.shape[1],
        label=cfg.label(),
        detail={"p_ruin": float(ruined.mean()),
                "growth_p10": float(np.quantile(growth, 0.10)),
                "growth_p90": float(np.quantile(growth, 0.90))})


def compounding(returns: pd.Series, cfg: ObjectiveConfig | None = None,
                scale: float | None = None
                ) -> tuple[ObjectiveResult, list[ObjectiveResult]]:
    """Beste Groesse fuer dauerhaftes Aufzinsen — oder Bewertung einer festen.

    Alle Kandidaten laufen auf DEMSELBEN Pfadsatz. Sonst vergleicht man
    Ziehungsrauschen statt Groessen.
    """
    cfg = cfg or ObjectiveConfig()
    daily = to_daily(returns).dropna()
    if len(daily) < 20:
        return (ObjectiveResult("compounding", 0.0, 0.0, n_obs=len(daily),
                                label=cfg.label(),
                                detail={"grund": "zu wenig Historie"}), [])
    paths = stationary_bootstrap(daily.to_numpy(), cfg.n_paths,
                                 cfg.horizon_days, cfg.mean_block, cfg.seed)
    if scale is not None:
        return _compound_stats(paths, scale, cfg), []

    grid = np.round(np.arange(0.1, cfg.max_scale + 0.001, 0.1), 2)
    curve = [_compound_stats(paths, float(s), cfg) for s in grid]
    best = max(curve, key=lambda c: c.fitness)

    # Am Gitterrand ist das Optimum kein Optimum, sondern eine Grenze. Das muss
    # mitlaufen — sonst liest sich eine willkuerliche Obergrenze wie ein
    # Ergebnis. (Dieser Fehler steht bereits einmal dokumentiert in LIVE.md,
    # Tabelle Pass-Rate: "am Rand des Suchgitters".)
    best.at_grid_edge = bool(abs(best.scale - grid[-1]) < 1e-9)
    return best, curve


# --------------------------------------------------------------------------
# Prop-Challenge
# --------------------------------------------------------------------------

def prop_challenge(returns: pd.Series, cfg: ObjectiveConfig | None = None,
                   scale: float | None = None
                   ) -> tuple[ObjectiveResult, list[ObjectiveResult]]:
    cfg = cfg or ObjectiveConfig(mode="prop_challenge")
    daily = to_daily(returns).dropna()
    if len(daily) < 20:
        return (ObjectiveResult("prop_challenge", 0.0, 0.0, n_obs=len(daily),
                                label=cfg.label(),
                                detail={"grund": "zu wenig Historie"}), [])
    paths = stationary_bootstrap(daily.to_numpy(), cfg.n_paths,
                                 cfg.challenge_horizon, cfg.mean_block, cfg.seed)

    def wrap(s: float) -> ObjectiveResult:
        st = simulate(paths, s, cfg.rules, trailing=True, lam=1.0)
        return ObjectiveResult(
            mode="prop_challenge", fitness=st.fitness, scale=st.scale,
            p_pass=st.p_pass, p_bust=st.p_bust, median_dd=st.exp_max_dd,
            n_obs=len(daily), label=cfg.label(),
            detail={"p_open": st.p_open,
                    "median_tage_bis_pass": st.median_days_to_pass,
                    "bust_durch_tagesgrenze": st.p_bust_daily})

    if scale is not None:
        return wrap(scale), []
    grid = np.round(np.arange(0.1, cfg.max_scale + 0.001, 0.1), 2)
    curve = [wrap(float(s)) for s in grid]
    return max(curve, key=lambda c: c.fitness), curve


# --------------------------------------------------------------------------
# Einheitlicher Zugang
# --------------------------------------------------------------------------

def evaluate(returns: pd.Series, cfg: ObjectiveConfig | None = None,
             scale: float | None = None) -> ObjectiveResult:
    """Eine Renditeserie nach dem konfigurierten Ziel bewerten."""
    cfg = cfg or ObjectiveConfig()
    if cfg.mode not in MODES:
        raise ValueError(f"unbekannter Modus '{cfg.mode}', erlaubt: {MODES}")
    fn = compounding if cfg.mode == "compounding" else prop_challenge
    best, _ = fn(returns, cfg, scale)
    return best


def book_contribution(with_pod: pd.Series, without_pod: pd.Series,
                      cfg: ObjectiveConfig | None = None) -> dict:
    """Huerde 7 des Aufnahmeprotokolls, in Zahlen.

    Ein Pod rechtfertigt sein Budget nicht durch seinen eigenen Sharpe, sondern
    dadurch, dass das BUCH mit ihm besser ist als ohne ihn. Beide Serien werden
    mit derselben Konfiguration und demselben Zufallskeim bewertet, sonst misst
    die Differenz teilweise das Ziehungsrauschen.
    """
    cfg = cfg or ObjectiveConfig()
    a = evaluate(with_pod, cfg)
    b = evaluate(without_pod, cfg)
    return {"mit": a.fitness, "ohne": b.fitness,
            "beitrag": round(a.fitness - b.fitness, 6),
            "modus": cfg.mode, "label": cfg.label(),
            "detail": {"mit": a.line(), "ohne": b.line()}}


def report(returns: pd.Series, name: str = "",
           cfg: ObjectiveConfig | None = None) -> ObjectiveResult:
    cfg = cfg or ObjectiveConfig()
    fn = compounding if cfg.mode == "compounding" else prop_challenge
    best, curve = fn(returns, cfg)
    daily = to_daily(returns).dropna()
    vol = float(daily.std() * np.sqrt(365)) if len(daily) > 1 else 0.0
    ann = float(daily.mean() * 365) if len(daily) else 0.0

    line = "-" * 100
    print(line)
    print(f"ZIELFUNKTION  {name or 'unbenannt'}  |  {cfg.label()}")
    print(f"Historie: {len(daily)} Tage, {ann:+.1%} p.a., Vol {vol:.1%} p.a., "
          f"Sharpe {ann / vol if vol else 0:.2f}")
    print(line)
    for c in curve:
        print(c.line() + ("   <<< OPTIMUM" if c.scale == best.scale else ""))
    print(line)
    print("OPTIMUM: " + best.line())
    print(line)
    return best


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("csv", help="CSV mit Datumsindex und Renditespalte")
    ap.add_argument("--col", default="ret")
    ap.add_argument("--mode", default="compounding", choices=MODES)
    ap.add_argument("--horizon", type=int, default=252)
    ap.add_argument("--paths", type=int, default=5_000)
    a = ap.parse_args()

    df = pd.read_csv(a.csv, parse_dates=[0], index_col=0)
    report(df[a.col], name=a.csv,
           cfg=ObjectiveConfig(mode=a.mode, horizon_days=a.horizon,
                               n_paths=a.paths))
