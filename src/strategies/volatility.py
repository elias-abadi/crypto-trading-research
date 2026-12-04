"""Familie: Volatilitäts-basiert."""
import pandas as pd

from src.strategies.base import Signals, Strategy
from src.strategies.indicators import donchian, vol_percentile


class SqueezeBreakout(Strategy):
    """Vola-Kompression (niedriges Vol-Perzentil) + Richtungsausbruch."""
    name = "vol_squeeze_breakout"
    family = "volatility"
    param_grid = {
        "vol_window": [20, 40],
        "squeeze_pct": [0.2, 0.3],
        "breakout_window": [20, 40],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        vp = vol_percentile(df["close"], p["vol_window"])
        squeezed = (vp < p["squeeze_pct"]).shift(1, fill_value=False)
        upper, lower = donchian(df, p["breakout_window"])
        entries = squeezed & (df["close"] > upper)
        short_entries = squeezed & (df["close"] < lower)
        # Exit: Vola-Expansion vorbei bzw. Gegensignal
        exits = (vp > 0.8) | short_entries
        short_exits = (vp > 0.8) | entries
        return Signals(entries=entries, exits=exits,
                       short_entries=short_entries, short_exits=short_exits)
