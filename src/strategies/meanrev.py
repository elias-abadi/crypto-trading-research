"""Familie: Mean-Reversion."""
import pandas as pd

from src.strategies.base import Signals, Strategy
from src.strategies.indicators import bollinger_z, rsi


class BollingerRevert(Strategy):
    name = "meanrev_bollinger"
    family = "meanrev"
    param_grid = {
        "window": [20, 50],
        "z_entry": [1.5, 2.0, 2.5],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        z = bollinger_z(df["close"], p["window"])
        entries = z < -p["z_entry"]
        exits = z >= 0
        short_entries = z > p["z_entry"]
        short_exits = z <= 0
        return Signals(entries=entries, exits=exits,
                       short_entries=short_entries, short_exits=short_exits)


class RsiRevert(Strategy):
    name = "meanrev_rsi"
    family = "meanrev"
    param_grid = {
        "window": [7, 14],
        "oversold": [20, 30],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        r = rsi(df["close"], p["window"])
        entries = r < p["oversold"]
        exits = r > 50
        short_entries = r > 100 - p["oversold"]
        short_exits = r < 50
        return Signals(entries=entries, exits=exits,
                       short_entries=short_entries, short_exits=short_exits)
