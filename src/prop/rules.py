"""Prop-Firm-Regelwerk (Breakout) — der harte Rahmen, in dem der Agent handeln
muss. Der Kernpunkt: Ein Backtest mit -23% Drawdown passt NICHT in ein Konto mit
6% Max-DD. Die Strategie muss über die Positionsgröße herunterskaliert werden,
bis der historische Drawdown UND der schlimmste Tagesverlust ins Limit passen.
Das drückt zwangsläufig die absolute Rendite — genau diese ehrliche Rechnung
zeigt, was live realistisch ist.
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from src.metrics.core import max_drawdown


@dataclass
class PropRules:
    name: str
    account: float
    profit_target: float   # z.B. 0.05 = 5%
    max_drawdown: float    # z.B. 0.06 = 6%
    daily_loss: float      # z.B. 0.04 = 4%


# Breakout 5k, Step 1 (grober Rahmen laut Elias)
BREAKOUT_5K_STEP1 = PropRules(
    name="Breakout 5k · Step 1", account=5000.0,
    profit_target=0.05, max_drawdown=0.06, daily_loss=0.04)


def to_daily(returns: pd.Series) -> pd.Series:
    """Bar-Returns zu Kalendertags-Returns verdichten (Daily-Loss wird bei
    Breakout täglich 00:30 UTC geprüft — Kalendertag ist die Näherung)."""
    r = returns.dropna()
    if r.empty:
        return r
    return (1 + r).resample("D").prod() - 1


def worst_day(daily: pd.Series) -> float:
    return float(daily.min()) if len(daily) else 0.0


def scale_to_rules(daily: pd.Series, rules: PropRules, safety: float = 0.8):
    """Positions-Skalierungsfaktor f, damit historischer Max-DD und schlimmster
    Tagesverlust ins Limit passen. safety<1 = Sicherheitspuffer.

    Rückgabe: (f, bindende_Grenze, full_dd, full_worst_day)
    """
    full_dd = abs(max_drawdown(daily))
    full_wd = abs(worst_day(daily))
    f_dd = rules.max_drawdown / full_dd if full_dd > 0 else np.inf
    f_day = rules.daily_loss / full_wd if full_wd > 0 else np.inf
    binding = "Max-Drawdown" if f_dd <= f_day else "Daily-Loss"
    return safety * min(f_dd, f_day), binding, full_dd, full_wd


def simulate_challenge(daily: pd.Series, f: float, rules: PropRules) -> dict:
    """Step-1-Challenge Tag für Tag durchspielen (Returns mit f skaliert).
    Meldet das erste Ereignis: Target erreicht, Daily-Loss- oder Max-DD-Verstoß."""
    equity, peak = 1.0, 1.0
    for i, (ts, r) in enumerate(daily.items(), 1):
        dr = f * r
        equity *= (1 + dr)
        if dr <= -rules.daily_loss:
            return {"outcome": "FAIL", "reason": f"Daily-Loss {dr:.2%} am {ts.date()}",
                    "days": i, "final_return": equity - 1}
        if equity / peak - 1 <= -rules.max_drawdown:
            return {"outcome": "FAIL", "reason": f"Max-DD {equity / peak - 1:.2%} am {ts.date()}",
                    "days": i, "final_return": equity - 1}
        peak = max(peak, equity)
        if equity - 1 >= rules.profit_target:
            return {"outcome": "PASS", "reason": f"Profit-Target {rules.profit_target:.0%} erreicht",
                    "days": i, "final_return": equity - 1}
    return {"outcome": "OFFEN", "reason": "Zeitraum endete vor Target/Verstoß",
            "days": len(daily), "final_return": equity - 1}


def evaluate(returns: pd.Series, rules: PropRules) -> dict:
    """Komplett-Bewertung einer Return-Serie gegen ein Prop-Regelwerk."""
    daily = to_daily(returns)
    f, binding, full_dd, full_wd = scale_to_rules(daily, rules)
    sim = simulate_challenge(daily, f, rules)
    scaled_total = f * ((1 + daily).prod() - 1)  # Näherung: lineare Skalierung
    return {
        "n_days": len(daily),
        "full_total_return": float((1 + daily).prod() - 1),
        "full_max_dd": full_dd,
        "full_worst_day": full_wd,
        "scale_factor": f,
        "binding_limit": binding,
        "scaled_total_return": float(scaled_total),
        "scaled_max_dd": full_dd * f,
        "scaled_worst_day": full_wd * f,
        "challenge": sim,
    }
