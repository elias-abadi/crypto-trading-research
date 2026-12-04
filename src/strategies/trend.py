"""Familie: Trendfolge."""
import pandas as pd

from src.strategies.base import Signals, Strategy
from src.strategies.indicators import ema


class EmaCross(Strategy):
    name = "trend_ema_cross"
    family = "trend"
    param_grid = {
        "fast": [10, 20, 30],
        "slow": [50, 100, 200],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        fast = ema(df["close"], p["fast"])
        slow = ema(df["close"], p["slow"])
        long_regime = fast > slow
        entries = long_regime & ~long_regime.shift(1, fill_value=False)
        exits = ~long_regime & long_regime.shift(1, fill_value=False)
        return Signals(entries=entries, exits=exits,
                       short_entries=exits.copy(), short_exits=entries.copy())


class TrendPullback(Strategy):
    """Trend via a long EMA, entry on a pullback to the short EMA."""
    name = "trend_pullback"
    family = "trend"
    param_grid = {
        "trend_ema": [100, 200],
        "pull_ema": [20, 30],
        "exit_bars": [10, 20],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        trend = ema(close, p["trend_ema"])
        pull = ema(close, p["pull_ema"])
        uptrend = close > trend
        touched = df["low"] <= pull
        entries = uptrend & touched & (close > pull)
        exits = entries.shift(p["exit_bars"], fill_value=False) | (close < trend)
        return Signals(entries=entries, exits=exits)
