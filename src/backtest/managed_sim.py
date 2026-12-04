"""Event-getriebene Simulation, die den Stop HART durchsetzt.

Behebt den Bug: in der vectorbt-Engine liefen Trades am engen strukturellen Stop
vorbei bis zum Bias-Exit → Verluste bis −10R statt −1R → das vordefinierte
Risiko (0,25%/Trade) wurde massiv überschritten.

Hier wird je Trade Bar für Bar geprüft; der Stop wird ZUERST geprüft → jeder
Verlust ist auf ~1R gedeckelt. Ziel bei festem R:R. Optional BE bei `be_at` R.
Bias-Verlust (Weekly-EMA) nur als Notausstieg, NACH dem Stop.
"""
import numpy as np
import pandas as pd

from src.strategies.indicators import mtf_ema

ROUND_TRIP_COST = 0.003


def simulate_from_signals(df, sig, weekly_span=20, be_at=1.0, max_hold=300,
                          cost=ROUND_TRIP_COST):
    close = df["close"].values
    high, low = df["high"].values, df["low"].values
    wema = mtf_ema(df, "W", weekly_span).values
    idx = df.index
    n = len(df)
    le = sig.entries.fillna(False).values
    se = (sig.short_entries.fillna(False).values if sig.short_entries is not None
          else np.zeros(n, bool))
    slf = sig.sl_stop.values
    tpf = sig.tp_stop.values
    trades = []
    i = 0
    while i < n:
        is_long, is_short = le[i], se[i]
        if not (is_long or is_short):
            i += 1
            continue
        sfrac, tfrac = slf[i], tpf[i]
        if np.isnan(sfrac) or sfrac <= 0:
            i += 1
            continue
        side = "Long" if is_long else "Short"
        entry = close[i]
        bm = be_at if be_at is not None else 0.0
        if side == "Long":
            stop = entry * (1 - sfrac)
            target = entry * (1 + tfrac)
            be_trig = entry * (1 + bm * sfrac)
        else:
            stop = entry * (1 + sfrac)
            target = entry * (1 - tfrac)
            be_trig = entry * (1 - bm * sfrac)
        moved_be, realized, exit_i, reason = False, None, i, "eod"
        for j in range(i + 1, min(n, i + max_hold)):
            exit_i = j
            if side == "Long":
                if low[j] <= stop:                       # Stop ZUERST → Verlust ≤ 1R
                    realized = stop / entry - 1; reason = "stop"; break
                if be_at is not None and not moved_be and high[j] >= be_trig:
                    stop, moved_be = entry, True
                if high[j] >= target:
                    realized = target / entry - 1; reason = "target"; break
                if close[j] < wema[j]:                    # Notausstieg (Bias)
                    realized = close[j] / entry - 1; reason = "bias"; break
            else:
                if high[j] >= stop:
                    realized = entry / stop - 1; reason = "stop"; break
                if be_at is not None and not moved_be and low[j] <= be_trig:
                    stop, moved_be = entry, True
                if low[j] <= target:
                    realized = entry / target - 1; reason = "target"; break
                if close[j] > wema[j]:
                    realized = entry / close[j] - 1; reason = "bias"; break
        if realized is None:
            px = close[exit_i]
            realized = (px / entry - 1) if side == "Long" else (entry / px - 1)
        realized -= cost
        trades.append({"entry_time": idx[i], "exit_time": idx[exit_i], "side": side,
                       "entry_px": entry, "stop_px": stop, "target_px": target,
                       "risk_frac": sfrac, "trade_ret": realized,
                       "r_multiple": realized / sfrac, "exit_reason": reason})
        i = exit_i + 1
    return pd.DataFrame(trades)


