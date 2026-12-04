"""Family: SK — a published discretionary Fib system, mechanised + variants.

Base (V1 classic): chart hierarchy (HTF trend, LTF trade), sequence 0→A→B→C.
- Buy zone (B): golden pocket 50.0–66.7% retracement of the 0→A move.
- Target (C): Fib extension of the 0→A move from B (classically 161.8%).
- Stop: just below point 0 (sequence invalidation).

Variants against the speed problem (classic SK grinds too slowly):
- V2 sk_fast: closer target at the 100% extension (the system's "minimum target", 1:1 mirror) →
  more frequent/faster winners, higher hit rate, reaches the funded target sooner.
- V3 sk_mtf: SK zone + MTF momentum filter (entry only on resumption above the
  fast EMA) → better entry quality instead of buying blindly into the zone.
"""
import numpy as np
import pandas as pd

from src.strategies.base import Signals, Strategy
from src.strategies.indicators import confirmed_swings, ema, mtf_ema


def _build_sk_signals(df: pd.DataFrame, p: dict, momentum_confirm: bool = False) -> Signals:
    close = df["close"]
    sh, sl, up = confirmed_swings(df, int(p["swing"]), int(p["swing"]))
    wema = mtf_ema(df, "W", int(p["weekly_span"]))
    rng = (sh - sl)
    klo, khi = float(p["kl_lo"]), float(p["kl_hi"])
    ext = float(p.get("target_ext", 1.618))

    # Bullische Sequenz: 0=sl, A=sh
    zone_lo_L = sh - khi * rng
    zone_hi_L = sh - klo * rng
    long_entry = up & (close >= zone_lo_L) & (close <= zone_hi_L) & (rng > 0) & (close > wema)

    # Bearish sequence: 0=sh, A=sl
    down = ~up
    zone_lo_S = sl + klo * rng
    zone_hi_S = sl + khi * rng
    short_entry = down & (close >= zone_lo_S) & (close <= zone_hi_S) & (rng > 0) & (close < wema)

    # V3: momentum confirmation (resumption above/below the fast EMA)
    if momentum_confirm:
        fast = ema(close, int(p.get("fast_ema", 10)))
        long_entry = long_entry & (close > fast)
        short_entry = short_entry & (close < fast)

    sl_frac = pd.Series(np.nan, index=df.index)
    tp_frac = pd.Series(np.nan, index=df.index)
    sl_frac[long_entry] = ((close - sl * 0.99) / close)[long_entry]
    tp_frac[long_entry] = (ext * rng / close)[long_entry]
    sl_frac[short_entry] = ((sh * 1.01 - close) / close)[short_entry]
    tp_frac[short_entry] = (ext * rng / close)[short_entry]
    sl_frac = sl_frac.clip(lower=0.005)

    return Signals(entries=long_entry.fillna(False), exits=(close < wema).fillna(False),
                   short_entries=short_entry.fillna(False), short_exits=(close > wema).fillna(False),
                   sl_stop=sl_frac, tp_stop=tp_frac)


class SKSequence(Strategy):
    """V1 — SK classic: target at the 161.8% extension."""
    name = "sk_sequence"
    family = "sk"
    param_grid = {
        "swing": [8, 12], "weekly_span": [20],
        "kl_lo": [0.5], "kl_hi": [0.667], "target_ext": [1.618],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        return _build_sk_signals(df, p)


class SKFastTarget(SKSequence):
    """V2 — closer target (100% extension = minimum target). Faster, green more often."""
    name = "sk_fast"
    param_grid = {
        "swing": [8, 12], "weekly_span": [20],
        "kl_lo": [0.5], "kl_hi": [0.667], "target_ext": [1.0],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        return _build_sk_signals(df, p)


class SKMtfConfluence(SKSequence):
    """V3 — SK zone + MTF momentum filter (entry only on resumption)."""
    name = "sk_mtf"
    param_grid = {
        "swing": [8, 12], "weekly_span": [20],
        "kl_lo": [0.5], "kl_hi": [0.667], "target_ext": [1.618], "fast_ema": [10, 20],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        return _build_sk_signals(df, p, momentum_confirm=True)
