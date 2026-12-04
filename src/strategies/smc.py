"""Family: Smart Money Concepts (SMC) — structural zone entries.

Addresses the core weakness of all previous strategies: ENTRY timing.
Instead of indicator crossings (EMA reclaim, EMA cross) these strategies
use real market-structure zones as entries:

- Order blocks: institutional zones, confirmed by structure breaks
- Fair value gaps: supply/demand imbalances (3-candle gaps)
- Liquidity sweeps: stop hunting/fake breakouts at prior extremes

All strategies share:
- HTF bias: weekly EMA (proven across the whole project)
- Structural stops: tight, at the invalidation point (not ATR-based)
- Optional chop filter (efficiency ratio, lesson from the failure analysis)
"""
import numpy as np
import pandas as pd

from src.strategies.base import Signals, Strategy
from src.strategies.indicators import (
    confirmed_swings, detect_fvg, detect_order_blocks, detect_sweep,
    efficiency_ratio, mtf_ema, volume_poc)


class SmcOrderBlockTrend(Strategy):
    """Order block + HTF trend: entry at institutional zones in the trend.

    The order block (last opposite candle before a structure break) marks
    a zone where institutional orders sat. Price returns there
    because demand/supply sits there.

    Stop: just beyond the OB (structural, tight).
    Exit: R:R via the engine (sl_stop/tp_stop) OR loss of the bias.
    """
    name = "smc_ob_trend"
    family = "smc"
    param_grid = {
        "weekly_span": [20],
        "swing_lb": [15, 25],       # lookback for the structure break
        "max_age": [40, 80],        # max bars until the OB return
        "rr": [2.5, 3.5],           # reward-to-risk ratio
        "er_min": [0.0, 0.3],       # chop filter (0 = off)
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        bias_long = close > wema
        bias_short = close < wema

        long_e, short_e, sl_l, sl_s = detect_order_blocks(
            df, int(p["swing_lb"]), int(p["max_age"]))

        # HTF-Bias-Filter
        long_e = long_e & bias_long
        short_e = short_e & bias_short

        # Chop-Filter
        er_min = float(p.get("er_min", 0))
        if er_min > 0:
            er = efficiency_ratio(close, 10).shift(1)
            trending = er >= er_min
            long_e = long_e & trending
            short_e = short_e & trending

        # structural stops → sl_stop/tp_stop as fractions
        sl_frac = pd.Series(np.nan, index=df.index)
        tp_frac = pd.Series(np.nan, index=df.index)
        rr = float(p["rr"])

        # Long: Stop = (entry - sl_price) / entry
        mask_l = long_e & sl_l.notna()
        if mask_l.any():
            stop_dist_l = ((close - sl_l) / close).clip(lower=0.003)
            sl_frac[mask_l] = stop_dist_l[mask_l]
            tp_frac[mask_l] = (stop_dist_l * rr)[mask_l]

        # Short: Stop = (sl_price - entry) / entry
        mask_s = short_e & sl_s.notna()
        if mask_s.any():
            stop_dist_s = ((sl_s - close) / close).clip(lower=0.003)
            sl_frac[mask_s] = stop_dist_s[mask_s]
            tp_frac[mask_s] = (stop_dist_s * rr)[mask_s]

        # loss of the bias as a safety-net exit
        long_exit = close < wema
        short_exit = close > wema

        return Signals(
            entries=long_e.fillna(False), exits=long_exit.fillna(False),
            short_entries=short_e.fillna(False), short_exits=short_exit.fillna(False),
            sl_stop=sl_frac, tp_stop=tp_frac)


class SmcFvgFill(Strategy):
    """Fair value gap fill + trend: entry when the market fills an imbalance.

    An FVG (3-candle gap) shows where the market moved too fast.
    When it returns into the gap ("fills" it), trade in the direction of the
    original move; the market confirms the direction.

    Stop: beyond the FVG boundary (structural).
    """
    name = "smc_fvg_fill"
    family = "smc"
    param_grid = {
        "weekly_span": [20],
        "max_age": [40, 80],        # max bars until the FVG is filled
        "rr": [2.0, 3.0],           # Risk-Reward
        "er_min": [0.0, 0.3],       # Chop-Filter
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        bias_long = close > wema
        bias_short = close < wema

        long_e, short_e, sl_l, sl_s = detect_fvg(df, int(p["max_age"]))

        long_e = long_e & bias_long
        short_e = short_e & bias_short

        er_min = float(p.get("er_min", 0))
        if er_min > 0:
            er = efficiency_ratio(close, 10).shift(1)
            trending = er >= er_min
            long_e = long_e & trending
            short_e = short_e & trending

        sl_frac = pd.Series(np.nan, index=df.index)
        tp_frac = pd.Series(np.nan, index=df.index)
        rr = float(p["rr"])

        mask_l = long_e & sl_l.notna()
        if mask_l.any():
            stop_dist_l = ((close - sl_l) / close).clip(lower=0.003)
            sl_frac[mask_l] = stop_dist_l[mask_l]
            tp_frac[mask_l] = (stop_dist_l * rr)[mask_l]

        mask_s = short_e & sl_s.notna()
        if mask_s.any():
            stop_dist_s = ((sl_s - close) / close).clip(lower=0.003)
            sl_frac[mask_s] = stop_dist_s[mask_s]
            tp_frac[mask_s] = (stop_dist_s * rr)[mask_s]

        long_exit = close < wema
        short_exit = close > wema

        return Signals(
            entries=long_e.fillna(False), exits=long_exit.fillna(False),
            short_entries=short_e.fillna(False), short_exits=short_exit.fillna(False),
            sl_stop=sl_frac, tp_stop=tp_frac)


class SmcSweepReclaim(Strategy):
    """Liquidity sweep + reclaim: entry after stop hunting at prior extremes.

    IMPROVEMENT vs. batch 7 SweepReclaim (failed, Sharpe 0.02):
    - OLD: no wick quality filter → too much noise
    - NEW: the wick must reach ≥ min_wick_atr × ATR beyond the extreme
    - NEW: HTF bias (weekly EMA) filters counter-trend sweeps
    - NEW: structural stop (just beyond the sweep wick, VERY tight)

    The tight stop is the key: a small 1R → a large R:R on success.
    """
    name = "smc_sweep_reclaim"
    family = "smc"
    param_grid = {
        "weekly_span": [20],
        "lookback": [15, 25],           # bars for the prior extreme
        "min_wick_atr": [0.3, 0.7],     # sweep quality
        "rr": [2.5, 4.0],              # Risk-Reward
        "er_min": [0.0, 0.3],           # Chop-Filter
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        bias_long = close > wema
        bias_short = close < wema

        long_e, short_e, sl_l, sl_s = detect_sweep(
            df, int(p["lookback"]), float(p["min_wick_atr"]))

        long_e = long_e & bias_long
        short_e = short_e & bias_short

        er_min = float(p.get("er_min", 0))
        if er_min > 0:
            er = efficiency_ratio(close, 10).shift(1)
            trending = er >= er_min
            long_e = long_e & trending
            short_e = short_e & trending

        sl_frac = pd.Series(np.nan, index=df.index)
        tp_frac = pd.Series(np.nan, index=df.index)
        rr = float(p["rr"])

        mask_l = long_e & sl_l.notna()
        if mask_l.any():
            stop_dist_l = ((close - sl_l) / close).clip(lower=0.003)
            sl_frac[mask_l] = stop_dist_l[mask_l]
            tp_frac[mask_l] = (stop_dist_l * rr)[mask_l]

        mask_s = short_e & sl_s.notna()
        if mask_s.any():
            stop_dist_s = ((sl_s - close) / close).clip(lower=0.003)
            sl_frac[mask_s] = stop_dist_s[mask_s]
            tp_frac[mask_s] = (stop_dist_s * rr)[mask_s]

        long_exit = close < wema
        short_exit = close > wema

        return Signals(
            entries=long_e.fillna(False), exits=long_exit.fillna(False),
            short_entries=short_e.fillna(False), short_exits=short_exit.fillna(False),
            sl_stop=sl_frac, tp_stop=tp_frac)


class SmcConfluence(Strategy):
    """Confluence: entry ONLY when ≥2 of the 3 SMC patterns occur at once.

    The strongest finding of the project (batch 2): confluence of several
    signals beats single signals. Here: OB + FVG + sweep, at least
    2 must fire at the same time.

    Highest selectivity, lowest frequency, but (hypothesis) the highest
    hit rate.
    """
    name = "smc_confluence"
    family = "smc"
    param_grid = {
        "weekly_span": [20],
        "swing_lb": [20],           # OB-Parameter
        "ob_max_age": [60],
        "fvg_max_age": [60],
        "sweep_lb": [20],
        "min_wick_atr": [0.5],
        "rr": [3.0, 4.0],
        "min_signals": [2],         # Mindest-Confluence
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        bias_long = close > wema
        bias_short = close < wema

        # detect all 3 SMC patterns
        ob_l, ob_s, ob_sl_l, ob_sl_s = detect_order_blocks(
            df, int(p["swing_lb"]), int(p["ob_max_age"]))
        fvg_l, fvg_s, fvg_sl_l, fvg_sl_s = detect_fvg(
            df, int(p["fvg_max_age"]))
        sw_l, sw_s, sw_sl_l, sw_sl_s = detect_sweep(
            df, int(p["sweep_lb"]), float(p["min_wick_atr"]))

        # confluence count
        min_sig = int(p["min_signals"])
        long_count = ob_l.astype(int) + fvg_l.astype(int) + sw_l.astype(int)
        short_count = ob_s.astype(int) + fvg_s.astype(int) + sw_s.astype(int)

        long_e = (long_count >= min_sig) & bias_long
        short_e = (short_count >= min_sig) & bias_short

        # stop: tightest available structural stop
        sl_frac = pd.Series(np.nan, index=df.index)
        tp_frac = pd.Series(np.nan, index=df.index)
        rr = float(p["rr"])

        # long: take the best (tightest) stop of the available SMC stops
        for sl_source in [ob_sl_l, fvg_sl_l, sw_sl_l]:
            mask = long_e & sl_source.notna() & sl_frac.isna()
            if mask.any():
                stop_dist = ((close - sl_source) / close).clip(lower=0.003)
                sl_frac[mask] = stop_dist[mask]
                tp_frac[mask] = (stop_dist * rr)[mask]

        for sl_source in [ob_sl_s, fvg_sl_s, sw_sl_s]:
            mask = short_e & sl_source.notna() & sl_frac.isna()
            if mask.any():
                stop_dist = ((sl_source - close) / close).clip(lower=0.003)
                sl_frac[mask] = stop_dist[mask]
                tp_frac[mask] = (stop_dist * rr)[mask]

        long_exit = close < wema
        short_exit = close > wema

        return Signals(
            entries=long_e.fillna(False), exits=long_exit.fillna(False),
            short_entries=short_e.fillna(False), short_exits=short_exit.fillna(False),
            sl_stop=sl_frac, tp_stop=tp_frac)


# ---------------------------------------------------------------------------
# HYBRID STRATEGIES: SMC entries + proven TrendPocket logic
# ---------------------------------------------------------------------------
# The core idea: the existing TrendPocket has good risk management
# (ATR trailing, weekly+200d regime gate, bear-slope shorts) but weak
# entry timing (EMA reclaim). The SMC strategies have structural entries
# (OB/FVG/sweep) but only use a simple weekly EMA bias.
#
# The hybrids combine the best of both:
# - BIAS: TrendPocket regime (weekly EMA + 200d SMA + bear slope for shorts)
# - ENTRY: SMC zones (OB/FVG/sweep) instead of the EMA reclaim
# - RISK: ATR trailing stop (proven) OR structural stop (new)
# ---------------------------------------------------------------------------

from src.strategies.indicators import bear_confirmed


class HybridSmcTrendPocket(Strategy):
    """TrendPocket bias + SMC entry (OB or sweep) + ATR trailing.

    This is the direct comparison: same frame as the proven
    TrendPocket, but instead of 'price reclaims the daily EMA' the entry
    is at an order-block or sweep zone.

    Long:  close > weekly EMA AND close > 200d → OB/sweep entry
    Short: bear slope confirmed → OB/sweep entry
    Stop:  ATR trailing (proven, 3×ATR)
    """
    name = "hybrid_smc_tp"
    family = "smc"
    param_grid = {
        "daily_span": [20],
        "weekly_span": [20],
        "regime_sma": [200],
        "swing_lb": [15, 25],
        "sweep_lb": [15, 25],
        "min_wick_atr": [0.3, 0.7],
        "sl_atr": [3.0],
        "sl_trail": [True],
        "atr_window": [14],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        dema = mtf_ema(df, "D", int(p["daily_span"]))
        daily_close = close.resample("D").last()
        sma = daily_close.rolling(int(p["regime_sma"])).mean().shift(1)
        sma = sma.reindex(df.index, method="ffill")

        # regime: identical to TrendPocket
        macro_up = (close > wema) & (close > sma)

        # SMC entries: OB + sweep (the strongest single patterns)
        ob_l, ob_s, _, _ = detect_order_blocks(df, int(p["swing_lb"]))
        sw_l, sw_s, _, _ = detect_sweep(
            df, int(p["sweep_lb"]), float(p["min_wick_atr"]))

        # long: SMC entry in the bull regime
        entries = macro_up & (ob_l | sw_l)
        exits = close < dema  # trend invalidation (as in TrendPocket)

        # Short: Bear-Slope-Gate + SMC-Entry
        bear = bear_confirmed(df, int(p["weekly_span"]),
                              int(p["regime_sma"]), slope_weeks=3,
                              mode="slope")
        short_entries = bear & (ob_s | sw_s)
        short_exits = close > dema

        # ATR trailing stop via the engine (as in TrendPocket)
        return Signals(
            entries=entries.fillna(False), exits=exits.fillna(False),
            short_entries=short_entries.fillna(False),
            short_exits=short_exits.fillna(False))


class HybridSmcFvgTrend(Strategy):
    """TrendPocket bias + FVG fill entry + ATR trailing.

    Fair value gaps as entry timing: the market left a gap
    (moved too fast) and returns → entry in the trend direction.
    Combined with the proven TrendPocket regime gate.
    """
    name = "hybrid_fvg_tp"
    family = "smc"
    param_grid = {
        "daily_span": [20],
        "weekly_span": [20],
        "regime_sma": [200],
        "max_age": [40, 80],
        "sl_atr": [3.0],
        "sl_trail": [True],
        "atr_window": [14],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        dema = mtf_ema(df, "D", int(p["daily_span"]))
        daily_close = close.resample("D").last()
        sma = daily_close.rolling(int(p["regime_sma"])).mean().shift(1)
        sma = sma.reindex(df.index, method="ffill")

        macro_up = (close > wema) & (close > sma)

        fvg_l, fvg_s, _, _ = detect_fvg(df, int(p["max_age"]))

        entries = macro_up & fvg_l
        exits = close < dema

        bear = bear_confirmed(df, int(p["weekly_span"]),
                              int(p["regime_sma"]), slope_weeks=3,
                              mode="slope")
        short_entries = bear & fvg_s
        short_exits = close > dema

        return Signals(
            entries=entries.fillna(False), exits=exits.fillna(False),
            short_entries=short_entries.fillna(False),
            short_exits=short_exits.fillna(False))


class HybridSmcAll(Strategy):
    """TrendPocket bias + ALL SMC patterns (OB|FVG|sweep) + chop filter.

    The maximal combination: each of the 3 SMC entry types fires a
    trade, BUT only in the right regime (TrendPocket gates) AND only with
    sufficient trend strength (chop filter from the failure analysis).

    Hypothesis: more entry opportunities (frequency!) with the same
    risk management. The chop filter cuts the wrong entries.
    """
    name = "hybrid_smc_all"
    family = "smc"
    param_grid = {
        "daily_span": [20],
        "weekly_span": [20],
        "regime_sma": [200],
        "swing_lb": [20],
        "sweep_lb": [20],
        "fvg_max_age": [60],
        "min_wick_atr": [0.5],
        "er_min": [0.3, 0.5],
        "sl_atr": [3.0],
        "sl_trail": [True],
        "atr_window": [14],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        dema = mtf_ema(df, "D", int(p["daily_span"]))
        daily_close = close.resample("D").last()
        sma = daily_close.rolling(int(p["regime_sma"])).mean().shift(1)
        sma = sma.reindex(df.index, method="ffill")

        macro_up = (close > wema) & (close > sma)

        # all 3 SMC patterns
        ob_l, ob_s, _, _ = detect_order_blocks(df, int(p["swing_lb"]))
        fvg_l, fvg_s, _, _ = detect_fvg(df, int(p["fvg_max_age"]))
        sw_l, sw_s, _, _ = detect_sweep(
            df, int(p["sweep_lb"]), float(p["min_wick_atr"]))

        any_smc_long = ob_l | fvg_l | sw_l
        any_smc_short = ob_s | fvg_s | sw_s

        # Chop-Filter
        er = efficiency_ratio(close, 10).shift(1)
        trending = er >= float(p["er_min"])

        entries = macro_up & any_smc_long & trending
        exits = close < dema

        bear = bear_confirmed(df, int(p["weekly_span"]),
                              int(p["regime_sma"]), slope_weeks=3,
                              mode="slope")
        short_entries = bear & any_smc_short & trending
        short_exits = close > dema

        return Signals(
            entries=entries.fillna(False), exits=exits.fillna(False),
            short_entries=short_entries.fillna(False),
            short_exits=short_exits.fillna(False))


# ---------------------------------------------------------------------------
# "BEST-OF": combination of the strongest elements from ALL tests
# ---------------------------------------------------------------------------
# What worked (from the 90d multi-coin run + discovery):
#   + Confluence (>=2 SMC) → 4/6 positive, DD -0.5% (BEST finding)
#   + FVG alone → active, XRP +24%, ETH +10.8% (but DD too high)
#   + Weekly EMA as a light bias (not the 200d gate → that blocks everything!)
#   + Structural stops (tight, beyond OB/FVG/wick)
#   + Chop filter ER ≥ 0.3 (reduces noise trades)
#
# What did NOT work:
#   - 200d + weekly EMA regime gate → 0 trades in the bear market
#   - OB or sweep ALONE → too little edge
#   - No chop filter → wrong entries in sideways phases
# ---------------------------------------------------------------------------

from src.strategies.indicators import atr, ema


class SmcBestOf(Strategy):
    """Best of everything: light bias + SMC entry + chop filter + BE stop.

    Combines:
    - BIAS: weekly EMA only (NOT the 200d → we saw that it blocks everything)
    - ENTRY: any SMC type (OB | FVG | sweep), at least 1 signal
    - FILTER: efficiency ratio >= er_min (chop filter)
    - STOP: structural (beyond the SMC level) + TP at R:R
    - SHORTS: allowed below the weekly EMA (no bear-slope gate needed)
    """
    name = "smc_bestof"
    family = "smc"
    param_grid = {
        "weekly_span": [20],
        "swing_lb": [20],
        "fvg_max_age": [40, 80],
        "sweep_lb": [20],
        "min_wick_atr": [0.5],
        "rr": [2.5, 3.5],
        "er_min": [0.2, 0.4],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        bias_long = close > wema
        bias_short = close < wema

        # all 3 SMC patterns
        ob_l, ob_s, ob_sl_l, ob_sl_s = detect_order_blocks(
            df, int(p["swing_lb"]))
        fvg_l, fvg_s, fvg_sl_l, fvg_sl_s = detect_fvg(
            df, int(p["fvg_max_age"]))
        sw_l, sw_s, sw_sl_l, sw_sl_s = detect_sweep(
            df, int(p["sweep_lb"]), float(p["min_wick_atr"]))

        any_long = ob_l | fvg_l | sw_l
        any_short = ob_s | fvg_s | sw_s

        # Chop-Filter
        er = efficiency_ratio(close, 10).shift(1)
        trending = er >= float(p["er_min"])

        long_e = bias_long & any_long & trending
        short_e = bias_short & any_short & trending

        # Strukturelle Stops
        sl_frac = pd.Series(np.nan, index=df.index)
        tp_frac = pd.Series(np.nan, index=df.index)
        rr = float(p["rr"])

        for sl_src in [ob_sl_l, fvg_sl_l, sw_sl_l]:
            mask = long_e & sl_src.notna() & sl_frac.isna()
            if mask.any():
                sd = ((close - sl_src) / close).clip(lower=0.003)
                sl_frac[mask] = sd[mask]
                tp_frac[mask] = (sd * rr)[mask]

        for sl_src in [ob_sl_s, fvg_sl_s, sw_sl_s]:
            mask = short_e & sl_src.notna() & sl_frac.isna()
            if mask.any():
                sd = ((sl_src - close) / close).clip(lower=0.003)
                sl_frac[mask] = sd[mask]
                tp_frac[mask] = (sd * rr)[mask]

        return Signals(
            entries=long_e.fillna(False),
            exits=(close < wema).fillna(False),
            short_entries=short_e.fillna(False),
            short_exits=(close > wema).fillna(False),
            sl_stop=sl_frac, tp_stop=tp_frac)


class SmcAdaptive(Strategy):
    """Adaptive: trending → 1 signal is enough, choppy → needs confluence.

    The core finding: confluence (>=2) has the best DD but too
    few trades. Single signals (FVG) have many trades but too much DD.

    Solution: in a trend (high ER) 1 SMC signal is enough, in chop
    >=2 confluence is required. This should combine both.
    """
    name = "smc_adaptive"
    family = "smc"
    param_grid = {
        "weekly_span": [20],
        "swing_lb": [20],
        "fvg_max_age": [40, 80],
        "sweep_lb": [20],
        "min_wick_atr": [0.5],
        "rr": [2.5, 3.5],
        "er_trend": [0.4],       # from here = trend → 1 signal is enough
        "er_chop": [0.2],        # darunter = Chop → braucht >=2
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))
        bias_long = close > wema
        bias_short = close < wema

        ob_l, ob_s, ob_sl_l, ob_sl_s = detect_order_blocks(
            df, int(p["swing_lb"]))
        fvg_l, fvg_s, fvg_sl_l, fvg_sl_s = detect_fvg(
            df, int(p["fvg_max_age"]))
        sw_l, sw_s, sw_sl_l, sw_sl_s = detect_sweep(
            df, int(p["sweep_lb"]), float(p["min_wick_atr"]))

        # Confluence-Score
        long_count = ob_l.astype(int) + fvg_l.astype(int) + sw_l.astype(int)
        short_count = ob_s.astype(int) + fvg_s.astype(int) + sw_s.astype(int)

        er = efficiency_ratio(close, 10).shift(1)
        is_trending = er >= float(p["er_trend"])
        is_chop = (er >= float(p["er_chop"])) & ~is_trending

        # Trending: 1 Signal reicht, Chop: braucht >=2
        long_e = bias_long & (
            (is_trending & (long_count >= 1)) |
            (is_chop & (long_count >= 2))
        )
        short_e = bias_short & (
            (is_trending & (short_count >= 1)) |
            (is_chop & (short_count >= 2))
        )

        # Strukturelle Stops
        sl_frac = pd.Series(np.nan, index=df.index)
        tp_frac = pd.Series(np.nan, index=df.index)
        rr = float(p["rr"])

        for sl_src in [ob_sl_l, fvg_sl_l, sw_sl_l]:
            mask = long_e & sl_src.notna() & sl_frac.isna()
            if mask.any():
                sd = ((close - sl_src) / close).clip(lower=0.003)
                sl_frac[mask] = sd[mask]
                tp_frac[mask] = (sd * rr)[mask]

        for sl_src in [ob_sl_s, fvg_sl_s, sw_sl_s]:
            mask = short_e & sl_src.notna() & sl_frac.isna()
            if mask.any():
                sd = ((sl_src - close) / close).clip(lower=0.003)
                sl_frac[mask] = sd[mask]
                tp_frac[mask] = (sd * rr)[mask]

        return Signals(
            entries=long_e.fillna(False),
            exits=(close < wema).fillna(False),
            short_entries=short_e.fillna(False),
            short_exits=(close > wema).fillna(False),
            sl_stop=sl_frac, tp_stop=tp_frac)


class SmcElite(Strategy):
    """Elite: confluence >=2, NO regime gate, purely structural.

    Why no regime gate? Because:
    - 200d gate → 0 trades in the bear market (tested, proven)
    - weekly EMA as an exit is enough (safety net)
    - confluence >=2 already IS the filter (4/6 positive in the 90d test)

    This is the purest variant: only market structure, no
    indicators for the entry. Shorts exactly like longs.
    """
    name = "smc_elite"
    family = "smc"
    param_grid = {
        "weekly_span": [20],
        "swing_lb": [15, 25],
        "fvg_max_age": [40, 80],
        "sweep_lb": [15, 25],
        "min_wick_atr": [0.3, 0.7],
        "rr": [2.5, 3.5],
        "min_signals": [2],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", int(p["weekly_span"]))

        ob_l, ob_s, ob_sl_l, ob_sl_s = detect_order_blocks(
            df, int(p["swing_lb"]))
        fvg_l, fvg_s, fvg_sl_l, fvg_sl_s = detect_fvg(
            df, int(p["fvg_max_age"]))
        sw_l, sw_s, sw_sl_l, sw_sl_s = detect_sweep(
            df, int(p["sweep_lb"]), float(p["min_wick_atr"]))

        long_count = ob_l.astype(int) + fvg_l.astype(int) + sw_l.astype(int)
        short_count = ob_s.astype(int) + fvg_s.astype(int) + sw_s.astype(int)

        min_sig = int(p["min_signals"])
        long_e = long_count >= min_sig
        short_e = short_count >= min_sig

        sl_frac = pd.Series(np.nan, index=df.index)
        tp_frac = pd.Series(np.nan, index=df.index)
        rr = float(p["rr"])

        for sl_src in [ob_sl_l, fvg_sl_l, sw_sl_l]:
            mask = long_e & sl_src.notna() & sl_frac.isna()
            if mask.any():
                sd = ((close - sl_src) / close).clip(lower=0.003)
                sl_frac[mask] = sd[mask]
                tp_frac[mask] = (sd * rr)[mask]

        for sl_src in [ob_sl_s, fvg_sl_s, sw_sl_s]:
            mask = short_e & sl_src.notna() & sl_frac.isna()
            if mask.any():
                sd = ((sl_src - close) / close).clip(lower=0.003)
                sl_frac[mask] = sd[mask]
                tp_frac[mask] = (sd * rr)[mask]

        # weekly EMA only as a safety-net exit, NOT as an entry filter
        return Signals(
            entries=long_e.fillna(False),
            exits=(close < wema).fillna(False),
            short_entries=short_e.fillna(False),
            short_exits=(close > wema).fillna(False),
            sl_stop=sl_frac, tp_stop=tp_frac)


# ---------------------------------------------------------------------------
# FINAL STRATEGY: frozen params, deploy-ready
# ---------------------------------------------------------------------------
# Combines the strongest elements from ALL tests:
#
# From smc_adaptive (PF 2.53, highest):
#   → ER-based regime switch (trend: 1 signal, chop: >=2)
# From smc_elite (Sharpe +1.42, most consistent):
#   → confluence filter as the core quality gate
# From smc_bestof (ret +9.6%, highest return):
#   → all 3 SMC patterns (OB+FVG+sweep) as the entry pool
# From all tests:
#   → weekly EMA as a light bias (NOT the 200d!)
#   → structural stops (tight, beyond the SMC level)
#   → 8h as the primary timeframe
#
# FROZEN PARAMS: do not optimise any further!
# ---------------------------------------------------------------------------

class SmcFinal(Strategy):
    """FINAL strategy: adaptive SMC confluence, frozen params.

    Rules:
    1. BIAS: weekly EMA-20 → long above, short below
    2. REGIME: ER(10) >= 0.4 = trend, 0.2-0.4 = chop, <0.2 = no trade
    3. ENTRY (trend): 1 SMC signal is enough (OB or FVG or sweep)
    4. ENTRY (chop): at least 2 SMC signals at the same time (confluence)
    5. STOP: structural, just beyond the SMC level (OB/FVG/wick)
    6. TARGET: 3.5:1 R:R (fixed take-profit)
    7. EXIT: loss of the bias (close below the weekly EMA) as a safety net
    """
    name = "smc_final"
    family = "smc"

    # FROZEN params: 1 combination, no grid any more
    param_grid = {
        "weekly_span": [20],
        "swing_lb": [20],
        "fvg_max_age": [40],
        "sweep_lb": [20],
        "min_wick_atr": [0.5],
        "rr": [3.5],
        "er_trend": [0.4],
        "er_chop": [0.2],
    }

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        close = df["close"]
        wema = mtf_ema(df, "W", 20)
        bias_long = close > wema
        bias_short = close < wema

        # detect all 3 SMC patterns
        ob_l, ob_s, ob_sl_l, ob_sl_s = detect_order_blocks(df, 20)
        fvg_l, fvg_s, fvg_sl_l, fvg_sl_s = detect_fvg(df, 40)
        sw_l, sw_s, sw_sl_l, sw_sl_s = detect_sweep(df, 20, 0.5)

        # Confluence-Score
        long_count = ob_l.astype(int) + fvg_l.astype(int) + sw_l.astype(int)
        short_count = ob_s.astype(int) + fvg_s.astype(int) + sw_s.astype(int)

        # regime detection
        er = efficiency_ratio(close, 10).shift(1)
        is_trend = er >= 0.4
        is_chop = (er >= 0.2) & (er < 0.4)
        # ER < 0.2 = dead zone, no trade

        # Adaptiver Entry
        long_e = bias_long & (
            (is_trend & (long_count >= 1)) |
            (is_chop & (long_count >= 2))
        )
        short_e = bias_short & (
            (is_trend & (short_count >= 1)) |
            (is_chop & (short_count >= 2))
        )

        # Strukturelle Stops + R:R Target
        sl_frac = pd.Series(np.nan, index=df.index)
        tp_frac = pd.Series(np.nan, index=df.index)
        rr = 3.5

        for sl_src in [ob_sl_l, fvg_sl_l, sw_sl_l]:
            mask = long_e & sl_src.notna() & sl_frac.isna()
            if mask.any():
                sd = ((close - sl_src) / close).clip(lower=0.003)
                sl_frac[mask] = sd[mask]
                tp_frac[mask] = (sd * rr)[mask]

        for sl_src in [ob_sl_s, fvg_sl_s, sw_sl_s]:
            mask = short_e & sl_src.notna() & sl_frac.isna()
            if mask.any():
                sd = ((sl_src - close) / close).clip(lower=0.003)
                sl_frac[mask] = sd[mask]
                tp_frac[mask] = (sd * rr)[mask]

        return Signals(
            entries=long_e.fillna(False),
            exits=(close < wema).fillna(False),
            short_entries=short_e.fillna(False),
            short_exits=(close > wema).fillna(False),
            sl_stop=sl_frac, tp_stop=tp_frac)



class SmcVpoc(SmcFinal):
    """smc_final + volume-profile POC confluence.

    Additional condition: an SMC setup is traded ONLY when price is close
    to the POC (point of control = price level with the most volume), i.e.
    at a real, volume-confirmed support/resistance. Goal: raise entry
    quality (fewer false signals in structurally irrelevant zones).
    """
    name = "smc_vpoc"
    family = "smc"
    param_grid = {
        "weekly_span": [20], "swing_lb": [20], "fvg_max_age": [40], "sweep_lb": [20],
        "min_wick_atr": [0.5], "rr": [3.5], "er_trend": [0.4], "er_chop": [0.2],
        "poc_window": [120], "poc_tol": [0.02],
    }

    def signals(self, df, p):
        sig = super().signals(df, p)
        poc = volume_poc(df, int(p.get("poc_window", 120)), 24)
        near_poc = ((df["close"] - poc).abs() / df["close"] <= float(p.get("poc_tol", 0.02)))
        near_poc = near_poc.fillna(False)
        # entries only with POC confluence; stops/targets/exits unchanged
        entries = sig.entries & near_poc
        shorts = sig.short_entries & near_poc if sig.short_entries is not None else None
        # keep sl/tp only where an entry remains
        sl = sig.sl_stop.where(entries | (shorts if shorts is not None else False))
        tp = sig.tp_stop.where(entries | (shorts if shorts is not None else False))
        return Signals(entries=entries, exits=sig.exits,
                       short_entries=shorts, short_exits=sig.short_exits,
                       sl_stop=sl, tp_stop=tp)


# ---------------------------------------------------------------------------
# TRADER INPUT (2026-07): exit mechanics + structure/equilibrium filters
# ---------------------------------------------------------------------------
# Three ISOLATED variants of smc_final. Each changes EXACTLY ONE thing
# relative to smc_final so that the effect can be attributed cleanly (A/B vs.
# smc_final). Do NOT bundle them, or the DSR bar rises without attribution.
# ---------------------------------------------------------------------------

class SmcFinalTrail(SmcFinal):
    """smc_final, but exit via a trailing stop instead of the fixed 3.5R target.

    Addresses the #1 observation from manual review: "trades were in profit, then
    ran into the stop because targets were too far". The structural stop is trailed
    (struct_trail), so gains are locked in during the run. no_tp=True tests pure
    trailing (no distant target), no_tp=False = trailing + 3.5R cap (whichever comes first).

    Entries/stops IDENTICAL to smc_final; only the exit mechanics change.
    """
    name = "smc_final_trail"
    family = "smc"
    param_grid = {**SmcFinal.param_grid,
                  "struct_trail": [True], "no_tp": [False, True]}
    # signals() inherited from SmcFinal; trailing/no_tp apply in the engine.


class SmcStruct(SmcFinal):
    """smc_final + market-structure gate (higher high/lower low).

    Addresses the point "do not short into higher highs, wait for confirmation
    of the reversal". Uses confirmed_swings (causal zigzag structure):
      - long only in an up-leg (last low before last high)
      - short only in a down-leg (no short against an HH structure)

    Only the entry is filtered additionally; stops/targets/exits as in smc_final.
    """
    name = "smc_struct"
    family = "smc"
    param_grid = {**SmcFinal.param_grid,
                  "swing_left": [5], "swing_right": [5]}

    def signals(self, df, p):
        sig = super().signals(df, p)
        _, _, up_leg = confirmed_swings(
            df, int(p.get("swing_left", 5)), int(p.get("swing_right", 5)))
        up_leg = up_leg.fillna(False)
        entries = sig.entries & up_leg            # long only with the structure
        shorts = sig.short_entries & (~up_leg)    # short only in a down-leg
        keep = entries | shorts
        return Signals(entries=entries, exits=sig.exits,
                       short_entries=shorts, short_exits=sig.short_exits,
                       sl_stop=sig.sl_stop.where(keep),
                       tp_stop=sig.tp_stop.where(keep))


class SmcEquilibrium(SmcFinal):
    """smc_final + equilibrium filter (premium/discount, 0.5 Fib).

    Equilibrium = middle between the last confirmed swing high and
    swing low. Long only in discount (price < EQ = "cheap"), short
    only in premium (price > EQ = "expensive"). This avoids longs AFTER a
    massive impulse (price already deep in premium) and shorts after a
    sell-off (deep in discount).

    Only the entry is filtered; stops/targets/exits as in smc_final.
    """
    name = "smc_equilibrium"
    family = "smc"
    param_grid = {**SmcFinal.param_grid,
                  "swing_left": [5], "swing_right": [5], "eq_tol": [0.0]}

    def signals(self, df, p):
        sig = super().signals(df, p)
        sh, sl_sw, _ = confirmed_swings(
            df, int(p.get("swing_left", 5)), int(p.get("swing_right", 5)))
        eq = (sh + sl_sw) / 2.0
        tol = float(p.get("eq_tol", 0.0))
        discount = (df["close"] <= eq * (1 + tol)).fillna(False)  # billig -> Long
        premium = (df["close"] >= eq * (1 - tol)).fillna(False)   # teuer -> Short
        entries = sig.entries & discount
        shorts = sig.short_entries & premium
        keep = entries | shorts
        return Signals(entries=entries, exits=sig.exits,
                       short_entries=shorts, short_exits=sig.short_exits,
                       sl_stop=sig.sl_stop.where(keep),
                       tp_stop=sig.tp_stop.where(keep))


class SmcCombo(SmcFinal):
    """smc_final + switchable entry filters (structure + equilibrium).

    A building block for the combo sweep: use_struct/use_equi as 0/1 flags so
    that the same class produces all 4 entry combinations. The exit improvements
    (BE / partial close / trailing) do NOT go here but into the managed
    simulator (simulate_managed): entry quality is kept apart from trade management.
    """
    name = "smc_combo"
    family = "smc"
    param_grid = {**SmcFinal.param_grid,
                  "swing_left": [5], "swing_right": [5], "eq_tol": [0.0],
                  "use_struct": [1], "use_equi": [1]}

    def signals(self, df, p):
        sig = super().signals(df, p)
        entries, shorts = sig.entries, sig.short_entries
        if int(p.get("use_struct", 0)):
            _, _, up_leg = confirmed_swings(
                df, int(p.get("swing_left", 5)), int(p.get("swing_right", 5)))
            up_leg = up_leg.fillna(False)
            entries = entries & up_leg
            shorts = shorts & (~up_leg)
        if int(p.get("use_equi", 0)):
            sh, sl_sw, _ = confirmed_swings(
                df, int(p.get("swing_left", 5)), int(p.get("swing_right", 5)))
            eq = (sh + sl_sw) / 2.0
            tol = float(p.get("eq_tol", 0.0))
            discount = (df["close"] <= eq * (1 + tol)).fillna(False)
            premium = (df["close"] >= eq * (1 - tol)).fillna(False)
            entries = entries & discount
            shorts = shorts & premium
        keep = entries | shorts
        return Signals(entries=entries, exits=sig.exits,
                       short_entries=shorts, short_exits=sig.short_exits,
                       sl_stop=sig.sl_stop.where(keep),
                       tp_stop=sig.tp_stop.where(keep))
