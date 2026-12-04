"""Dual Momentum (Absolute-Momentum-Variante) — adaptiert von QuantConnect.

Quelle: Gary Antonacci, "Dual Momentum Investing" (2014); Vorlage war ein
QuantConnect/LEAN-Algorithmus (DualMomentumTechStocksEnhanced, basierend auf
github.com/johnhou13579/Dual-Momentum-Trading-Bot).

WICHTIG — was bei der Uebersetzung ins Lab angepasst wurde:
- Original ist eine ROTATION ueber 5 US-Aktien (halte 100% im besten Ticker).
  Der Lab-Contract ist per-Symbol -> hier die ABSOLUTE-Momentum-Haelfte:
  Long im Symbol, wenn dessen eigener gewichteter Momentum-Score positiv dreht.
- Universum: Krypto (Binance) statt AMD/TSLA/AMZN/AAPL/SPXL.
- Lookbacks bleiben in TAGEN (21/63/126 wie im Original) und werden zur
  Laufzeit anhand des Timeframes in Bars umgerechnet — funktioniert damit
  auf jedem TF.
- Exit: Original haelt bis ein anderer Ticker gewinnt (nicht per-Symbol
  abbildbar). Hier: Bias-Exit, sobald der Momentum-Score wieder negativ wird
  (die treueste per-Symbol-Entsprechung), plus ATR-Stop als Absicherung.

KEIN simulate() — Standard-Exit-Engine des Labs.
"""
import numpy as np
import pandas as pd

STRATEGY_NAME = "dual_momentum"
RISK, LEV, COST, ACCOUNT = 0.0025, 1.0, 0.003, 5000.0
P = {
    "lookback_1m_days": 21, "lookback_3m_days": 63, "lookback_6m_days": 126,
    "weight_1m": 1.0, "weight_3m": 1.0, "weight_6m": 1.0,
    "atr_window": 14, "sl_atr": 3.0, "rr": 3.0,
    "allow_short": 0,          # Original ist long-only; 1 = Shorts spiegeln
}
WATCHLIST = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
             "LINKUSDT", "AVAXUSDT", "DOGEUSDT", "LTCUSDT"]
BINANCE = "https://api.binance.com/api/v3/klines"


def _atr(df, window):
    pc = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(),
                    (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / window, adjust=False).mean()


def _bars_per_day(df) -> float:
    """Bar-Abstand aus dem Index ableiten -> Tages-Lookbacks auf jedem TF."""
    if len(df) < 3:
        return 1.0
    sec = (df.index[-1] - df.index[-2]).total_seconds()
    return max(86400.0 / max(sec, 1.0), 1e-6)


def signals(df, p):
    close = df["close"]
    idx = df.index
    bpd = _bars_per_day(df)
    lb1 = max(int(p["lookback_1m_days"] * bpd), 1)
    lb3 = max(int(p["lookback_3m_days"] * bpd), 1)
    lb6 = max(int(p["lookback_6m_days"] * bpd), 1)

    # Gewichteter Momentum-Score wie im Original (Summe der Perioden-Returns)
    r1 = close.pct_change(lb1)
    r3 = close.pct_change(lb3)
    r6 = close.pct_change(lb6)
    score = (r1 * float(p["weight_1m"]) + r3 * float(p["weight_3m"])
             + r6 * float(p["weight_6m"]))

    pos = score > 0
    neg = score < 0
    long_e = (pos & ~pos.shift(1, fill_value=False)).fillna(False)
    if int(p.get("allow_short", 0)):
        short_e = (neg & ~neg.shift(1, fill_value=False)).fillna(False)
    else:
        short_e = pd.Series(False, idx)

    a = _atr(df, int(p["atr_window"]))
    sfrac = (float(p["sl_atr"]) * a / close).clip(lower=0.005, upper=0.12)
    tfrac = sfrac * float(p["rr"])
    slst = pd.Series(np.nan, idx); tpst = pd.Series(np.nan, idx)
    m = long_e | short_e
    slst[m] = sfrac[m]; tpst[m] = tfrac[m]

    # Bias-Exit "Score dreht negativ": Kunstlinie, die genau dann ueber dem
    # Kurs liegt, wenn der Score negativ ist -> Standard-Engine exitet Longs
    # bei close < bias. (Fuer Shorts entsprechend gespiegelt nutzbar.)
    bias = pd.Series(np.where(score > 0, close * 0.5, close * 2.0), idx)
    return long_e, short_e, slst, tpst, bias
