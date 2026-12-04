"""Family: reversal — where do counter-moves start?

The structural marker: sweep & reclaim (swing failure pattern).
Price pushes below a confirmed swing low (stop hunt) but is bought back
immediately and closes above it again: the stops are cleared and the
counter-move begins. Symmetric at the swing high for shorts.

Quality filter: only trade sweeps IN the direction of the weekly trend (a sweep
of the swing low in an uptrend = end of the pullback, not a falling knife).
Stop mandatory: ATR trailing stop via the engine (sl_atr), plus structural
invalidation (close below the swept low) and a target at the opposite
swing level.
"""
import pandas as pd

from src.strategies.base import Signals, Strategy
from src.strategies.indicators import confirmed_swings, mtf_ema


class SweepReclaim(Strategy):
    name = "rev_sweep_reclaim"
    family = "reversal"
    param_grid = {
        "swing": [8, 12],
        "weekly_span": [20],
        "sl_atr": [2.0, 3.0],
        "sl_trail": [True],
        "atr_window": [14],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        sh_lvl, sl_lvl, _ = confirmed_swings(df, int(p["swing"]), int(p["swing"]))
        wema = mtf_ema(df, "W", int(p["weekly_span"]))

        # Long: low pushed below the swing low, close back above it
        sweep_now = (df["low"] < sl_lvl) & (close > sl_lvl)
        reclaim_next = (df["low"].shift(1) < sl_lvl.shift(1)) & \
                       (close > sl_lvl) & (close.shift(1) <= sl_lvl.shift(1))
        entries = (sweep_now | reclaim_next) & (close > wema)
        # Exit: invalidation (close below the low) or target (prior swing high)
        exits = (close < sl_lvl) | (close > sh_lvl)

        # Short: symmetric at the swing high, only in a weekly downtrend
        sweep_s = (df["high"] > sh_lvl) & (close < sh_lvl)
        reclaim_s = (df["high"].shift(1) > sh_lvl.shift(1)) & \
                    (close < sh_lvl) & (close.shift(1) >= sh_lvl.shift(1))
        short_entries = (sweep_s | reclaim_s) & (close < wema)
        short_exits = (close > sh_lvl) | (close < sl_lvl)

        return Signals(entries=entries.fillna(False), exits=exits.fillna(False),
                       short_entries=short_entries.fillna(False),
                       short_exits=short_exits.fillna(False))
