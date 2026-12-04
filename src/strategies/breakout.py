"""Familie: Breakout."""
import pandas as pd

from src.strategies.base import Signals, Strategy
from src.strategies.indicators import donchian


class DonchianBreakout(Strategy):
    """Classic Turtle setup: breakout above the N-bar high, exit below the M-bar low."""
    name = "breakout_donchian"
    family = "breakout"
    param_grid = {
        "entry_window": [20, 55, 100],
        "exit_window": [10, 20],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        entry_upper, entry_lower = donchian(df, p["entry_window"])
        exit_upper, exit_lower = donchian(df, p["exit_window"])
        entries = df["close"] > entry_upper
        exits = df["close"] < exit_lower
        short_entries = df["close"] < entry_lower
        short_exits = df["close"] > exit_upper
        return Signals(entries=entries, exits=exits,
                       short_entries=short_entries, short_exits=short_exits)
