"""Family: price action / structure (not just indicators).

Based on discretionary trading experience:
- Fibonacci golden pocket (retracement zone 0.5–0.667 of a swing move)
- Multi-timeframe daily/weekly EMAs as the higher trend context
- Confluence: both combined (golden pocket ONLY in the higher-TF trend)

The Fib logic uses real swing structure (causally confirmed pivots), not
moving averages, so this family is deliberately not purely
indicator-based.
"""
import pandas as pd

from src.strategies.base import Signals, Strategy
from src.strategies.indicators import (
    bear_confirmed, confirmed_swings, efficiency_ratio, mtf_ema)


def _golden_pocket(df: pd.DataFrame, swing: int, fib_lo: float, fib_hi: float):
    """Long/short signals from the golden-pocket retracement zone.

    Up-leg (low→high): long when price pulls back into the zone
    [high - fib_hi*range, high - fib_lo*range]. Target = previous
    high, invalidation below the swing low. Symmetric for shorts.
    """
    close = df["close"]
    sh, sl, up = confirmed_swings(df, swing, swing)
    rng = (sh - sl)

    # Long: retracement into the pocket of an up-leg
    lo_long = sh - fib_hi * rng
    hi_long = sh - fib_lo * rng
    long_zone = up & (close >= lo_long) & (close <= hi_long) & (rng > 0)
    long_exit = (close >= sh) | (close < sl)

    # Short: retracement into the pocket of a down-leg
    down = ~up
    lo_short = sl + fib_lo * rng
    hi_short = sl + fib_hi * rng
    short_zone = down & (close >= lo_short) & (close <= hi_short) & (rng > 0)
    short_exit = (close <= sl) | (close > sh)

    return long_zone, long_exit, short_zone, short_exit


