"""Family: multi-timeframe — HTF bias, LTF entry, fixed R:R.

Core idea (fixing the structural error):
- The HIGHER timeframe (weekly EMA, optionally daily) only sets the overall
  frame/bias: are we long-biased (above the W-EMA) or short-biased (below)?
- The actual TRADES happen on a SMALL timeframe (1h) through
  frequent pullback entries → target 3–10 trades/week.
- FIXED reward-to-risk (2:1, 3:1): defined ATR stop, defined ATR target,
  no open trailing. At R:R 2:1 a ~40% hit rate is already profitable.

The earlier error: bias AND entry sat on the same high timeframe, hence
only 5–18 trades. Here both are cleanly separated.
"""
import pandas as pd

from src.strategies.base import Signals, Strategy
from src.strategies.indicators import ema, mtf_ema


class MtfPullback(Strategy):
    name = "mtf_pullback"
    family = "mtf"
    param_grid = {
        "weekly_span": [20],        # HTF bias (overall frame)
        "daily_span": [50],         # HTF-Feinbias (Alignment)
        "fast_ema": [20, 50],       # LTF-Pullback-Level (Entry-Zone)
        "sl_atr": [2.0],            # Stop-Distanz
        "tp_atr": [4.0, 6.0],       # target: 2:1 and 3:1
        "atr_window": [14],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        # HTF frame: weekly (and daily) EMA projected onto the 1h chart
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        dema = mtf_ema(df, "D", int(p["daily_span"]))
        bias_long = (close > wema) & (close > dema)
        bias_short = (close < wema) & (close < dema)

        # LTF entry: pullback + resumption. Price reclaims a fast EMA that is
        # MOVING in the trend direction (a cross event, not a steady state); filters
        # out the indiscriminate "EMA touched" that got ground up in chop.
        fast = ema(close, int(p["fast_ema"]))
        fast_rising = fast > fast.shift(1)
        fast_falling = fast < fast.shift(1)
        cross_up = (close > fast) & (close.shift(1) <= fast.shift(1))
        cross_down = (close < fast) & (close.shift(1) >= fast.shift(1))
        long_entry = bias_long & fast_rising & cross_up
        short_entry = bias_short & fast_falling & cross_down

        # Exit mainly via fixed SL/TP (engine). Losing the bias = safety net.
        long_exit = close < wema
        short_exit = close > wema
        return Signals(entries=long_entry.fillna(False), exits=long_exit.fillna(False),
                       short_entries=short_entry.fillna(False),
                       short_exits=short_exit.fillna(False))
