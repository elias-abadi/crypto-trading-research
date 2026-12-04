"""Smart-Money-Concepts (SMC) — regelbasierte LTF-Entries mit engen Stops.

Adressiert die Kern-Kritik "Max-DD zu groß für die Rendite": präzise strukturelle
Zonen geben ENGE Stops (kleines 1R), Break-Even schon bei 1R kappt Verlierer.

Drei Muster (kausal, kein Lookahead):
- Liquidity Sweep: Kurs nimmt ein Vor-Tief/-Hoch (Stop-Liquidität) und schließt
  zurück → Reversal. Stop knapp jenseits des Sweep-Dochts (sehr eng).
- Fair Value Gap (FVG): 3-Kerzen-Imbalance (Lücke); Kurs kehrt in die Lücke
  zurück → Einstieg in Trendrichtung. Stop hinter der Lücke.
- Order Block (OB): letzte Gegenkerze vor einem Struktur-Bruch; Kurs kehrt in
  die OB-Zone zurück → Einstieg. Stop hinter dem OB.

Management: Stop strukturell (eng), BE bei 1R, festes Ziel bei R:R (Default 2,5:1),
Bias-Verlust (Weekly-EMA) als Ausstieg.
"""
import numpy as np
import pandas as pd

from src.strategies.indicators import mtf_ema

ROUND_TRIP_COST = 0.003


def sweep_signals(df, lookback=20):
    low, high, close = df["low"], df["high"], df["close"]
    prior_low = low.rolling(lookback).min().shift(1)
    prior_high = high.rolling(lookback).max().shift(1)
    long_e = (low < prior_low) & (close > prior_low)     # Sell-Side gesweept, Reclaim
    short_e = (high > prior_high) & (close < prior_high)  # Buy-Side gesweept, Reclaim
    return long_e.fillna(False), short_e.fillna(False), low.copy(), high.copy()


def fvg_signals(df, max_age=60):
    high, low, close = df["high"].values, df["low"].values, df["close"].values
    n = len(df)
    long_e = np.zeros(n, bool); short_e = np.zeros(n, bool)
    sl = np.full(n, np.nan); ss = np.full(n, np.nan)
    bull = None  # (bot, top, created_i)
    bear = None
    for i in range(2, n):
        if low[i] > high[i - 2]:                 # bullische FVG: Lücke [high[i-2], low[i]]
            bull = (high[i - 2], low[i], i)
        if high[i] < low[i - 2]:                 # bärische FVG: Lücke [high[i], low[i-2]]
            bear = (high[i], low[i - 2], i)
        if bull is not None:
            bot, top, ci = bull
            if i > ci and i - ci <= max_age and low[i] <= top and close[i] >= bot:
                long_e[i] = True; sl[i] = bot * 0.999; bull = None
            elif i - ci > max_age or close[i] < bot:
                bull = None
        if bear is not None:
            bot, top, ci = bear
            if i > ci and i - ci <= max_age and high[i] >= bot and close[i] <= top:
                short_e[i] = True; ss[i] = top * 1.001; bear = None
            elif i - ci > max_age or close[i] > top:
                bear = None
    idx = df.index
    return (pd.Series(long_e, idx), pd.Series(short_e, idx),
            pd.Series(sl, idx), pd.Series(ss, idx))