def simulate_managed(df, sig, weekly_span=20, be_at=1.0,
                     partial_at=0.0, partial_frac=0.0, trail_r=0.0,
                     max_hold=300, cost=ROUND_TRIP_COST):
    """Managed-Exit-Simulation mit BE + optional Teilverkauf + optional Trailing.

    Baut auf simulate_from_signals auf (harter Stop ZUERST, Verlust <= 1R), fuegt
    Elias' Verbesserungen hinzu:

    - be_at       : Stop auf Breakeven bei `be_at` R (0/None = aus).
    - partial_at  : bei `partial_at` R einen Teil der Position schliessen
                    (Punkt "kleinere Trades mitnehmen"). 0 = aus.
    - partial_frac: welcher Anteil dort geschlossen wird (z.B. 0.5 = die Haelfte).
    - trail_r     : nach BE den Stop `trail_r` R hinter das Lauf-Extrem ziehen
                    (Punkt "war im Profit, lief dann in SL"). 0 = aus.

    Risiko bleibt hart auf 1R gedeckelt: wird vor dem Teilverkauf gestoppt,
    ist der Verlust volle -1R; danach ist der Rest per BE/Trail abgesichert.
    trade_ret ist die gewichtete Positions-Rendite (Teil + Rest), r_multiple
    = trade_ret / risk_frac, damit das 1%-Sizing weiter ueber risk_frac greift.
    """
    close = df["close"].values
    high, low = df["high"].values, df["low"].values
    wema = mtf_ema(df, "W", weekly_span).values
    idx = df.index
    n = len(df)
    le = sig.entries.fillna(False).values
    se = (sig.short_entries.fillna(False).values if sig.short_entries is not None
          else np.zeros(n, bool))
    slf = sig.sl_stop.values
    tpf = sig.tp_stop.values
    trades = []
    i = 0
    while i < n:
        is_long, is_short = le[i], se[i]
        if not (is_long or is_short):
            i += 1
            continue
        sfrac, tfrac = slf[i], tpf[i]
        if np.isnan(sfrac) or sfrac <= 0 or np.isnan(tfrac):
            i += 1
            continue
        side = "Long" if is_long else "Short"
        entry = close[i]
        risk_px = entry * sfrac                     # 1R in Preis-Einheiten
        if side == "Long":
            stop = entry - risk_px
            target = entry + tfrac * entry
            be_trig = entry + (be_at or 0) * risk_px
            part_trig = entry + partial_at * risk_px
        else:
            stop = entry + risk_px
            target = entry - tfrac * entry
            be_trig = entry - (be_at or 0) * risk_px
            part_trig = entry - partial_at * risk_px

        moved_be = False
        took_partial = False
        banked = 0.0            # realisierter Anteil aus Teilverkauf (Positions-Rendite)
        rem = 1.0               # verbleibender Positions-Anteil
        run_ext = entry         # Lauf-Extrem fuer Trailing
        realized_rem = None     # Rendite des Rests (Preis-Rendite ab Entry)
        exit_i, reason = i, "eod"

        for j in range(i + 1, min(n, i + max_hold)):
            exit_i = j
            if side == "Long":
                run_ext = max(run_ext, high[j])
                if low[j] <= stop:                                  # Stop ZUERST
                    realized_rem = stop / entry - 1
                    reason = "be" if moved_be else "stop"; break
                if partial_at > 0 and not took_partial and high[j] >= part_trig:
                    banked = partial_frac * (part_trig / entry - 1)
                    rem = 1.0 - partial_frac
                    took_partial = True
                    if be_at is not None:
                        stop, moved_be = entry, True                # Rest auf BE
                if be_at is not None and not moved_be and high[j] >= be_trig:
                    stop, moved_be = entry, True
                if moved_be and trail_r > 0:                        # Trailing nach BE
                    stop = max(stop, run_ext - trail_r * risk_px)
                if high[j] >= target:
                    realized_rem = target / entry - 1; reason = "target"; break
                if close[j] < wema[j]:
                    realized_rem = close[j] / entry - 1; reason = "bias"; break
            else:
                run_ext = min(run_ext, low[j])
                if high[j] >= stop:
                    realized_rem = 1 - stop / entry
                    reason = "be" if moved_be else "stop"; break
                if partial_at > 0 and not took_partial and low[j] <= part_trig:
                    banked = partial_frac * (1 - part_trig / entry)
                    rem = 1.0 - partial_frac
                    took_partial = True
                    if be_at is not None:
                        stop, moved_be = entry, True
                if be_at is not None and not moved_be and low[j] <= be_trig:
                    stop, moved_be = entry, True
                if moved_be and trail_r > 0:
                    stop = min(stop, run_ext + trail_r * risk_px)
                if low[j] <= target:
                    realized_rem = 1 - target / entry; reason = "target"; break
                if close[j] > wema[j]:
                    realized_rem = 1 - close[j] / entry; reason = "bias"; break

        if realized_rem is None:
            px = close[exit_i]
            realized_rem = (px / entry - 1) if side == "Long" else (1 - px / entry)

        realized = banked + rem * realized_rem - cost
        trades.append({"entry_time": idx[i], "exit_time": idx[exit_i], "side": side,
                       "entry_px": entry, "stop_px": stop, "target_px": target,
                       "risk_frac": sfrac, "trade_ret": realized,
                       "r_multiple": realized / sfrac, "exit_reason": reason,
                       "took_partial": took_partial})
        i = exit_i + 1
    return pd.DataFrame(trades)
