"""Prop-Guard — die harte Schicht zwischen Zielbuch und Markt.

## Der zentrale Unterschied zu normalem Risikomanagement

Ein Fonds optimiert Rendite pro Vola. Ein Prop-Konto hat eine **absorbierende
Schranke**: einmal unter die Drawdown-Grenze und das Konto ist weg, unabhaengig
davon, was danach passiert. Das ist kein Risiko im Varianz-Sinn, sondern ein
Ruin-Problem. Daraus folgt eine andere Groessensteuerung:

    Risikobudget = f(Abstand zur Schranke)

Nicht konstant, nicht Kelly. Naeher an der Grenze wird kleiner gehandelt — nicht
aus Vorsicht, sondern weil die Wahrscheinlichkeit, das Ziel noch zu erreichen,
schneller faellt als die Wahrscheinlichkeit, die Grenze zu reissen. Wer nahe der
Schranke die Groesse haelt, tauscht eine kleine Chance auf Erholung gegen eine
grosse auf Ausfall.

## Zwei Schranken, zwei Uhren

`max_drawdown` laeuft ueber die gesamte Kontohistorie, `daily_loss` wird bei
Breakout taeglich um **00:30 UTC** zurueckgesetzt. Krypto handelt durch — die
Tagesgrenze ist deshalb ein realer Bruch mitten im Handel, kein Formalismus.
`day_key()` bildet ihn ab.

## Ex-ante statt ex-post

Skaliert wird auf die **erwartete** Tagesvola des Buches, nicht auf die
realisierte der Vergangenheit. Ohne Kovarianzmatrix wird konservativ
`sum(|w| * vol)` angesetzt (perfekte Korrelation) — bei einem Krypto-Buch ist
das naeher an der Wahrheit als die Unabhaengigkeitsannahme.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta

import numpy as np
import pandas as pd

from src.prop.rules import BREAKOUT_5K_STEP1, PropRules

# Breakout-Hebelgrenzen als maximales Bruttoexposure je Assetklasse.
DEFAULT_CLASS_CAPS: dict[str, float] = {
    "crypto_major": 5.0,      # BTC, ETH
    "crypto_alt": 2.0,        # alles andere
    "crypto_perp": 2.0,
    "etf": 2.0,
    "etf_bond": 2.0,
    "equity": 2.0,
    "": 2.0,
}

MAJORS = {"BTCUSDT", "ETHUSDT", "BTC", "ETH", "BTCUSD", "ETHUSD"}


def day_key(ts: pd.Timestamp) -> str:
    """Handelstag nach Breakout-Definition: Reset um 00:30 UTC."""
    ts = pd.Timestamp(ts)
    if ts.tzinfo is None:
        ts = ts.tz_localize("UTC")
    return (ts.tz_convert("UTC") - timedelta(minutes=30)).strftime("%Y-%m-%d")


def asset_class_of(symbol: str, classes: dict[str, str]) -> str:
    cls = classes.get(symbol, "")
    if cls.startswith("crypto") and symbol in MAJORS:
        return "crypto_major"
    if cls.startswith("crypto"):
        return "crypto_alt"
    return cls


@dataclass
class GuardConfig:
    rules: PropRules = field(default_factory=lambda: BREAKOUT_5K_STEP1)
    class_caps: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_CLASS_CAPS))
    max_gross: float = 2.0            # ueber alle Klassen
    max_name: float = 0.35            # je Symbol, Anteil am Konto
    # Kontogroesse begrenzt die Zahl haltbarer Positionen. Ein Pod, der auf 145
    # Symbole verteilt, ergibt auf 5k bei typischer Skalierung Positionen von
    # 1-20 USD — nicht handelbar, und im Backtest ein Buch, das es nie gab.
    # 30 Positionen ergeben bei Brutto 0,3-1,0 rund 50-170 USD je Position.
    max_positions: int = 30
    # Untergrenze je Position als Anteil des Kontos. 1 % sind 50 USD auf 5k.
    # Sie greift dort, wo `max_positions` nicht reicht: wenn der Lebenszyklus
    # nur einen Bruchteil des Risikobudgets freigibt, sind 30 Positionen
    # rechnerisch moeglich, aber jede einzelne zu klein zum Handeln. Dann muss
    # das Buch KONZENTRIERTER werden, nicht kleinteiliger.
    min_position: float = 0.01
    sigma_day: float = 2.5            # auf wieviele Sigma Tagesverlust gepuffert wird
    dd_horizon_days: int = 10         # Puffer-Horizont fuer die DD-Schranke
    target_vol_day: float = 0.012     # Betriebs-Vola des Buches pro Tag
    kill_at: float = 0.15             # < 15 % Restraum -> flat
    min_scale: float = 0.05           # darunter lohnt kein Trade


@dataclass
class GuardState:
    """Was das Konto gerade weiss. Kommt aus dem Ledger, nicht aus der Strategie."""
    equity: float = 1.0               # relativ zum Startkapital
    peak: float = 1.0                 # fuer trailing drawdown
    day_start_equity: float = 1.0
    day: str = ""
    trailing: bool = True             # False = statischer DD ab Startkapital

    def roll_day(self, ts: pd.Timestamp) -> bool:
        k = day_key(ts)
        if k != self.day:
            self.day, self.day_start_equity = k, self.equity
            return True
        return False

    def update(self, net_ret: float) -> None:
        self.equity *= (1 + net_ret)
        self.peak = max(self.peak, self.equity)

    def dd_room(self, rules: PropRules) -> float:
        """Verbleibender Verlust bis zur Drawdown-Schranke, als Anteil des
        aktuellen Kontos."""
        ref = self.peak if self.trailing else 1.0
        floor = ref * (1 - rules.max_drawdown)
        return max(0.0, (self.equity - floor) / self.equity)

    def day_room(self, rules: PropRules) -> float:
        floor = self.day_start_equity * (1 - rules.daily_loss)
        return max(0.0, (self.equity - floor) / self.equity)


@dataclass
class GuardResult:
    weights: dict[str, float]
    scale: float
    binding: str
    exante_vol_day: float
    actions: list[str]


class PropGuard:
    """Nimmt ein Zielbuch (Bruttoexposure ~1) und macht daraus ein Buch, das die
    Kontoregeln nicht reissen kann."""

    def __init__(self, cfg: GuardConfig | None = None):
        self.cfg = cfg or GuardConfig()

    # --- Schritt 1: strukturelle Grenzen ------------------------------------

    def _apply_caps(self, w: dict[str, float], classes: dict[str, str],
                    actions: list[str]) -> dict[str, float]:
        c = self.cfg
        out = dict(w)

        # Zuerst auf die haltbare Zahl Positionen eindampfen: die groessten
        # Ueberzeugungen behalten, Rest streichen, Brutto erhalten.
        if c.max_positions and len(out) > c.max_positions:
            keep = sorted(out, key=lambda s: -abs(out[s]))[:c.max_positions]
            gross_before = sum(abs(v) for v in out.values())
            out = {s: out[s] for s in keep}
            gross_after = sum(abs(v) for v in out.values())
            if gross_after > 0:
                out = {s: v * gross_before / gross_after for s, v in out.items()}
            actions.append(f"max_positions: {len(w)} -> {len(out)} "
                           "(Kontogroesse; Brutto erhalten)")

        for sym, val in list(out.items()):
            if abs(val) > c.max_name:
                out[sym] = float(np.sign(val) * c.max_name)
                actions.append(f"max_name: {sym} {val:+.2f} -> {out[sym]:+.2f}")

        by_class: dict[str, float] = {}
        for sym, val in out.items():
            by_class[asset_class_of(sym, classes)] = (
                by_class.get(asset_class_of(sym, classes), 0.0) + abs(val))
        for cls, gross in by_class.items():
            cap = c.class_caps.get(cls, c.class_caps[""])
            if gross > cap:
                f = cap / gross
                for sym in out:
                    if asset_class_of(sym, classes) == cls:
                        out[sym] *= f
                actions.append(f"class_cap {cls}: {gross:.2f} -> {cap:.2f} (x{f:.2f})")

        total = sum(abs(v) for v in out.values())
        if total > c.max_gross:
            f = c.max_gross / total
            out = {k: v * f for k, v in out.items()}
            actions.append(f"max_gross: {total:.2f} -> {c.max_gross:.2f} (x{f:.2f})")
        return out

    # --- Schritt 2: Groesse aus dem Restraum --------------------------------

    def _exante_vol(self, w: dict[str, float], vols: dict[str, float],
                    cov: pd.DataFrame | None) -> float:
        """Erwartete Tagesvola des Buches."""
        if cov is not None and not cov.empty:
            syms = [s for s in w if s in cov.index]
            if syms:
                v = np.array([w[s] for s in syms])
                m = cov.loc[syms, syms].to_numpy()
                var = float(v @ m @ v)
                if var > 0:
                    return float(np.sqrt(var))
        # Konservativ: perfekte Korrelation.
        return float(sum(abs(x) * vols.get(s, 0.02) for s, x in w.items()))

    def _enforce_min_position(self, w: dict[str, float],
                              actions: list[str]) -> dict[str, float]:
        """Zu kleine Positionen streichen, Brutto auf den Rest umlegen.

        Die Reihenfolge ist wichtig: erst wird die Zahl der Positionen aus dem
        verfuegbaren Brutto berechnet (`brutto / min_position`), dann werden
        die staerksten Ueberzeugungen behalten und auf das urspruengliche
        Brutto hochgezogen. Das Risiko des Buches aendert sich dadurch nicht —
        nur seine Streuung.
        """
        c = self.cfg
        if not w or c.min_position <= 0:
            return w
        brutto = sum(abs(v) for v in w.values())
        if brutto <= 0:
            return w
        n_haltbar = int(brutto / c.min_position)
        if n_haltbar >= len(w):
            return w
        if n_haltbar < 1:
            actions.append(
                f"min_position: Brutto {brutto:.3f} traegt nicht einmal eine "
                f"Position von {c.min_position:.0%} -> flat")
            return {}
        keep = sorted(w, key=lambda s: -abs(w[s]))[:n_haltbar]
        out = {s: w[s] for s in keep}
        rest = sum(abs(v) for v in out.values())
        if rest > 0:
            out = {s: v * brutto / rest for s, v in out.items()}
        actions.append(
            f"min_position: {len(w)} -> {len(out)} Positionen "
            f"(Brutto {brutto:.3f} bei mindestens {c.min_position:.0%} je "
            "Position; Brutto erhalten)")
        return out

    def apply(self, target: dict[str, float], state: GuardState,
              vols: dict[str, float] | None = None,
              classes: dict[str, str] | None = None,
              cov: pd.DataFrame | None = None,
              risk_fraction: float = 1.0) -> GuardResult:
        """`risk_fraction` ist der Anteil des Risikobudgets, den der
        Lebenszyklus freigibt.

        Er wird ZULETZT angewendet, nach der Skalierung auf den Risikoraum.
        Vorher angewendet haette er keine Wirkung: der Guard skaliert ein
        kleineres Zielbuch einfach staerker hoch, und am Ende steht dasselbe
        Exposure. Gemessen: Deckel 15 % ergab Skalierung x2,34 statt x0,35 —
        effektives Brutto in beiden Faellen identisch.
        """
        c, actions = self.cfg, []
        vols, classes = vols or {}, classes or {}

        w = self._apply_caps({k: float(v) for k, v in target.items() if v},
                             classes, actions)
        if not w:
            return GuardResult({}, 0.0, "leer", 0.0, actions)

        vol_day = self._exante_vol(w, vols, cov)
        if vol_day <= 0:
            return GuardResult({}, 0.0, "keine Vola-Schaetzung", 0.0,
                               actions + ["kein Vola-Input -> flat"])

        day_room = state.day_room(c.rules)
        dd_room = state.dd_room(c.rules)

        # Restraum relativ zum Limit — daran haengt der Kill-Switch.
        rel_day = day_room / c.rules.daily_loss if c.rules.daily_loss else 1.0
        rel_dd = dd_room / c.rules.max_drawdown if c.rules.max_drawdown else 1.0
        if min(rel_day, rel_dd) < c.kill_at:
            actions.append(
                f"KILL: Restraum Tag {rel_day:.0%} / DD {rel_dd:.0%} "
                f"unter {c.kill_at:.0%} -> flat")
            return GuardResult({}, 0.0, "kill_switch", vol_day, actions)

        # Drei Kandidaten, der kleinste bindet.
        candidates = {
            # Ein k-Sigma-Tag muss in den Tagesraum passen.
            "Daily-Loss": day_room / (c.sigma_day * vol_day),
            # Ein k-Sigma-Pfad ueber `dd_horizon_days` muss in den DD-Raum passen
            # (Random Walk: Vola skaliert mit sqrt(Zeit)).
            "Max-Drawdown": dd_room / (c.sigma_day * vol_day
                                       * float(np.sqrt(c.dd_horizon_days))),
            # Und unabhaengig davon die gewuenschte Betriebs-Vola.
            "Ziel-Vola": c.target_vol_day / vol_day,
        }
        binding = min(candidates, key=lambda k: candidates[k])
        scale = float(candidates[binding])

        # Hochskalieren darf die Hebelgrenzen nicht aushebeln.
        gross = sum(abs(v) for v in w.values())
        if gross * scale > c.max_gross:
            scale = c.max_gross / gross
            binding = "max_gross"

        if scale < c.min_scale:
            actions.append(f"scale {scale:.3f} < min_scale -> flat ({binding})")
            return GuardResult({}, 0.0, binding, vol_day, actions)

        actions.append(
            f"scale x{scale:.2f} (bindend: {binding}; ex-ante Tagesvola "
            f"{vol_day:.2%}, Raum Tag {day_room:.2%} / DD {dd_room:.2%})")

        out = {k: v * scale for k, v in w.items()}
        if risk_fraction < 1.0:
            out = {k: v * risk_fraction for k, v in out.items()}
            actions.append(
                f"Lebenszyklus gibt {risk_fraction:.0%} des Risikobudgets frei "
                f"-> effektives Brutto "
                f"{sum(abs(v) for v in out.values()):.3f}")

        out = self._enforce_min_position(out, actions)
        return GuardResult({k: round(v, 6) for k, v in out.items()},
                           scale, binding, vol_day, actions)
