"""Bollinger Band mean reversion (John Bollinger).

Source (published): John Bollinger, "Bollinger on Bollinger Bands" (2001).
Classic return-to-the-band logic with countless open-source replicas.

- Long : close falls below the lower band (20, 2σ), trend filter close > SMA(200)
- Short: close rises above the upper band, close < SMA(200)
- Stop 2*ATR, target 1.5:1, NO bias exit (ewma = NaN):
  mean reversion exits via stop/target, not via trend lines.

NOTE: this file deliberately has NO simulate(); the lab attaches its
standard exit engine automatically (demo of the loose upload contract).
"""
import numpy as np
import pandas as pd

STRATEGY_NAME = "bollinger_meanrev"
RISK, LEV, COST, ACCOUNT = 0.0025, 1.0, 0.003, 5000.0
P = {"bb_len": 20, "bb_dev": 2.0, "trend_sma": 200, "atr_window": 14,
     "sl_atr": 2.0, "rr": 1.5}
WATCHLIST = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
             "LINKUSDT", "AVAXUSDT", "DOGEUSDT", "LTCUSDT"]
BINANCE = "https://api.binance.com/api/v3/klines"


def _atr(df, window):
    pc = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(),
                    (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / window, adjust=False).mean()


def signals(df, p):
    close = df["close"]
    mid = close.rolling(int(p["bb_len"])).mean()
    sd = close.rolling(int(p["bb_len"])).std()
    upper = mid + float(p["bb_dev"]) * sd
    lower = mid - float(p["bb_dev"]) * sd
    trend = close.rolling(int(p["trend_sma"])).mean()
    # only the crossing bar (close leaves the band), not every bar outside it
    below = close < lower
    above = close > upper
    long_e = (below & ~below.shift(1, fill_value=False) & (close > trend)).fillna(False)
    short_e = (above & ~above.shift(1, fill_value=False) & (close < trend)).fillna(False)
    a = _atr(df, int(p["atr_window"]))
    sfrac = (float(p["sl_atr"]) * a / close).clip(lower=0.005, upper=0.12)
    tfrac = sfrac * float(p["rr"])
    slst = pd.Series(np.nan, df.index); tpst = pd.Series(np.nan, df.index)
    m = long_e | short_e
    slst[m] = sfrac[m]; tpst[m] = tfrac[m]
    no_bias = pd.Series(np.nan, df.index)      # NaN ewma = no bias exit
    return long_e, short_e, slst, tpst, no_bias
