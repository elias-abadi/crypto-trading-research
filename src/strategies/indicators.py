"""Causal indicators (no look-ahead: only rolling/ewm over the past)."""
import numpy as np
import pandas as pd


def ema(s: pd.Series, span: int) -> pd.Series:
    return s.ewm(span=span, adjust=False).mean()


def rsi(close: pd.Series, window: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / window, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / window, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    return 100 - 100 / (1 + rs)


def atr(df: pd.DataFrame, window: int = 14) -> pd.Series:
    prev_close = df["close"].shift(1)
    tr = pd.concat([
        df["high"] - df["low"],
        (df["high"] - prev_close).abs(),
        (df["low"] - prev_close).abs(),
    ], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / window, adjust=False).mean()


def bollinger_z(close: pd.Series, window: int = 20) -> pd.Series:
    ma = close.rolling(window).mean()
    sd = close.rolling(window).std()
    return (close - ma) / sd


def donchian(df: pd.DataFrame, window: int) -> tuple[pd.Series, pd.Series]:
    """Prior-bar Donchian: high/low of the last `window` bars WITHOUT the current bar."""
    upper = df["high"].rolling(window).max().shift(1)
    lower = df["low"].rolling(window).min().shift(1)
    return upper, lower


def efficiency_ratio(close: pd.Series, window: int = 10) -> pd.Series:
    """Kaufman ER: |net move| / sum of absolute moves. ~1 = Trend, ~0 = Range."""
    change = (close - close.shift(window)).abs()
    volatility = close.diff().abs().rolling(window).sum()
    return change / volatility.replace(0, np.nan)


def vol_percentile(close: pd.Series, window: int = 20, lookback: int = 200) -> pd.Series:
    """Percentile of realised volatility relative to the last `lookback` bars."""
    vol = close.pct_change().rolling(window).std()
    return vol.rolling(lookback).rank(pct=True)


def volume_poc(df: pd.DataFrame, window: int = 120, bins: int = 24) -> pd.Series:
    """Rolling volume profile POC (point of control): the price level with the most
    traded volume in the trailing window. A strong support/resistance level.
    Causal: uses only the last `window` completed bars (not the current one).
    """
    tp = ((df["high"] + df["low"] + df["close"]) / 3).values
    vol = df["volume"].values
    n = len(df)
    poc = np.full(n, np.nan)
    for i in range(window, n):
        p = tp[i - window:i]
        v = vol[i - window:i]
        lo, hi = p.min(), p.max()
        if hi <= lo:
            continue
        idx = ((p - lo) / (hi - lo) * (bins - 1)).astype(int)
        vb = np.bincount(idx, weights=v, minlength=bins)
        b = int(vb.argmax())
        poc[i] = lo + (b + 0.5) / bins * (hi - lo)
    return pd.Series(poc, index=df.index)


def confirmed_swings(df: pd.DataFrame, left: int = 5, right: int = 5):
    """Causal swing highs/lows (zigzag structure, the basis for Fib levels).

    A pivot in the middle of a (left+right+1) window is confirmed only `right` bars
    LATER, i.e. at every bar t we only know pivots whose confirmation
    has already happened. No look-ahead.

    Returns (all aligned to df.index):
      swing_high  last confirmed swing-high price (ffill)
      swing_low   last confirmed swing-low price (ffill)
      up_leg      True if the last low lies BEFORE the last high
                  (current structure = up-leg → long retracement possible)
    """
    high = df["high"].values
    low = df["low"].values
    n = len(df)
    last_sh = last_sl = np.nan
    last_sh_i = last_sl_i = -1
    out_sh = np.full(n, np.nan)
    out_sl = np.full(n, np.nan)
    out_up = np.zeros(n, dtype=bool)
    for t in range(n):
        c = t - right  # candidate pivot is confirmed now (at t)
        if c - left >= 0:
            if high[c] == high[c - left:t + 1].max():
                last_sh, last_sh_i = high[c], c
            if low[c] == low[c - left:t + 1].min():
                last_sl, last_sl_i = low[c], c
        out_sh[t] = last_sh
        out_sl[t] = last_sl
        out_up[t] = last_sl_i < last_sh_i
    idx = df.index
    return (pd.Series(out_sh, index=idx),
            pd.Series(out_sl, index=idx),
            pd.Series(out_up, index=idx))


def mtf_ema(df: pd.DataFrame, rule: str, span: int) -> pd.Series:
    """EMA of a higher timeframe, causally projected onto the base chart.

    rule: pandas resample rule ('D' = daily, 'W' = weekly).
    shift(1) makes sure that within a running day/week only the EMA of the
    last COMPLETED higher bar is visible (no look-ahead).
    """
    higher = df["close"].resample(rule).last()
    e = higher.ewm(span=span, adjust=False).mean().shift(1)
    return e.reindex(df.index, method="ffill")


# ---------------------------------------------------------------------------
# Bear-confirmation indicators (for the hardened short logic)
# ---------------------------------------------------------------------------

def weekly_ema_slope(df: pd.DataFrame, span: int = 20,
                     n_weeks: int = 3) -> pd.Series:
    """True if the weekly EMA has been falling for >= n_weeks consecutive weeks.

    Filters short dips below the EMA while the higher trend is still intact
    (rising/flat). Causal: uses only completed weeks.
    """
    higher = df["close"].resample("W").last()
    wema = higher.ewm(span=span, adjust=False).mean()
    # shift(1): compare only completed weekly EMAs
    falling = wema < wema.shift(1)
    # Mindestens n_weeks in Folge fallend
    consecutive_falling = falling.rolling(n_weeks, min_periods=n_weeks).sum() >= n_weeks
    # shift(1) for causality: the current week only sees the previous week's state
    consecutive_falling = consecutive_falling.shift(1)
    return consecutive_falling.reindex(df.index, method="ffill").fillna(False)


def weekly_lower_structure(df: pd.DataFrame) -> pd.Series:
    """True if the weekly chart shows a lower high + lower low (Dow theory).

    Causal: pivot confirmation over completed weeks. A new weekly high is
    confirmed when the following week has a lower high (and vice versa
    for lows). Then we check: last confirmed high < previous confirmed
    high AND last confirmed low < previous confirmed low.
    """
    weekly = df[["open", "high", "low", "close"]].resample("W").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last"})
    weekly = weekly.dropna()

    n = len(weekly)
    if n < 5:
        return pd.Series(False, index=df.index)

    highs = weekly["high"].values
    lows = weekly["low"].values

    # Simple causal pivot detection: a pivot high at week t is
    # confirmed at t+1 if highs[t] > highs[t-1] and highs[t] > highs[t+1].
    # Same for pivot lows.
    last_ph = np.full(n, np.nan)   # last confirmed pivot-high price
    prev_ph = np.full(n, np.nan)   # previous pivot-high price
    last_pl = np.full(n, np.nan)
    prev_pl = np.full(n, np.nan)

    cur_ph = cur_prev_ph = np.nan
    cur_pl = cur_prev_pl = np.nan

    for t in range(2, n):
        # pivot high at t-1 confirmed at t
        if highs[t - 1] > highs[t - 2] and highs[t - 1] > highs[t]:
            cur_prev_ph = cur_ph
            cur_ph = highs[t - 1]
        # pivot low at t-1 confirmed at t
        if lows[t - 1] < lows[t - 2] and lows[t - 1] < lows[t]:
            cur_prev_pl = cur_pl
            cur_pl = lows[t - 1]

        last_ph[t] = cur_ph
        prev_ph[t] = cur_prev_ph
        last_pl[t] = cur_pl
        prev_pl[t] = cur_prev_pl

    # lower high + lower low: Dow-theory downtrend
    lh = (last_ph < prev_ph) & ~np.isnan(last_ph) & ~np.isnan(prev_ph)
    ll = (last_pl < prev_pl) & ~np.isnan(last_pl) & ~np.isnan(prev_pl)
    bear_struct = pd.Series(lh & ll, index=weekly.index)
    # shift(1): the current week only sees the previous week's state
    bear_struct = bear_struct.shift(1)
    return bear_struct.reindex(df.index, method="ffill").fillna(False)


def bear_confirmed(df: pd.DataFrame, weekly_span: int = 20,
                   sma_days: int = 200, slope_weeks: int = 3,
                   mode: str = "combined") -> pd.Series:
    """Combined gate for a sustained bear market.

    mode:
        "structure" — only lower high/lower low on the weekly (variant A)
        "slope"     — only weekly EMA falling for N weeks + below the 200d (variant B)
        "combined"  — both together (strictest gate, variant C)

    Always required: close < weekly EMA AND close < 200d SMA (macro bear).
    """
    close = df["close"]
    wema = mtf_ema(df, "W", weekly_span)
    daily_close = close.resample("D").last()
    sma = daily_close.rolling(sma_days).mean().shift(1)
    sma = sma.reindex(df.index, method="ffill")

    macro_bear = (close < wema) & (close < sma)

    if mode == "structure":
        struct = weekly_lower_structure(df)
        return macro_bear & struct
    elif mode == "slope":
        slope = weekly_ema_slope(df, weekly_span, slope_weeks)
        return macro_bear & slope
    elif mode == "combined":
        struct = weekly_lower_structure(df)
        slope = weekly_ema_slope(df, weekly_span, slope_weeks)
        return macro_bear & struct & slope
    else:
        raise ValueError(f"Unknown bear_confirmed mode: {mode}")


# ---------------------------------------------------------------------------
# Smart-Money-Concepts (SMC) — structural zone detection
# ---------------------------------------------------------------------------

def detect_order_blocks(df: pd.DataFrame, swing_lb: int = 20,
                        max_age: int = 60) -> tuple:
    """Detects order-block zones (last opposite candle before a structure break).

    Bullish OB: last down candle before a break above the swing high
    → institutional buy orders sat there. When price returns to this
    zone, that is a long entry.

    Returns: (long_entry, short_entry, sl_long, sl_short)
    - long_entry/short_entry: boolean series, True when price returns into a
      valid OB
    - sl_long/sl_short: stop level (price) at the entry bar, just beyond the OB
    """
    high, low, close = df["high"].values, df["low"].values, df["close"].values
    op = df["open"].values
    n = len(df)
    long_e = np.zeros(n, bool)
    short_e = np.zeros(n, bool)
    sl_l = np.full(n, np.nan)
    sl_s = np.full(n, np.nan)
    prior_high = pd.Series(high).rolling(swing_lb).max().shift(1).values
    prior_low = pd.Series(low).rolling(swing_lb).min().shift(1).values

    bull_ob = None   # (lo, hi, created_i)
    bear_ob = None

    for i in range(1, n):
        # structure break upwards → last down candle = bullish OB
        if not np.isnan(prior_high[i]) and close[i] > prior_high[i]:
            for k in range(i - 1, max(-1, i - 10), -1):
                if close[k] < op[k]:  # down candle
                    bull_ob = (low[k], high[k], i)
                    break
        # structure break downwards → last up candle = bearish OB
        if not np.isnan(prior_low[i]) and close[i] < prior_low[i]:
            for k in range(i - 1, max(-1, i - 10), -1):
                if close[k] > op[k]:  # up candle
                    bear_ob = (low[k], high[k], i)
                    break

        # return into a bullish OB → long
        if bull_ob is not None:
            lo, hi, ci = bull_ob
            if i > ci and i - ci <= max_age and low[i] <= hi and close[i] >= lo:
                long_e[i] = True
                sl_l[i] = lo * 0.999
                bull_ob = None
            elif i - ci > max_age or close[i] < lo:
                bull_ob = None

        # return into a bearish OB → short
        if bear_ob is not None:
            lo, hi, ci = bear_ob
            if i > ci and i - ci <= max_age and high[i] >= lo and close[i] <= hi:
                short_e[i] = True
                sl_s[i] = hi * 1.001
                bear_ob = None
            elif i - ci > max_age or close[i] > hi:
                bear_ob = None

    idx = df.index
    return (pd.Series(long_e, idx), pd.Series(short_e, idx),
            pd.Series(sl_l, idx), pd.Series(sl_s, idx))


def detect_fvg(df: pd.DataFrame, max_age: int = 60) -> tuple:
    """Detects fair value gaps (3-candle imbalance) and return entries.

    Bullish FVG: low[i] > high[i-2] → gap between candle i-2 and i.
    When price returns into this gap, that is a long entry
    (the market "fills" the gap).

    Returns: (long_entry, short_entry, sl_long, sl_short)
    """
    high, low, close = df["high"].values, df["low"].values, df["close"].values
    n = len(df)
    long_e = np.zeros(n, bool)
    short_e = np.zeros(n, bool)
    sl_l = np.full(n, np.nan)
    sl_s = np.full(n, np.nan)

    bull = None   # (bot, top, created_i)
    bear = None

    for i in range(2, n):
        # bullish FVG: gap [high[i-2], low[i]]
        if low[i] > high[i - 2]:
            bull = (high[i - 2], low[i], i)
        # bearish FVG: gap [high[i], low[i-2]]
        if high[i] < low[i - 2]:
            bear = (high[i], low[i - 2], i)

        # return into a bullish FVG
        if bull is not None:
            bot, top, ci = bull
            if i > ci and i - ci <= max_age and low[i] <= top and close[i] >= bot:
                long_e[i] = True
                sl_l[i] = bot * 0.999
                bull = None
            elif i - ci > max_age or close[i] < bot:
                bull = None

        # return into a bearish FVG
        if bear is not None:
            bot, top, ci = bear
            if i > ci and i - ci <= max_age and high[i] >= bot and close[i] <= top:
                short_e[i] = True
                sl_s[i] = top * 1.001
                bear = None
            elif i - ci > max_age or close[i] > top:
                bear = None

    idx = df.index
    return (pd.Series(long_e, idx), pd.Series(short_e, idx),
            pd.Series(sl_l, idx), pd.Series(sl_s, idx))


def detect_sweep(df: pd.DataFrame, lookback: int = 20,
                 min_wick_atr: float = 0.5,
                 atr_window: int = 14) -> tuple:
    """Detects liquidity sweeps: fake breakouts at prior extremes.

    Sell-side sweep (long): price takes out a prior low (stop liquidity)
    but closes back ABOVE the low → reversal signal.

    Quality filter: the wick must reach at least `min_wick_atr` × ATR
    beyond the extreme (a real sweep, not noise).

    Returns: (long_entry, short_entry, sl_long, sl_short)
    """
    low_s, high_s, close_s = df["low"], df["high"], df["close"]
    prior_low = low_s.rolling(lookback).min().shift(1)
    prior_high = high_s.rolling(lookback).max().shift(1)
    a = atr(df, atr_window)

    # Sell-Side gesweept + Reclaim (Long)
    swept_low = low_s < prior_low
    reclaimed_low = close_s > prior_low
    wick_quality_long = (prior_low - low_s) >= (min_wick_atr * a)
    long_entry = swept_low & reclaimed_low & wick_quality_long

    # Buy-Side gesweept + Reclaim (Short)
    swept_high = high_s > prior_high
    reclaimed_high = close_s < prior_high
    wick_quality_short = (high_s - prior_high) >= (min_wick_atr * a)
    short_entry = swept_high & reclaimed_high & wick_quality_short

    # stops: just beyond the sweep wick (VERY tight)
    sl_long = low_s * 0.999      # just below the sweep low
    sl_short = high_s * 1.001    # just above the sweep high

    return (long_entry.fillna(False), short_entry.fillna(False),
            sl_long, sl_short)