def orderblock_signals(df, swing_lb=20, max_age=60):
    high, low, close = df["high"].values, df["low"].values, df["close"].values
    n = len(df)
    long_e = np.zeros(n, bool); short_e = np.zeros(n, bool)
    sl = np.full(n, np.nan); ss = np.full(n, np.nan)
    prior_high = pd.Series(high).rolling(swing_lb).max().shift(1).values
    prior_low = pd.Series(low).rolling(swing_lb).min().shift(1).values
    bull_ob = None  # (lo, hi, created_i) — bullischer OB (Zone einer Down-Kerze)
    bear_ob = None
    for i in range(1, n):
        # Struktur-Bruch nach oben -> letzte Down-Kerze = bullischer OB
        if not np.isnan(prior_high[i]) and close[i] > prior_high[i]:
            for k in range(i - 1, max(-1, i - 10), -1):
                if close[k] < df["open"].values[k]:  # letzte Down-Kerze
                    bull_ob = (low[k], high[k], i); break
        if not np.isnan(prior_low[i]) and close[i] < prior_low[i]:
            for k in range(i - 1, max(-1, i - 10), -1):
                if close[k] > df["open"].values[k]:  # letzte Up-Kerze
                    bear_ob = (low[k], high[k], i); break
        if bull_ob is not None:
            lo, hi, ci = bull_ob
            if i > ci and i - ci <= max_age and low[i] <= hi and close[i] >= lo:
                long_e[i] = True; sl[i] = lo * 0.999; bull_ob = None
            elif i - ci > max_age or close[i] < lo:
                bull_ob = None
        if bear_ob is not None:
            lo, hi, ci = bear_ob
            if i > ci and i - ci <= max_age and high[i] >= lo and close[i] <= hi:
                short_e[i] = True; ss[i] = hi * 1.001; bear_ob = None
            elif i - ci > max_age or close[i] > hi:
                bear_ob = None
    idx = df.index
    return (pd.Series(long_e, idx), pd.Series(short_e, idx),
            pd.Series(sl, idx), pd.Series(ss, idx))


def simulate_smc(df, long_e, short_e, stop_long, stop_short, weekly_span=20,
                 be_at=1.0, rr=2.5, use_bias=True, max_hold=300, min_stop=0.002):
    close = df["close"].values
    high, low = df["high"].values, df["low"].values
    wema = mtf_ema(df, "W", weekly_span).values
    idx = df.index
    n = len(df)
    le = long_e.values; se = short_e.values
    slv = stop_long.values; ssv = stop_short.values
    trades = []
    i = 0
    while i < n:
        is_long = le[i] and (not use_bias or close[i] > wema[i])
        is_short = se[i] and (not use_bias or close[i] < wema[i])
        if not (is_long or is_short):
            i += 1; continue
        side = "Long" if is_long else "Short"
        entry = close[i]
        stop0 = slv[i] if is_long else ssv[i]
        if np.isnan(stop0):
            i += 1; continue
        risk = (entry - stop0) if side == "Long" else (stop0 - entry)
        if risk <= 0 or risk / entry < min_stop:
            i += 1; continue
        target = entry + rr * risk if side == "Long" else entry - rr * risk
        be_trig = entry + be_at * risk if side == "Long" else entry - be_at * risk
        stop, moved_be, realized, exit_i = stop0, False, None, i
        for j in range(i + 1, min(n, i + max_hold)):
            exit_i = j
            if side == "Long":
                if low[j] <= stop:
                    realized = stop / entry - 1; break
                if not moved_be and high[j] >= be_trig:
                    stop, moved_be = entry, True
                if high[j] >= target:
                    realized = target / entry - 1; break
                if close[j] < wema[j]:
                    realized = close[j] / entry - 1; break
            else:
                if high[j] >= stop:
                    realized = entry / stop - 1; break
                if not moved_be and low[j] <= be_trig:
                    stop, moved_be = entry, True
                if low[j] <= target:
                    realized = entry / target - 1; break
                if close[j] > wema[j]:
                    realized = entry / close[j] - 1; break
        if realized is None:
            px = close[exit_i]
            realized = (px / entry - 1) if side == "Long" else (entry / px - 1)
        realized -= ROUND_TRIP_COST
        trades.append({"entry_time": idx[i], "exit_time": idx[exit_i], "side": side,
                       "entry_px": entry, "stop_px": stop0, "risk_frac": risk / entry,
                       "trade_ret": realized, "r_multiple": realized / (risk / entry)})
        i = exit_i + 1
    return pd.DataFrame(trades)
