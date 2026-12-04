"""Grid Trading (Range-Naeherung) — der Krypto-Klassiker, backtestbar gemacht.

Quelle: Standard-Krypto-Grid (jede Boerse bietet Grid-Bots an; dokumentiert
u. a. in Binance/KuCoin-Grid-Guides). Echtes Grid haelt viele gleichzeitige
Orders — das laesst der Entry/Exit-Contract nicht zu. Diese Naeherung handelt
die Grid-LOGIK sequenziell:

- Anker  : SMA(anchor_len) als Grid-Mitte, Level im Abstand step_pct
- Long   : Preis kreuzt ein Grid-Level nach UNTEN (unterhalb des Ankers)
- Short  : Preis kreuzt ein Level nach OBEN (oberhalb des Ankers)
- Target : 1 Grid-Step zurueck zur Mitte · Stop: 2 Steps (rr = 0.5,
           grid-typisch: hohe Trefferquote, kleine Gewinne)
- WICHTIG: nur im Seitwaertsmarkt (ADX < adx_max) — Grid im Trend = Konto weg.
           Das ist die dokumentierte Kernschwaeche jedes Grids.

KEIN simulate() — Standard-Exit-Engine des Labs (Bias-Exit aus).
"""
import numpy as np
import pandas as pd

STRATEGY_NAME = "grid_range"
RISK, LEV, COST, ACCOUNT = 0.0025, 1.0, 0.003, 5000.0
P = {"anchor_len": 200, "step_pct": 1.5, "adx_len": 14, "adx_max": 25,
     "max_steps": 4}
WATCHLIST = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
             "LINKUSDT", "AVAXUSDT", "DOGEUSDT", "LTCUSDT"]
BINANCE = "https://api.binance.com/api/v3/klines"


def _atr(df, window):
    pc = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(),
                    (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / window, adjust=False).mean()


def _adx(df, length):
    up = df["high"].diff()
    dn = -df["low"].diff()
    plus = pd.Series(np.where((up > dn) & (up > 0), up, 0.0), df.index)
    minus = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), df.index)
    atr = _atr(df, length)
    pdi = 100 * plus.ewm(alpha=1 / length, adjust=False).mean() / atr
    mdi = 100 * minus.ewm(alpha=1 / length, adjust=False).mean() / atr
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    return dx.ewm(alpha=1 / length, adjust=False).mean()


def signals(df, p):
    close = df["close"]
    idx = df.index
    anchor = close.rolling(int(p["anchor_len"])).mean()
    step = float(p["step_pct"]) / 100.0
    max_k = int(p["max_steps"])

    # Grid-Ebene: wie viele Steps liegt der Preis von der Mitte entfernt?
    k = np.floor((close - anchor) / (anchor * step))
    k = pd.Series(k, idx)

    ranging = _adx(df, int(p["adx_len"])) < float(p["adx_max"])
    # Long: Ebene faellt (Level nach unten gekreuzt), unterhalb der Mitte,
    # aber nicht weiter als max_steps (sonst laeuft ein Trend)
    long_e = ((k < k.shift(1)) & (k < 0) & (k >= -max_k) & ranging).fillna(False)
    short_e = ((k > k.shift(1)) & (k > 0) & (k <= max_k) & ranging).fillna(False)

    sfrac = pd.Series(2 * step, idx)          # Stop = 2 Grid-Steps
    tfrac = pd.Series(step, idx)              # Target = 1 Step zur Mitte
    slst = pd.Series(np.nan, idx); tpst = pd.Series(np.nan, idx)
    m = long_e | short_e
    slst[m] = sfrac[m]; tpst[m] = tfrac[m]
    no_bias = pd.Series(np.nan, idx)
    return long_e, short_e, slst, tpst, no_bias
