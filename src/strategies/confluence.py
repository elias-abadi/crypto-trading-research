"""Confluence-Scoring (Elias' System) — nur optimale Setups handeln.

Grundidee: Ein Einstieg ist nur dann „optimal", wenn MEHRERE unabhängige
Faktoren gleichzeitig zusammenfallen (Korrelation = hohe Qualität):

  Faktoren (je +1 Punkt):
  1. SK Golden Pocket   — Kurs im 50–66,7%-Retracement eines bestätigten Swings
  2. Multi-TF-EMA-Stack — Kurs auf der richtigen Seite von 1h- UND 4h-EMA
  3. Support/Resistance — Kurs nahe an einem bestätigten Swing-Level
  4. Volume POC         — Kurs nahe am volumen-stärksten Preislevel

  Richtungsfilter (Pflicht): Kurs über Daily- UND Weekly-EMA (Long) bzw. darunter.
  Entry nur, wenn Score >= min_score → wenige, hochwertige Setups.

Risiko: WEITER Stop (2×ATR) statt ultra-eng → Kosten nur ~0,1R statt ~1R, und
weniger Noise-Stop-Outs. Festes R:R. Strukturelle Stops via Signals.
"""
import numpy as np
import pandas as pd

from src.strategies.base import Signals, Strategy
from src.strategies.indicators import (
    atr, confirmed_swings, ema, mtf_ema, volume_poc)


class SkConfluence(Strategy):
    name = "sk_confluence"
    family = "confluence"
    param_grid = {
        "swing": [12],
        "ema_fast": [20],
        "sr_tol": [0.015],
        "poc_tol": [0.02],
        "poc_window": [120],
        "min_score": [2, 3],
        "sl_atr": [2.0],
        "rr": [3.0],
        "atr_window": [14],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        # Multi-Timeframe-EMAs (Basis-TF + höhere via Resampling)
        e_fast = ema(close, int(p["ema_fast"]))
        e_4h = mtf_ema(df, "4h", 20)
        e_d = mtf_ema(df, "D", 20)
        e_w = mtf_ema(df, "W", 20)
        bias_long = (close > e_d) & (close > e_w)
        bias_short = (close < e_d) & (close < e_w)

        # Swings für Fib + S/R
        sh, sl, up = confirmed_swings(df, int(p["swing"]), int(p["swing"]))
        rng = (sh - sl)
        gp_long = up & (close >= sh - 0.667 * rng) & (close <= sh - 0.5 * rng) & (rng > 0)
        gp_short = (~up) & (close >= sl + 0.5 * rng) & (close <= sl + 0.667 * rng) & (rng > 0)

        sr_tol = float(p["sr_tol"])
        sr_long = ((close - sl).abs() / close <= sr_tol)
        sr_short = ((close - sh).abs() / close <= sr_tol)

        stack_long = (close > e_fast) & (close > e_4h)
        stack_short = (close < e_fast) & (close < e_4h)

        poc = volume_poc(df, int(p["poc_window"]), 24)
        poc_near = ((close - poc).abs() / close <= float(p["poc_tol"])).fillna(False)

        score_long = (gp_long.astype(int) + sr_long.astype(int)
                      + stack_long.astype(int) + poc_near.astype(int))
        score_short = (gp_short.astype(int) + sr_short.astype(int)
                       + stack_short.astype(int) + poc_near.astype(int))

        ms = int(p["min_score"])
        long_e = bias_long & (score_long >= ms)
        short_e = bias_short & (score_short >= ms)

        # Risiko: 2×ATR-Stop (weit → kosteneffizient), festes R:R
        a = atr(df, int(p["atr_window"]))
        sfrac = (float(p["sl_atr"]) * a / close).clip(lower=0.005, upper=0.12)
        tfrac = sfrac * float(p["rr"])
        sl_stop = pd.Series(np.nan, index=df.index)
        tp_stop = pd.Series(np.nan, index=df.index)
        mask = (long_e | short_e)
        sl_stop[mask] = sfrac[mask]
        tp_stop[mask] = tfrac[mask]

        return Signals(entries=long_e.fillna(False), exits=(close < e_w).fillna(False),
                       short_entries=short_e.fillna(False), short_exits=(close > e_w).fillna(False),
                       sl_stop=sl_stop, tp_stop=tp_stop)
