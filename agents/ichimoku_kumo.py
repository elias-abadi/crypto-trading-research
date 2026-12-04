"""Ichimoku Kinko Hyo — Tenkan/Kijun-Cross mit Kumo-Filter.

Quelle: Goichi Hosoda (publiziert 1969); Standard-Setup 9/26/52.
QC-Community-Referenz: Tenkan-Kijun-Kreuzungen mit Cloud-Bestaetigung —
Kreuzungen NUR handeln, wenn der Preis auf der richtigen Seite der Wolke
steht (Kumo-Filter reduziert Seitwaertsmarkt-Fehlsignale deutlich).

- Long : Tenkan(9) kreuzt ueber Kijun(26) UND Close > Kumo-Oberkante
- Short: Tenkan kreuzt unter Kijun UND Close < Kumo-Unterkante
- Stop 2*ATR, Target 2.5:1, Bias-Exit vs. Kijun-Linie (klassischer
  Ichimoku-Trailing-Anker)

KEIN simulate() — Standard-Exit-Engine des Labs.
"""
import numpy as np
import pandas as pd

STRATEGY_NAME = "ichimoku_kumo"
RISK, LEV, COST, ACCOUNT = 0.0025, 1.0, 0.003, 5000.0
P = {"tenkan": 9, "kijun": 26, "senkou_b": 52, "shift": 26,
     "atr_window": 14, "sl_atr": 2.0, "rr": 2.5}
WATCHLIST = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
             "LINKUSDT", "AVAXUSDT", "DOGEUSDT", "LTCUSDT"]
BINANCE = "https://api.binance.com/api/v3/klines"


def _atr(df, window):
    pc = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(),
                    (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / window, adjust=False).mean()


def _midline(df, n):
    return (df["high"].rolling(n).max() + df["low"].rolling(n).min()) / 2


def signals(df, p):
    close = df["close"]
    idx = df.index
    tenkan = _midline(df, int(p["tenkan"]))
    kijun = _midline(df, int(p["kijun"]))
    shift = int(p["shift"])
    # Kumo, wie er JETZT unter/ueber dem Preis liegt (vor 26 Bars projiziert)
    senkou_a = ((tenkan + kijun) / 2).shift(shift)
    senkou_b = _midline(df, int(p["senkou_b"])).shift(shift)
    kumo_top = pd.concat([senkou_a, senkou_b], axis=1).max(axis=1)
    kumo_bot = pd.concat([senkou_a, senkou_b], axis=1).min(axis=1)

    cross_up = (tenkan > kijun) & (tenkan.shift(1) <= kijun.shift(1))
    cross_dn = (tenkan < kijun) & (tenkan.shift(1) >= kijun.shift(1))
    long_e = (cross_up & (close > kumo_top)).fillna(False)
    short_e = (cross_dn & (close < kumo_bot)).fillna(False)

    a = _atr(df, int(p["atr_window"]))
    sfrac = (float(p["sl_atr"]) * a / close).clip(lower=0.005, upper=0.12)
    tfrac = sfrac * float(p["rr"])
    slst = pd.Series(np.nan, idx); tpst = pd.Series(np.nan, idx)
    m = long_e | short_e
    slst[m] = sfrac[m]; tpst[m] = tfrac[m]
    return long_e, short_e, slst, tpst, kijun      # Bias-Exit = Kijun
