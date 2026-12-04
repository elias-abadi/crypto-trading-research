"""Allocator — Schicht 2: Risikobudget aus Live-Kurven.

## Was hier NICHT passiert

Der Allocator sieht keine Marktdaten. Sein Input sind ausschliesslich die
Schattenkurven der Pods. Er trifft keine Marktmeinung, sondern beantwortet eine
einzige Frage: *wieviel Risiko bekommt welcher Pod?*

## Der Ausgangspunkt ist statisch, und das ist Absicht

Default ist Inverse-Vola (Risk Parity, diagonal): jeder Pod steuert denselben
Anteil Risiko bei. Kein Performance-Chasing, kein Regime-Modell, ein Parameter.

Der Grund ist methodisch. Der Allocator schaut auf Wochenrenditen einer
Handvoll Kurven — bei acht Wochen Live sind das ~8 Beobachtungen je Pod. Wer
darauf umschichtet, optimiert Rauschen. `adaptive()` existiert, um gegen den
statischen Fall **getestet** zu werden; schlaegt es ihn nicht deutlich, ist die
Schicht Overfitting und bleibt aus.

## Korrelation

Reines Inverse-Vola ignoriert, dass zwei Pods dasselbe handeln koennen. Die
Korrekturform ist Equal Risk Contribution: das Gewicht faellt zusaetzlich mit
der Korrelation zum Rest des Buches. Bei zwei bis vier Pods ist der Unterschied
klein, bei zehn nicht mehr.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class AllocConfig:
    lookback: int = 90            # Handelstage fuer Vola/Korrelation
    min_history: int = 30         # darunter bekommt ein Pod kein Budget
    target_vol: float = 0.02      # Ziel-Tagesvola des Pod-Portfolios
    max_pod: float = 0.60         # kein Pod ueber 60 % des Risikobudgets
    # Kill-Schwelle in Einheiten der EIGENEN Jahresvola des Pods, nicht absolut.
    # Ein fester Prozentwert ist hier ein Spezifikationsfehler: die
    # Schattenkurven laufen auf vollem Notional mit ~20 % Jahresvola, ein
    # Drawdown von 15 % ist dort ein normales Quartal und kein Signal.
    # Faustregel: eine Strategie mit Sharpe s erreicht routinemaessig einen
    # Drawdown in Hoehe ihrer Jahresvola; das Doppelte ist auffaellig.
    dd_kill_vols: float = 2.0
    dd_revive_vols: float = 1.0
    correlation_aware: bool = True


def _vols(curves: pd.DataFrame, cfg: AllocConfig) -> pd.Series:
    return curves.tail(cfg.lookback).std()


def drawdowns(curves: pd.DataFrame) -> pd.Series:
    eq = (1 + curves.fillna(0)).cumprod()
    return (eq / eq.cummax() - 1).iloc[-1]


def eligible(curves: pd.DataFrame, cfg: AllocConfig,
             suspended: set[str] | None = None) -> tuple[list[str], set[str]]:
    """Welche Pods duerfen Budget bekommen — und wer ist ausgesetzt.

    Hysterese: ein Pod faellt bei `dd_kill` raus und kommt erst bei `dd_revive`
    zurueck. Ohne die Luecke flackert ein Pod am Schwellwert hin und her und
    erzeugt Umschlag ohne Aussage.
    """
    suspended = set(suspended or ())
    dd = drawdowns(curves)
    ann_vol = curves.tail(cfg.lookback).std() * np.sqrt(365)
    ok = []
    for pod in curves.columns:
        n = curves[pod].notna().sum()
        if n < cfg.min_history:
            continue
        v = float(ann_vol.get(pod, 0.0) or 0.0)
        if v <= 0:
            ok.append(pod)
            continue
        kill, revive = cfg.dd_kill_vols * v, cfg.dd_revive_vols * v
        if pod in suspended:
            if dd.get(pod, 0.0) > -revive:
                suspended.discard(pod)
            else:
                continue
        elif dd.get(pod, 0.0) <= -kill:
            suspended.add(pod)
            continue
        ok.append(pod)
    return ok, suspended


def risk_parity(curves: pd.DataFrame, cfg: AllocConfig | None = None,
                suspended: set[str] | None = None
                ) -> tuple[dict[str, float], set[str]]:
    """Inverse-Vola, optional korrelationsbewusst (ERC), auf Ziel-Vola skaliert."""
    cfg = cfg or AllocConfig()
    pods, suspended = eligible(curves, cfg, suspended)
    if not pods:
        return {}, suspended

    sub = curves[pods].tail(cfg.lookback)
    vol = sub.std().replace(0.0, np.nan)
    w = (1.0 / vol).fillna(0.0)

    if cfg.correlation_aware and len(pods) > 1:
        corr = sub.corr().fillna(0.0).to_numpy()
        # Iterative ERC-Naeherung: Gewicht faellt mit dem Risikobeitrag.
        x = w.to_numpy(dtype=float)
        sd = vol.fillna(vol.max()).to_numpy()
        cov = corr * np.outer(sd, sd)
        for _ in range(50):
            mrc = cov @ x
            rc = x * mrc
            if rc.sum() <= 0:
                break
            x = x * (rc.mean() / np.where(rc == 0, np.nan, rc)) ** 0.5
            x = np.nan_to_num(x, nan=0.0)
            if x.sum() > 0:
                x = x / x.sum()
        w = pd.Series(x, index=pods)

    w = w.clip(lower=0.0)
    if w.sum() <= 0:
        return {}, suspended
    w = w / w.sum()
    w = w.clip(upper=cfg.max_pod)
    w = w / w.sum()

    # Skalierung auf die Ziel-Tagesvola des Pod-Portfolios.
    port = (sub * w).sum(axis=1)
    realized = float(port.std())
    scale = cfg.target_vol / realized if realized > 0 else 1.0
    return {p: float(w[p] * scale) for p in pods}, suspended


def equal_weight(curves: pd.DataFrame, cfg: AllocConfig | None = None,
                 suspended: set[str] | None = None
                 ) -> tuple[dict[str, float], set[str]]:
    """Naive Referenz. Wenn Risk Parity das hier nicht schlaegt, ist die ganze
    Schicht ihr Geld nicht wert."""
    cfg = cfg or AllocConfig()
    pods, suspended = eligible(curves, cfg, suspended)
    if not pods:
        return {}, suspended
    return {p: 1.0 / len(pods) for p in pods}, suspended


METHODS = {"risk_parity": risk_parity, "equal_weight": equal_weight}
