"""Familie: Reversal — wo werden Gegenbewegungen eingeleitet?

Der strukturelle Marker: Sweep & Reclaim (Swing Failure Pattern).
Der Kurs stößt unter ein bestätigtes Swing-Tief (Stop-Jagd), wird aber sofort
zurückgekauft und schließt wieder darüber — die Stops sind abgeräumt, die
Gegenbewegung beginnt. Symmetrisch am Swing-Hoch für Shorts.

Qualitätsfilter: nur Sweeps IN Richtung des Weekly-Trends handeln (ein Sweep
des Swing-Tiefs im Aufwärtstrend = Ende des Pullbacks, nicht Gegentrend-Messer).
SL-Pflicht: ATR-Trailing-Stop über die Engine (sl_atr), dazu strukturelle
Invalidierung (Schluss unter dem gesweepten Tief) und Ziel am gegenüberliegenden
Swing-Level.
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

        # Long: Tief unter das Swing-Tief gestoßen, Schluss wieder darüber
        sweep_now = (df["low"] < sl_lvl) & (close > sl_lvl)
        reclaim_next = (df["low"].shift(1) < sl_lvl.shift(1)) & \
                       (close > sl_lvl) & (close.shift(1) <= sl_lvl.shift(1))
        entries = (sweep_now | reclaim_next) & (close > wema)
        # Exit: Invalidierung (Schluss unter dem Tief) oder Ziel (prior Swing-Hoch)
        exits = (close < sl_lvl) | (close > sh_lvl)

        # Short: symmetrisch am Swing-Hoch, nur im Weekly-Abwärtstrend
        sweep_s = (df["high"] > sh_lvl) & (close < sh_lvl)
        reclaim_s = (df["high"].shift(1) > sh_lvl.shift(1)) & \
                    (close < sh_lvl) & (close.shift(1) >= sh_lvl.shift(1))
        short_entries = (sweep_s | reclaim_s) & (close < wema)
        short_exits = (close > sh_lvl) | (close < sl_lvl)

        return Signals(entries=entries.fillna(False), exits=exits.fillna(False),
                       short_entries=short_entries.fillna(False),
                       short_exits=short_exits.fillna(False))
