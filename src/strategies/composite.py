"""Familie: Composite — eigene Strategie-Entwicklung (Claude).

RegimeSwitch: Kaufman Efficiency Ratio klassifiziert das Regime.
- Trending (ER hoch): Donchian-Breakout handeln (Trend mitnehmen)
- Ranging (ER niedrig): Bollinger-Reversion handeln (Range faden)
Hypothese: Krypto wechselt hart zwischen Trend- und Range-Phasen; eine einzelne
Familie ist immer in der falschen Hälfte des Marktes unterwegs. Der Switch
sollte den Drawdown der Einzelfamilien glätten.
"""
import pandas as pd

from src.strategies.base import Signals, Strategy
from src.strategies.indicators import bollinger_z, donchian, efficiency_ratio


class RegimeSwitch(Strategy):
    name = "composite_regime_switch"
    family = "composite"
    param_grid = {
        "er_window": [10, 20],
        "er_threshold": [0.3, 0.4],
        "breakout_window": [40, 55],
        "bb_window": [20, 30],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        er = efficiency_ratio(close, p["er_window"]).shift(1)  # Regime von gestern
        trending = er >= p["er_threshold"]

        upper, lower = donchian(df, p["breakout_window"])
        z = bollinger_z(close, p["bb_window"])

        trend_long = trending & (close > upper)
        trend_short = trending & (close < lower)
        range_long = ~trending & (z < -2.0)
        range_short = ~trending & (z > 2.0)

        entries = trend_long | range_long
        short_entries = trend_short | range_short
        # Exits: Trend-Trades beim Regimewechsel/Gegenausbruch raus,
        # Range-Trades bei Rückkehr zur Mitte
        exits = (trending & (close < lower)) | (~trending & (z >= 0)) | short_entries
        short_exits = (trending & (close > upper)) | (~trending & (z <= 0)) | entries
        return Signals(entries=entries, exits=exits,
                       short_entries=short_entries, short_exits=short_exits)
