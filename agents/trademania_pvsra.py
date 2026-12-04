"""Trademania PVSRA — Vector-Candle-Strategie (TradingView-Indikator adaptiert).

Quelle: Trademania-PVSRA-Indikator (TradingView; basiert auf der seit 2013
genutzten MT4-PVSRA-Suite). PVSRA = Price, Volume, Support, Resistance
Analysis. Kern: "Vector Candles" — Kerzen mit aussergewoehnlichem Volumen
markieren Smart-Money-Aktivitaet; ihre Imbalance-Zonen werden revisited.

Vector-Candle-Definition (aus der Indikator-Doku uebernommen):
- KLIMAX (gruen/rot):  Volumen >= 200 % des 10-Kerzen-Schnitts ODER
                       Spread*Volumen > Maximum der letzten 10 Kerzen
- RISING (blau/lila):  Volumen >= 150 % des 10-Kerzen-Schnitts

Trade-Adaption fuer das Lab (per-Symbol, Entry/Exit-Contract):
- Long : bullische Vector-Candle (Klimax ODER Rising, Close > Open)
         + Close > Daily Open  (Tagesrichtung, wie im Indikator zentral)
         + Close > EMA(50) und EMA(50) > EMA(200)  (Trend-Stack 13/50/200/800)
         + MACD-Histogramm > 0  (Doku empfiehlt MACD als Momentum-Bestaetigung)
- Short: gespiegelt
- Stop 2*ATR, Target 2:1, Bias-Exit vs. EMA(50) — "50er-Retrace" der Doku.

Nicht abgebildet (nicht per-Symbol/Bar-Logik abbildbar): Market-Sessions,
WIL-Level, POC-Footprints, Pivot-M-Level. Das ist die handelbare Essenz.

KEIN simulate() — Standard-Exit-Engine des Labs.
"""
import numpy as np
import pandas as pd

STRATEGY_NAME = "trademania_pvsra"
RISK, LEV, COST, ACCOUNT = 0.0025, 1.0, 0.003, 5000.0
P = {"vol_window": 10, "climax_mult": 2.0, "rising_mult": 1.5,
     "ema_mid": 50, "ema_slow": 200,
     "atr_window": 14, "sl_atr": 2.0, "rr": 2.0, "use_daily_open": 1}
WATCHLIST = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
             "LINKUSDT", "AVAXUSDT", "DOGEUSDT", "LTCUSDT"]
BINANCE = "https://api.binance.com/api/v3/klines"


def _atr(df, window):
    pc = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(),
                    (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / window, adjust=False).mean()


def signals(df, p):
    close, open_, vol = df["close"], df["open"], df["volume"]
    idx = df.index
    n = int(p["vol_window"])

    # ---- Vector Candles (PVSRA-Kern) ----
    vol_avg = vol.rolling(n).mean()
    spread_vol = (df["high"] - df["low"]) * vol
    climax = (vol >= float(p["climax_mult"]) * vol_avg) | \
             (spread_vol > spread_vol.rolling(n).max().shift(1))
    rising = vol >= float(p["rising_mult"]) * vol_avg
    vector = climax | rising
    vec_bull = vector & (close > open_)
    vec_bear = vector & (close < open_)

    # ---- Kontext-Filter aus dem Indikator ----
    ema_mid = close.ewm(span=int(p["ema_mid"]), adjust=False).mean()
    ema_slow = close.ewm(span=int(p["ema_slow"]), adjust=False).mean()
    stack_bull = (close > ema_mid) & (ema_mid > ema_slow)
    stack_bear = (close < ema_mid) & (ema_mid < ema_slow)

    macd = close.ewm(span=12, adjust=False).mean() - close.ewm(span=26, adjust=False).mean()
    hist = macd - macd.ewm(span=9, adjust=False).mean()

    if int(p.get("use_daily_open", 1)):
        # Daily Open des laufenden UTC-Tages auf jede Bar gemappt
        d_open = df["open"].resample("D").first().reindex(idx, method="ffill")
        above_do = close > d_open
        below_do = close < d_open
    else:
        above_do = pd.Series(True, idx)
        below_do = pd.Series(True, idx)

    raw_long = vec_bull & stack_bull & (hist > 0) & above_do
    raw_short = vec_bear & stack_bear & (hist < 0) & below_do
    # nur die erste Vector-Candle einer Sequenz (Klimax-Cluster nicht stapeln)
    long_e = (raw_long & ~raw_long.shift(1, fill_value=False)).fillna(False)
    short_e = (raw_short & ~raw_short.shift(1, fill_value=False)).fillna(False)

    a = _atr(df, int(p["atr_window"]))
    sfrac = (float(p["sl_atr"]) * a / close).clip(lower=0.005, upper=0.12)
    tfrac = sfrac * float(p["rr"])
    slst = pd.Series(np.nan, idx); tpst = pd.Series(np.nan, idx)
    m = long_e | short_e
    slst[m] = sfrac[m]; tpst[m] = tfrac[m]
    return long_e, short_e, slst, tpst, ema_mid    # Bias-Exit = 50er EMA
