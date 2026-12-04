"""Familie: SK — SK Trading System (Stefan Kassing), mechanisiert + Varianten.

Basis (V1 klassik): Chart-Hierarchie (HTF-Trend, LTF-Trade), Sequenz 0→A→B→C.
- Kaufzone (B): Golden Pocket 50,0–66,7% Retracement der 0→A-Bewegung.
- Ziel (C): Fib-Extension der 0→A-Bewegung ab B (klassisch 161,8%).
- Stop: knapp unter Punkt 0 (Sequenz-Invalidierung).

Varianten gegen das Speed-Problem (SK klassik grindet zu langsam):
- V2 sk_fast: näheres Ziel bei 100%-Extension (SK-„Mindestziel", 1:1-Spiegel) →
  häufigere/schnellere Gewinner, höhere Trefferquote, hittet das Funded-Target früher.
- V3 sk_mtf: SK-Zone + MTF-Momentum-Filter (Entry erst bei Resumption über der
  Fast-EMA) → bessere Entry-Qualität statt blind in die Zone kaufen.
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

    # Bärische Sequenz: 0=sh, A=sl
    down = ~up
    zone_lo_S = sl + klo * rng
    zone_hi_S = sl + khi * rng
    short_entry = down & (close >= zone_lo_S) & (close <= zone_hi_S) & (rng > 0) & (close < wema)

    # V3: Momentum-Bestätigung (Resumption über/unter der Fast-EMA)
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
    """V1 — SK klassik: Ziel bei 161,8%-Extension."""
    name = "sk_sequence"
    family = "sk"
    param_grid = {
        "swing": [8, 12], "weekly_span": [20],
        "kl_lo": [0.5], "kl_hi": [0.667], "target_ext": [1.618],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        return _build_sk_signals(df, p)


class SKFastTarget(SKSequence):
    """V2 — näheres Ziel (100%-Extension = SK-Mindestziel). Schneller, öfter grün."""
    name = "sk_fast"
    param_grid = {
        "swing": [8, 12], "weekly_span": [20],
        "kl_lo": [0.5], "kl_hi": [0.667], "target_ext": [1.0],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        return _build_sk_signals(df, p)


class SKMtfConfluence(SKSequence):
    """V3 — SK-Zone + MTF-Momentum-Filter (Entry erst bei Resumption)."""
    name = "sk_mtf"
    param_grid = {
        "swing": [8, 12], "weekly_span": [20],
        "kl_lo": [0.5], "kl_hi": [0.667], "target_ext": [1.618], "fast_ema": [10, 20],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        return _build_sk_signals(df, p, momentum_confirm=True)
