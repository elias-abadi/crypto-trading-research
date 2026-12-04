"""TrendPocket (bear slope): port of the formally validated core candidate.

Source: src/strategies/priceaction.py `pa_tp_bear_slope`, the candidate
validated in the research pipeline (BTC 8h Sharpe 1.32 / DSR 0.969,
SOL 8h Sharpe 1.44 / DSR 0.994; walk-forward chose daily=20 almost every time).

Logic:
- LONG : close > weekly EMA(20) AND close > 200d SMA (macro bull),
         entry when the daily EMA(20) is reclaimed.
- SHORT: only in a CONFIRMED bear: close < weekly EMA & < 200d SMA AND
         the weekly EMA has been falling for >= 3 weeks (slope gate, batch 6 winner),
         entry on a breakdown of the daily EMA.
- EXIT : 3*ATR TRAILING stop (let winners run: the validated
         breakthrough vs. a fixed take-profit) OR trend invalidation (close
         crosses the daily EMA against the position).

Contract mapping (thread-safe, no module globals holding symbol data):
- ewma slot  = daily EMA  -> bias/invalidation exit in simulate()
- tpst slot  = trailing distance as a fraction of price (EVERY bar, no target!)
- slst       = initial stop distance (sizing/risk_frac)

Profile: trend following: low win rate, high reward-to-risk, large single winners.
Complements mean-reversion setups (high win rate, small winners): the
mechanisms are structurally weakly correlated.
"""
import numpy as np
import pandas as pd

STRATEGY_NAME = "trend_pocket"
RISK, LEV, COST, ACCOUNT = 0.005, 3.0, 0.003, 5000.0
WARMUP_BARS = 650          # 200d SMA + weekly EMA need ~600 bars on 8h
P = {
    "daily_span": 20,
    "weekly_span": 20,
    "regime_sma": 200,     # days
    "slope_weeks": 3,
    "atr_window": 14,
    "trail_atr": 3.0,
}
WATCHLIST = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT",
             "ADAUSDT", "LINKUSDT", "DOGEUSDT"]
BINANCE = "https://api.binance.com/api/v3/klines"


def _atr(df, window):
    pc = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(),
                    (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / window, adjust=False).mean()


def _mtf_ema(df, rule, span):
    """EMA of a higher timeframe, projected causally (shift(1) = only completed
    higher-timeframe bars are visible). 1:1 from src/strategies/indicators.py."""
    higher = df["close"].resample(rule).last()
    e = higher.ewm(span=span, adjust=False).mean().shift(1)
    return e.reindex(df.index, method="ffill")


def _weekly_slope_falling(df, span, n_weeks):
    higher = df["close"].resample("W").last()
    wema = higher.ewm(span=span, adjust=False).mean()
    falling = wema < wema.shift(1)
    consec = falling.rolling(n_weeks, min_periods=n_weeks).sum() >= n_weeks
    return consec.shift(1).reindex(df.index, method="ffill").eq(True)


def signals(df, p):
    close = df["close"]
    wema = _mtf_ema(df, "W", int(p["weekly_span"]))
    dema = _mtf_ema(df, "D", int(p["daily_span"]))
    daily_close = close.resample("D").last()
    sma = daily_close.rolling(int(p["regime_sma"])).mean().shift(1)
    sma = sma.reindex(df.index, method="ffill")

    macro_up = (close > wema) & (close > sma)
    reclaim = (close > dema) & (close.shift(1) <= dema.shift(1))
    long_e = (macro_up & reclaim).fillna(False)

    macro_bear = (close < wema) & (close < sma)
    slope_bear = _weekly_slope_falling(df, int(p["weekly_span"]), int(p["slope_weeks"]))
    breakdown = (close < dema) & (close.shift(1) >= dema.shift(1))
    short_e = (macro_bear & slope_bear & breakdown).fillna(False)

    a = _atr(df, int(p["atr_window"]))
    trail = (float(p["trail_atr"]) * a / close).clip(lower=0.008, upper=0.25)
    slst = pd.Series(np.nan, df.index)
    m = long_e | short_e
    slst[m] = trail[m]              # initial stop = trailing distance at entry
    tpst = trail                    # EVERY bar: trailing distance (NO target)
    return long_e, short_e, slst, tpst, dema


def simulate(df, long_e, short_e, slst, tpst, ewma):
    """Trailing-stop engine: the stop follows close +- tpst; in addition a
    trend-invalidation exit when close crosses the daily EMA (ewma slot)
    against the position. No fixed target, no time exit."""
    close, high, low = df["close"].values, df["high"].values, df["low"].values
    dema = ewma.values
    trail = tpst.values
    ix = df.index
    n = len(df)
    le, se, slv = long_e.values, short_e.values, slst.values
    trades = []
    i = 0
    while i < n:
        if not (le[i] or se[i]):
            i += 1
            continue
        sfrac = slv[i]
        if np.isnan(sfrac) or sfrac <= 0:
            i += 1
            continue
        side = "Long" if le[i] else "Short"
        entry = close[i]
        if side == "Long":
            stop = entry * (1 - sfrac)
            target = entry * (1 + 10 * sfrac)      # display only; the trail does the exit
        else:
            stop = entry * (1 + sfrac)
            target = entry * (1 - 10 * sfrac)
        realized, exit_i, reason = None, i, "eod"
        for j in range(i + 1, n):
            exit_i = j
            if side == "Long":
                if low[j] <= stop:
                    realized, reason = stop / entry - 1, "trail"
                    break
                if close[j] < dema[j]:
                    realized, reason = close[j] / entry - 1, "bias"
                    break
                t = trail[j]
                if not np.isnan(t):
                    stop = max(stop, close[j] * (1 - t))
            else:
                if high[j] >= stop:
                    realized, reason = entry / stop - 1, "trail"
                    break
                if close[j] > dema[j]:
                    realized, reason = entry / close[j] - 1, "bias"
                    break
                t = trail[j]
                if not np.isnan(t):
                    stop = min(stop, close[j] * (1 + t))
        if realized is None:                        # end of data: exit at the last close
            px = close[exit_i]
            realized = (px / entry - 1) if side == "Long" else (entry / px - 1)
        realized -= COST
        trades.append({"entry_time": ix[i], "exit_time": ix[exit_i], "side": side,
                       "entry_px": entry, "stop_px": stop, "target_px": target,
                       "risk_frac": sfrac, "trade_ret": realized, "exit_reason": reason})
        i = exit_i + 1
    return pd.DataFrame(trades)
