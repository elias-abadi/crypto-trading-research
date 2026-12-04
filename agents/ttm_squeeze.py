"""TTM Squeeze — John Carter.

Quelle: John Carter, "Mastering the Trade" (2005); QC-Forum-Implementierung
"The Squeeze PRO Momentum Indicator" (quantconnect.com/forum/discussion/14144).

Idee: Bollinger-Baender (20, 2σ) INNERHALB des Keltner-Kanals (20, 1.5*ATR)
= "Squeeze" (Volatilitaet komprimiert). Loest sich der Squeeze, folgt oft ein
impulsiver Move — Richtung gibt das Momentum-Histogramm (LinReg des Abstands
zum Donchian/SMA-Mittel) vor.

- Long : Squeeze geht von AN auf AUS und Momentum > 0
- Short: Squeeze-Release und Momentum < 0
- Stop 2*ATR, Target 2:1, Bias-Exit vs. EMA(21) (Carters Standard-Trailing)

KEIN simulate() — Standard-Exit-Engine des Labs.
"""
import numpy as np
import pandas as pd

STRATEGY_NAME = "ttm_squeeze"
RISK, LEV, COST, ACCOUNT = 0.0025, 1.0, 0.003, 5000.0
P = {"length": 20, "bb_dev": 2.0, "kc_mult": 1.5, "mom_len": 20,
     "atr_window": 14, "sl_atr": 2.0, "rr": 2.0, "exit_ema": 21}
WATCHLIST = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
             "LINKUSDT", "AVAXUSDT", "DOGEUSDT", "LTCUSDT"]
BINANCE = "https://api.binance.com/api/v3/klines"


def _atr(df, window):
    pc = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(),
                    (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / window, adjust=False).mean()


def _linreg_last(s, length):
    """Letzter Wert der Rolling-Linearregression (wie TOS/TradingView linreg)."""
    x = np.arange(length, dtype=float)
    x_mean = x.mean()
    denom = ((x - x_mean) ** 2).sum()

    def fit(win):
        y_mean = win.mean()
        slope = ((x - x_mean) * (win - y_mean)).sum() / denom
        return y_mean + slope * (length - 1 - x_mean)

    return s.rolling(length).apply(fit, raw=True)


def signals(df, p):
    close = df["close"]
    idx = df.index
    n = int(p["length"])

    mid = close.rolling(n).mean()
    sd = close.rolling(n).std()
    bb_up, bb_lo = mid + float(p["bb_dev"]) * sd, mid - float(p["bb_dev"]) * sd
    a = _atr(df, n)
    kc_up, kc_lo = mid + float(p["kc_mult"]) * a, mid - float(p["kc_mult"]) * a
    squeeze_on = (bb_up < kc_up) & (bb_lo > kc_lo)

    # Momentum: Close-Abstand zum Mittel aus Donchian-Mitte und SMA, linreg-geglaettet
    don_mid = (df["high"].rolling(n).max() + df["low"].rolling(n).min()) / 2
    basis = (don_mid + mid) / 2
    mom = _linreg_last(close - basis, int(p["mom_len"]))

    release = squeeze_on.shift(1, fill_value=False) & ~squeeze_on
    long_e = (release & (mom > 0)).fillna(False)
    short_e = (release & (mom < 0)).fillna(False)

    atr14 = _atr(df, int(p["atr_window"]))
    sfrac = (float(p["sl_atr"]) * atr14 / close).clip(lower=0.005, upper=0.12)
    tfrac = sfrac * float(p["rr"])
    slst = pd.Series(np.nan, idx); tpst = pd.Series(np.nan, idx)
    m = long_e | short_e
    slst[m] = sfrac[m]; tpst[m] = tfrac[m]
    return long_e, short_e, slst, tpst, close.ewm(span=int(p["exit_ema"]), adjust=False).mean()
