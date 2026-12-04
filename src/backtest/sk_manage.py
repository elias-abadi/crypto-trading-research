"""SK-Trade-Management (Event-Simulation je Trade).

Klassische SK-Regeln:
- Einstieg B in der Golden-Pocket-Zone (50–66,7% Retracement von 0→A).
- Initialer Stop knapp unter Punkt 0 (= 1R).
- Bei +2R: Stop auf Break-Even (Trade risikofrei).
- Bei +3R: 25% der Position schließen (erster Teilgewinn).
- Rest skalieren: 37,5% an 161,8%-Extension, 37,5% an 200%-Extension.
- Sicherheitsnetz: Bias-Verlust (Kurs kreuzt Weekly-EMA) schließt den Rest.

Nutzt High/Low je Bar (realistische Stop-/Ziel-Treffer), prüft Stop vor Ziel
(konservativ), kein Lookahead (Simulation ab Bar nach Entry).
"""
import numpy as np
import pandas as pd

from src.strategies.indicators import confirmed_swings, ema, mtf_ema

ROUND_TRIP_COST = 0.003    # 0,1% Fee + 0,05% Slippage je Seite
SCALE_PLAN = [(3.0, 0.25), (1.618, 0.375), (2.0, 0.375)]  # (R bzw. Ext, Anteil)


def _entries(df, swing, weekly_span, kl_lo, kl_hi, momentum, fast_span,
             confluence=False, swing_major=34, conf_tol=0.03):
    close = df["close"]
    sh, sl, up = confirmed_swings(df, swing, swing)
    wema = mtf_ema(df, "W", weekly_span)
    rng = sh - sl
    zlo_L, zhi_L = sh - kl_hi * rng, sh - kl_lo * rng
    long_e = up & (close >= zlo_L) & (close <= zhi_L) & (rng > 0) & (close > wema)
    down = ~up
    zlo_S, zhi_S = sl + kl_lo * rng, sl + kl_hi * rng
    short_e = down & (close >= zlo_S) & (close <= zhi_S) & (rng > 0) & (close < wema)
    if momentum:
        fast = ema(close, fast_span)
        long_e = long_e & (close > fast)
        short_e = short_e & (close < fast)
    if confluence:
        # "Golden Entry": Golden-Pocket-Zone fällt mit einem übergeordneten
        # Struktur-Level zusammen (großer Swing). Long nur an Major-Support,
        # Short nur an Major-Resistance → nur die hochwertigen Setups.
        shM, slM, _ = confirmed_swings(df, swing_major, swing_major)
        near_support = (close - slM).abs() / close <= conf_tol
        near_resist = (close - shM).abs() / close <= conf_tol
        long_e = long_e & near_support
        short_e = short_e & near_resist
    return long_e.fillna(False), short_e.fillna(False), sl, sh, rng, wema


def simulate(df, swing=8, weekly_span=20, kl_lo=0.5, kl_hi=0.667,
             momentum=False, fast_span=10, max_hold=800,
             confluence=False, swing_major=34, conf_tol=0.03):
    long_e, short_e, sl_lvl, sh_lvl, rng, wema = _entries(
        df, swing, weekly_span, kl_lo, kl_hi, momentum, fast_span,
        confluence, swing_major, conf_tol)
    high, low, close = df["high"].values, df["low"].values, df["close"].values
    wv = wema.values
    idx = df.index
    n = len(df)
    trades = []
    i = 0
    while i < n:
        if not (long_e.iloc[i] or short_e.iloc[i]):
            i += 1
            continue
        side = "Long" if long_e.iloc[i] else "Short"
        entry = close[i]
        r_price = rng.iloc[i]
        if side == "Long":
            stop0 = sl_lvl.iloc[i] * 0.99
            risk = entry - stop0
            be = entry + 2 * risk
            levels = [entry + 3 * risk, entry + 1.618 * r_price, entry + 2.0 * r_price]
        else:
            stop0 = sh_lvl.iloc[i] * 1.01
            risk = stop0 - entry
            be = entry - 2 * risk
            levels = [entry - 3 * risk, entry - 1.618 * r_price, entry - 2.0 * r_price]
        if risk <= 0:
            i += 1
            continue

        remaining, realized, stop, moved_be = 1.0, 0.0, stop0, False
        taken = [False, False, False]
        exit_i = i
        for j in range(i + 1, min(n, i + max_hold)):
            exit_i = j
            hi, lo = high[j], low[j]
            # 1) Stop (konservativ zuerst)
            if side == "Long" and lo <= stop:
                realized += remaining * (stop / entry - 1); remaining = 0; break
            if side == "Short" and hi >= stop:
                realized += remaining * (entry / stop - 1); remaining = 0; break
            # 2) Break-Even bei 2R
            if not moved_be and ((side == "Long" and hi >= be) or (side == "Short" and lo <= be)):
                stop, moved_be = entry, True
            # 3) Skalierungs-Ziele
            for k, (lvl, portion) in enumerate(zip(levels, [p for _, p in SCALE_PLAN])):
                if taken[k]:
                    continue
                if side == "Long" and hi >= lvl:
                    realized += portion * (lvl / entry - 1); remaining -= portion; taken[k] = True
                elif side == "Short" and lo <= lvl:
                    realized += portion * (entry / lvl - 1); remaining -= portion; taken[k] = True
            # 4) Bias-Verlust schließt Rest
            if (side == "Long" and close[j] < wv[j]) or (side == "Short" and close[j] > wv[j]):
                px = close[j]
                realized += remaining * ((px / entry - 1) if side == "Long" else (entry / px - 1))
                remaining = 0; break
            if remaining <= 1e-9:
                break
        if remaining > 1e-9:
            px = close[exit_i]
            realized += remaining * ((px / entry - 1) if side == "Long" else (entry / px - 1))
        realized -= ROUND_TRIP_COST
        trades.append({
            "entry_time": idx[i], "exit_time": idx[exit_i], "side": side,
            "entry_px": entry, "stop_px": stop0, "risk_frac": risk / entry,
            "trade_ret": realized, "r_multiple": realized / (risk / entry),
        })
        i = exit_i + 1
    return pd.DataFrame(trades)