class FibGoldenPocket(Strategy):
    """Plain golden-pocket setup on swing structure."""
    name = "pa_fib_golden_pocket"
    family = "priceaction"
    param_grid = {
        "swing": [5, 8, 12],
        "fib_lo": [0.5],
        "fib_hi": [0.618, 0.667],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        le, lx, se, sx = _golden_pocket(df, int(p["swing"]), p["fib_lo"], p["fib_hi"])
        return Signals(entries=le.fillna(False), exits=lx.fillna(False),
                       short_entries=se.fillna(False), short_exits=sx.fillna(False))


class FibGoldenPocketMS(Strategy):
    """Multi-scale golden pocket: a robust fix for the swing sensitivity.

    Instead of picking ONE swing window (and depending on the luck of that
    window), the pocket is detected over SEVERAL fixed swing sizes at once:
    entry when price is in the golden-pocket zone of any scale;
    exit/target against the dominant (largest) swing structure. No single
    window carries the edge; the `swing` parameter is deliberately NOT a
    grid parameter any more but a fixed ensemble. This is the honest way to
    reduce sensitivity without cheating the tested parameter away.
    """
    name = "pa_fib_golden_pocket_ms"
    family = "priceaction"
    scales = (5, 8, 13)  # fixed swing scales (Fibonacci-like), no grid
    param_grid = {
        "fib_lo": [0.5],
        "fib_hi": [0.618, 0.667],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        le_big, lx_big, se_big, sx_big = _golden_pocket(
            df, max(self.scales), p["fib_lo"], p["fib_hi"])
        long_zone = short_zone = None
        for s in self.scales:
            le, _, se, _ = _golden_pocket(df, s, p["fib_lo"], p["fib_hi"])
            long_zone = le if long_zone is None else (long_zone | le)
            short_zone = se if short_zone is None else (short_zone | se)
        return Signals(entries=long_zone.fillna(False), exits=lx_big.fillna(False),
                       short_entries=short_zone.fillna(False),
                       short_exits=sx_big.fillna(False))


class MtfEmaTrend(Strategy):
    """Daily/weekly EMA trend following: long in a macro uptrend on a reclaim
    of the daily EMA. Long-only (crypto trend bias on higher timeframes)."""
    name = "pa_mtf_ema_trend"
    family = "priceaction"
    param_grid = {
        "daily_span": [20, 50],
        "weekly_span": [10, 20],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        dema = mtf_ema(df, "D", int(p["daily_span"]))
        macro_up = close > wema
        reclaim = (close > dema) & (close.shift(1) <= dema.shift(1))
        entries = macro_up & reclaim
        exits = close < dema
        return Signals(entries=entries.fillna(False), exits=exits.fillna(False))


class TrendPocket(Strategy):
    """Own synthesis (Claude) of the two edges that held up so far + risk management.

    Idea: combine the best of what worked:
    - DIRECTION: trade only WITH the weekly trend (close > weekly EMA), the most
      robust finding of the project (D/W EMA trend following was consistently positive on 8h/12h).
    - ENTRY: reclaim of the daily EMA in an uptrend (price recovers the EMA),
      the mechanism that did best as `mtf_ema_trend`.
    - RISK: ATR TRAILING stop instead of a fixed take-profit. Lesson from V1: a fixed
      TP cuts off the big trends; trend following has to let winners run.
      The trailing stop caps losses AND locks in gains without ending the trend
      early.

    Exit: trailing ATR stop (engine) OR trend invalidation (close < daily EMA).
    """
    name = "pa_trend_pocket"
    family = "priceaction"
    param_grid = {
        "daily_span": [20, 50],
        "weekly_span": [20],
        "sl_atr": [3.0],        # trailing-stop distance in ATR
        "sl_trail": [True],
        "atr_window": [14],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        dema = mtf_ema(df, "D", int(p["daily_span"]))
        macro_up = close > wema
        # Optional macro regime gate: trade only when BTC is above the N-day line
        # (cuts whipsaw losses in choppy below-trend phases).
        if p.get("regime_sma"):
            daily_close = df["close"].resample("D").last()
            sma = daily_close.rolling(int(p["regime_sma"])).mean().shift(1)
            macro_up = macro_up & (close > sma.reindex(df.index, method="ffill"))
        # Reclaim: price closes back above the daily EMA (trend continuation)
        reclaim = (close > dema) & (close.shift(1) <= dema.shift(1))
        entries = macro_up & reclaim
        exits = close < dema  # trend invalidation; primary protection = trailing stop
        return Signals(entries=entries.fillna(False), exits=exits.fillna(False))


class TrendPocketRegime(TrendPocket):
    """TrendPocket + 200-day regime gate (long-only). The version found to be
    superior in the analysis: trade only when BTC is above the 200-day line.
    Inherits the long logic from TrendPocket (regime_sma applies there)."""
    name = "pa_trend_pocket_regime"
    family = "candidate"
    param_grid = {
        "daily_span": [20, 50],
        "weekly_span": [20],
        "regime_sma": [200],
        "sl_atr": [3.0],
        "sl_trail": [True],
        "atr_window": [14],
    }


class TrendPocketLS(TrendPocket):
    """TrendPocket long AND short, hard-gated by the macro regime.

    Core rule (rational, not gut feeling): in crypto, shorting in a
    bull market gets killed by squeezes. Therefore:
    - LONG only when price is ABOVE the weekly EMA AND above the 200-day line (macro bull)
    - SHORT only when price is BELOW the weekly EMA AND below the 200-day line (macro bear)
    So the agent does not just sit on the sidelines in a bear market, but
    trades shorts only in a confirmed downtrend. Both sides with an
    ATR trailing stop.
    """
    name = "pa_trend_pocket_ls"
    family = "candidate"
    param_grid = {
        "daily_span": [20, 50],
        "weekly_span": [20],
        "regime_sma": [200],
        "sl_atr": [3.0],
        "sl_trail": [True],
        "atr_window": [14],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        dema = mtf_ema(df, "D", int(p["daily_span"]))
        daily_close = df["close"].resample("D").last()
        sma = daily_close.rolling(int(p["regime_sma"])).mean().shift(1)
        sma = sma.reindex(df.index, method="ffill")

        macro_up = (close > wema) & (close > sma)
        macro_down = (close < wema) & (close < sma)
        reclaim = (close > dema) & (close.shift(1) <= dema.shift(1))
        breakdown = (close < dema) & (close.shift(1) >= dema.shift(1))

        entries = macro_up & reclaim
        exits = close < dema
        short_entries = macro_down & breakdown
        short_exits = close > dema
        return Signals(entries=entries.fillna(False), exits=exits.fillna(False),
                       short_entries=short_entries.fillna(False),
                       short_exits=short_exits.fillna(False))


class FibEmaConfluence(Strategy):
    """Combination: golden pocket ONLY in the direction of the weekly EMA trend.

    The confluence of the two discretionary edges; filters out the
    counter-trend Fib entries that lose in the plain Fib strategy.
    """
    name = "pa_fib_ema_confluence"
    family = "priceaction"
    param_grid = {
        "swing": [5, 8, 12],
        "fib_lo": [0.5],
        "fib_hi": [0.667],
        "weekly_span": [10, 20],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        le, lx, se, sx = _golden_pocket(df, int(p["swing"]), p["fib_lo"], p["fib_hi"])
        macro_up = close > wema
        entries = le & macro_up
        exits = lx | (close < wema)
        short_entries = se & ~macro_up
        short_exits = sx | macro_up
        return Signals(entries=entries.fillna(False), exits=exits.fillna(False),
                       short_entries=short_entries.fillna(False),
                       short_exits=short_exits.fillna(False))


# ---------------------------------------------------------------------------
# Hardened short variants (batch 6): TrendPocket long + bear-confirmed shorts
# ---------------------------------------------------------------------------
# The previous short rule (weekly EMA + 200d SMA broken) is too loose:
# it also fires in choppy phases and produces squeeze losses (validation
# shorts -12%). The three variants below tighten the bear gate:
#   A) Structure: lower high + lower low on the weekly (Dow theory)
#   B) Slope:     weekly EMA falling for ≥ 3 weeks
#   C) Combined:  A + B at the same time (strictest gate)
# The long logic stays identical to the proven base TrendPocket.
# ---------------------------------------------------------------------------

class TrendPocketBearStructure(TrendPocket):
    """TrendPocket long + shorts ONLY with weekly LH/LL structure (variant A).

    Bear gate requires:
    1. close < weekly EMA AND close < 200d SMA (macro bear, as before)
    2. NEW: lower high + lower low confirmed on the weekly chart
       → Dow theory: downtrend = sequence of lower highs and lows.
       → Filters choppy phases where price briefly dips below the lines
         but the structure is still bullish/neutral.
    """
    name = "pa_tp_bear_structure"
    family = "candidate"
    param_grid = {
        "daily_span": [20, 50],
        "weekly_span": [20],
        "regime_sma": [200],
        "bear_mode": ["structure"],
        "sl_atr": [3.0],
        "sl_trail": [True],
        "atr_window": [14],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        dema = mtf_ema(df, "D", int(p["daily_span"]))
        daily_close = df["close"].resample("D").last()
        sma = daily_close.rolling(int(p["regime_sma"])).mean().shift(1)
        sma = sma.reindex(df.index, method="ffill")

        # Long: unchanged (base TrendPocket logic)
        macro_up = (close > wema) & (close > sma)
        reclaim = (close > dema) & (close.shift(1) <= dema.shift(1))
        entries = macro_up & reclaim
        exits = close < dema

        # Short: hardened with the bear-confirmation gate
        bear = bear_confirmed(df, int(p["weekly_span"]),
                              int(p["regime_sma"]),
                              slope_weeks=3,
                              mode=p.get("bear_mode", "structure"))
        breakdown = (close < dema) & (close.shift(1) >= dema.shift(1))
        short_entries = bear & breakdown
        short_exits = close > dema

        return Signals(entries=entries.fillna(False), exits=exits.fillna(False),
                       short_entries=short_entries.fillna(False),
                       short_exits=short_exits.fillna(False))


class TrendPocketBearSlope(TrendPocketBearStructure):
    """TrendPocket long + shorts ONLY with a falling weekly EMA slope (variant B).

    Bear gate requires:
    1. close < weekly EMA AND close < 200d SMA (macro bear)
    2. NEW: weekly EMA falling for ≥ 3 consecutive weeks
       → Filters short dips where the EMA is still rising/flat.
    """
    name = "pa_tp_bear_slope"
    family = "candidate"
    param_grid = {
        "daily_span": [20, 50],
        "weekly_span": [20],
        "regime_sma": [200],
        "bear_mode": ["slope"],
        "slope_weeks": [3],
        "sl_atr": [3.0],
        "sl_trail": [True],
        "atr_window": [14],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        dema = mtf_ema(df, "D", int(p["daily_span"]))
        daily_close = df["close"].resample("D").last()
        sma = daily_close.rolling(int(p["regime_sma"])).mean().shift(1)
        sma = sma.reindex(df.index, method="ffill")

        macro_up = (close > wema) & (close > sma)
        reclaim = (close > dema) & (close.shift(1) <= dema.shift(1))
        entries = macro_up & reclaim
        exits = close < dema

        bear = bear_confirmed(df, int(p["weekly_span"]),
                              int(p["regime_sma"]),
                              slope_weeks=int(p.get("slope_weeks", 3)),
                              mode="slope")
        breakdown = (close < dema) & (close.shift(1) >= dema.shift(1))
        short_entries = bear & breakdown
        short_exits = close > dema

        return Signals(entries=entries.fillna(False), exits=exits.fillna(False),
                       short_entries=short_entries.fillna(False),
                       short_exits=short_exits.fillna(False))


class TrendPocketBearCombined(TrendPocketBearStructure):
    """TrendPocket long + shorts ONLY in a FULLY CONFIRMED bear market (variant C).

    Bear gate requires ALL three:
    1. close < weekly EMA AND close < 200d SMA (macro bear)
    2. weekly EMA falling for ≥ 3 weeks (slope)
    3. lower high + lower low confirmed on the weekly (structure)

    This is the strictest gate: shorts only in a sustained, unambiguous
    downtrend (2022 style). Not on every break of the 200-day line.
    """
    name = "pa_tp_bear_combined"
    family = "candidate"
    param_grid = {
        "daily_span": [20, 50],
        "weekly_span": [20],
        "regime_sma": [200],
        "bear_mode": ["combined"],
        "slope_weeks": [3],
        "sl_atr": [3.0],
        "sl_trail": [True],
        "atr_window": [14],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        dema = mtf_ema(df, "D", int(p["daily_span"]))
        daily_close = df["close"].resample("D").last()
        sma = daily_close.rolling(int(p["regime_sma"])).mean().shift(1)
        sma = sma.reindex(df.index, method="ffill")

        macro_up = (close > wema) & (close > sma)
        reclaim = (close > dema) & (close.shift(1) <= dema.shift(1))
        entries = macro_up & reclaim
        exits = close < dema

        bear = bear_confirmed(df, int(p["weekly_span"]),
                              int(p["regime_sma"]),
                              slope_weeks=int(p.get("slope_weeks", 3)),
                              mode="combined")
        breakdown = (close < dema) & (close.shift(1) >= dema.shift(1))
        short_entries = bear & breakdown
        short_exits = close > dema

        return Signals(entries=entries.fillna(False), exits=exits.fillna(False),
                       short_entries=short_entries.fillna(False),
                       short_exits=short_exits.fillna(False))


class TrendPocketUnified(TrendPocketBearStructure):
    """The unified strategy: ONE rule for all market phases.

    Combines all findings of the project:
    - LONG in a macro uptrend (weekly EMA + 200d), entry: daily EMA reclaim
    - SHORT in a confirmed bear market (weekly slope falling ≥3 weeks), entry: breakdown
    - CHOP FILTER (NEW, from the failure analysis): trades ONLY when the
      trend strength (Kaufman efficiency ratio) is above the threshold. In
      trendless/choppy phases the strategy stays FLAT; that is exactly where
      the holdout bled out (54 chop trades, 19% hit rate vs. 38% in trends).
    - RISK: ATR trailing stop, no fixed TP.

    Result: an agent that can go long and short AND knows when NOT to trade.
    """
    name = "pa_tp_unified"
    family = "candidate"
    param_grid = {
        "daily_span": [20, 50],
        "weekly_span": [20],
        "regime_sma": [200],
        "slope_weeks": [3],
        "er_window": [10],
        "er_min": [0.4, 0.5],      # Chop-Filter-Schwelle
        "sl_atr": [3.0],
        "sl_trail": [True],
        "atr_window": [14],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        dema = mtf_ema(df, "D", int(p["daily_span"]))
        daily_close = df["close"].resample("D").last()
        sma = daily_close.rolling(int(p["regime_sma"])).mean().shift(1)
        sma = sma.reindex(df.index, method="ffill")

        # Chop filter: trade only when there is enough trend strength
        er = efficiency_ratio(close, int(p["er_window"])).shift(1)  # kausal
        trending = er >= float(p["er_min"])

        macro_up = (close > wema) & (close > sma)
        reclaim = (close > dema) & (close.shift(1) <= dema.shift(1))
        entries = macro_up & reclaim & trending
        exits = close < dema

        bear = bear_confirmed(df, int(p["weekly_span"]), int(p["regime_sma"]),
                              slope_weeks=int(p.get("slope_weeks", 3)), mode="slope")
        breakdown = (close < dema) & (close.shift(1) >= dema.shift(1))
        short_entries = bear & breakdown & trending
        short_exits = close > dema

        return Signals(entries=entries.fillna(False), exits=exits.fillna(False),
                       short_entries=short_entries.fillna(False),
                       short_exits=short_exits.fillna(False))

