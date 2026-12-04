"""Liquidity-Sweep-Reversal — False-Break / Spring-Muster.

Muster (Wyckoff "Spring"/"Upthrust", modern "Stop-Hunt"/"Sweep"):
Preis reisst intrabar unter das Tief der letzten `lookback` Bars (dort
liegen Stops), wird aber SOFORT zurueckgekauft und schliesst wieder
ueber dem alten Tief -> der Ausbruch war eine Liquiditaets-Abholung,
nicht der Beginn eines Trends. Long mit Stop unter dem Sweep-Tief.
Short spiegelbildlich am Hoch.

Filter:
- Reclaim-Staerke: Close muss im oberen Teil der Kerzen-Range schliessen
  (`reclaim` = Mindest-Position des Close in der Bar-Range, 0..1).
- Volumen: Sweep-Bar braucht ueberdurchschnittliches Volumen (Stops +
  Absorption), `vol_mult` * SMA(vol, 20).
- Vol-Regime: ATR%/Median-Filter gegen tote Phasen.

Exits: Stop unter Sweep-Extrem (+ ATR-Puffer), Target = rr * Risiko,
Zeit-Exit nach `max_hold` Bars. rr < 1 ist Absicht: Winrate-/DD-Profil.

BEFUND (2026-07-05): Edge ist TREND-KONDITIONAL und 4h-spezifisch.
- IS 2024-07..2025-12 (4 Majors, 4h): trend=1 alle 8 Zellen positiv
  (Sharpe 0.7-1.3), trend=0 alle negativ; ganze rr-Achse positiv.
- OOS 2026-H1 (einmalig, 8 Symbole): WR 65.9%, +3.1%, PF 2.29,
  Sharpe 1.76, DD -3.3%, kein Funded-Breach (breakout_5k).
- Robust-Matrix 2h/4h/6h: GEMISCHT 51 — 2h traegt nicht, 4h/6h ok.
- 2 Jahre 4h/8 Symbole: +5.8%, WR 60.7%, DD -4.7% (bester DD im Feld).
Erwartung: modest, aber sauber gemessen. Kein "massiv Geld"-Beleg.
"""
import numpy as np
import pandas as pd

STRATEGY_NAME = "sweep_reversal"
RISK, LEV, COST, ACCOUNT = 0.005, 3.0, 0.003, 5000.0
P = {
    "lookback": 30,      # Bars fuer das Referenz-Extrem (grosse Swings, nicht Rauschen)
    "reclaim": 0.50,     # Close-Position in der Sweep-Bar-Range (0..1)
    "vol_mult": 1.20,    # Sweep-Volumen vs. SMA20-Volumen
    "buf_atr": 1.25,     # Stop-Puffer unter dem Sweep-Extrem (x ATR)
    "rr": 0.8,           # bewusst < 1: Winrate-/DD-Profil fuer Prop-Firm-Regeln
    "max_hold": 24,      # Zeit-Exit in Bars
    "trend": 1,          # 1 = nur mit EMA200 handeln (Long ueber, Short unter)
    "atr_window": 14,
    "min_sl": 0.004,     # Stop-Distanz-Klemmen (Anteil vom Preis)
    "max_sl": 0.08,
}
WATCHLIST = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT",
             "ADAUSDT", "LINKUSDT", "DOGEUSDT"]
BINANCE = "https://api.binance.com/api/v3/klines"


def _atr(df, window):
    pc = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(),
                    (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / window, adjust=False).mean()


def signals(df, p):
    o, h, l, c = df["open"], df["high"], df["low"], df["close"]
    lb = int(p["lookback"])
    a = _atr(df, int(p["atr_window"]))

    prior_low = l.shift(1).rolling(lb).min()      # Extrem der VORHERIGEN lb Bars
    prior_high = h.shift(1).rolling(lb).max()
    rng = (h - l).replace(0, np.nan)
    close_pos = ((c - l) / rng).fillna(0.5)       # 0 = am Low, 1 = am High
    vol_ok = df["volume"] > float(p["vol_mult"]) * df["volume"].rolling(20).mean()

    swept_low = (l < prior_low) & (c > prior_low)             # Sweep + Reclaim
    swept_high = (h > prior_high) & (c < prior_high)
    long_e = (swept_low & (close_pos >= float(p["reclaim"])) & vol_ok).fillna(False)
    short_e = (swept_high & (close_pos <= 1 - float(p["reclaim"])) & vol_ok).fillna(False)
    if int(p.get("trend", 0)):
        ema200 = c.ewm(span=200, adjust=False).mean()
        long_e &= c > ema200
        short_e &= c < ema200

    buf = float(p["buf_atr"]) * a
    sl_long = ((c - (l - buf)) / c).clip(float(p["min_sl"]), float(p["max_sl"]))
    sl_short = (((h + buf) - c) / c).clip(float(p["min_sl"]), float(p["max_sl"]))
    slst = pd.Series(np.nan, df.index)
    tpst = pd.Series(np.nan, df.index)
    slst[long_e] = sl_long[long_e]
    slst[short_e] = sl_short[short_e]
    tpst[long_e | short_e] = slst[long_e | short_e] * float(p["rr"])

    global _H
    _H = int(p["max_hold"])
    ewma = pd.Series(np.nan, df.index)            # kein Bias-Exit, Zeit-Exit unten
    return long_e, short_e, slst, tpst, ewma


def simulate(df, long_e, short_e, slst, tpst, ewma):
    close, high, low = df["close"].values, df["high"].values, df["low"].values
    ix = df.index
    n = len(df)
    le, se, slv, tpv = long_e.values, short_e.values, slst.values, tpst.values
    hmax = int(globals().get("_H", P["max_hold"]))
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
        entry, tfrac = close[i], tpv[i]
        if side == "Long":
            stop, target = entry * (1 - sfrac), entry * (1 + tfrac)
        else:
            stop, target = entry * (1 + sfrac), entry * (1 - tfrac)
        realized, exit_i, reason = None, i, "time"
        for j in range(i + 1, min(n, i + hmax + 1)):
            exit_i = j
            if side == "Long":
                if low[j] <= stop:
                    realized, reason = stop / entry - 1, "stop"
                    break
                if high[j] >= target:
                    realized, reason = target / entry - 1, "target"
                    break
            else:
                if high[j] >= stop:
                    realized, reason = entry / stop - 1, "stop"
                    break
                if low[j] <= target:
                    realized, reason = entry / target - 1, "target"
                    break
        if realized is None:
            px = close[exit_i]
            realized = (px / entry - 1) if side == "Long" else (entry / px - 1)
        realized -= COST
        trades.append({"entry_time": ix[i], "exit_time": ix[exit_i], "side": side,
                       "entry_px": entry, "stop_px": stop, "target_px": target,
                       "risk_frac": sfrac, "trade_ret": realized, "exit_reason": reason})
        i = exit_i + 1
    return pd.DataFrame(trades)
