"""Funded-Donchian — der validierte Kandidat aus dem FundedAgent-Projekt.

Originalgetreue Portierung von C:\\FundedAgent\\src\\strategies\\blocks.py::donchian_breakout
(lookback 80, ATR-Stop 2.0), inkl. EIGENEM simulate() mit Close-basiertem
ATR-TRAILING-Stop — bewusst NICHT die Standard-Stop/Target-Engine des Labs,
damit hier exakt die Strategie analysiert wird, die Train/Val/Holdout bestanden hat
(Holdout: 96.6% Survival, Profit Factor 1.08).

Logik:
- Entry Long : Close bricht ueber das 80-Perioden-Hoch (Donchian, ohne aktuelles Candle)
- Entry Short: Close bricht unter das 80-Perioden-Tief
- Exit       : ATR-Trailing-Stop (2.0 * ATR14, simpler Rolling-Mean-ATR). Der Stop
               wandert nur in Trade-Richtung nach; Exit sobald der CLOSE den Stop reisst.
               Kein festes Target, kein Zeit-Exit, kein Bias-Exit.
- Re-Entry   : erst wenn wieder flach UND ein neuer Kanalbruch vorliegt.

Trefferquote ~35% (Trendfolge): viele kleine Verluste, wenige grosse Gewinner.
Entscheidend ist Profit Factor / Expectancy, nicht die Winrate.
"""
import numpy as np
import pandas as pd

STRATEGY_NAME = "funded_donchian"
RISK, LEV, COST, ACCOUNT = 0.0025, 1.0, 0.003, 5000.0
P = {"channel": 80, "atr_window": 14, "sl_atr": 2.0}
WATCHLIST = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT",
             "BNBUSDT", "ADAUSDT", "DOGEUSDT", "LINKUSDT"]
BINANCE = "https://api.binance.com/api/v3/klines"


def _atr(df, window):
    """Simpler Rolling-Mean-ATR — identisch zu blocks.py._atr (NICHT ewm)."""
    pc = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(),
                    (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.rolling(window).mean()


def _run(df, p):
    """Exakte State-Machine aus blocks.py. Gibt abgeschlossene Trades zurueck
    (die am Datenende offene Position wird — wie im Backtest — verworfen)."""
    lookback = int(p["channel"])
    mult = float(p["sl_atr"])
    close = df["close"]
    high_ch = df["high"].rolling(lookback).max().shift(1)
    low_ch = df["low"].rolling(lookback).min().shift(1)
    atr = _atr(df, int(p["atr_window"]))

    trades = []
    pos = 0            # 0 flat, 1 long, -1 short
    stop = 0.0
    entry_i = -1
    entry_stop = np.nan
    for i in range(lookback, len(df)):
        c = close.iat[i]
        a = atr.iat[i]
        if pos == 0:
            if c > high_ch.iat[i]:
                pos, stop, entry_i, entry_stop = 1, c - mult * a, i, c - mult * a
            elif c < low_ch.iat[i]:
                pos, stop, entry_i, entry_stop = -1, c + mult * a, i, c + mult * a
        elif pos == 1:
            stop = max(stop, c - mult * a)
            if c < stop:
                trades.append((entry_i, i, "Long", entry_stop))
                pos = 0
        else:
            stop = min(stop, c + mult * a)
            if c > stop:
                trades.append((entry_i, i, "Short", entry_stop))
                pos = 0
    return trades, atr


def signals(df, p):
    """Contract-Rueckgabe fuer Marker/Feed. Entry-Marker aus der echten
    State-Machine (nur tatsaechlich genommene Einstiege), Stop-Fraktion je Entry.
    Kein Target (tp=NaN), kein Bias-Exit (ewma=NaN) — Exit macht simulate()."""
    trades, atr = _run(df, p)
    close = df["close"]
    long_e = pd.Series(False, index=df.index)
    short_e = pd.Series(False, index=df.index)
    slst = pd.Series(np.nan, index=df.index)
    for entry_i, _exit_i, side, entry_stop in trades:
        ts = df.index[entry_i]
        (long_e if side == "Long" else short_e).iat[entry_i] = True
        slst.iat[entry_i] = abs(close.iat[entry_i] - entry_stop) / close.iat[entry_i]
    tpst = pd.Series(np.nan, index=df.index)
    ewma = pd.Series(np.nan, index=df.index)
    return long_e, short_e, slst, tpst, ewma


def simulate(df, long_e, short_e, slst, tpst, ewma):
    """Autoritative Trade-Erzeugung: eigener Close-basierter ATR-Trailing-Stop.
    Ignoriert die uebergebenen Signale bewusst und rechnet aus df (Fidelity)."""
    p = {**P}
    trades_raw, _atr_s = _run(df, p)
    close = df["close"]
    rows = []
    for entry_i, exit_i, side, entry_stop in trades_raw:
        entry = float(close.iat[entry_i])
        exit_px = float(close.iat[exit_i])
        gross = (exit_px / entry - 1) if side == "Long" else (entry / exit_px - 1)
        rows.append({
            "entry_time": df.index[entry_i],
            "exit_time": df.index[exit_i],
            "side": side,
            "entry_px": entry,
            "stop_px": float(entry_stop),
            "target_px": np.nan,
            "risk_frac": abs(entry - entry_stop) / entry,
            "trade_ret": gross - COST,
            "exit_reason": "trail",
        })
    return pd.DataFrame(rows)
