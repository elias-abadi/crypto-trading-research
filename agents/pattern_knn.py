"""Pattern-k-NN — Analog-Matching auf normalisierten Return-Fenstern.

Idee (Lo/Mamaysky/Wang 2000 "Foundations of Technical Analysis" +
klassisches Nearest-Neighbor-Forecasting): das aktuelle Kursmuster
(letzte `win` Bars, z-normalisierte Log-Returns) wird gegen ALLE bereits
abgeschlossenen historischen Fenster gematcht. Die k aehnlichsten Analoga
stimmen ab: nur wenn ein klarer Anteil (`agree`) derselben Richtung folgte
UND der Median-Forward-Return die Kosten deutlich schlaegt, wird gehandelt.

Lookahead-frei: fuer Bar t sind nur Analoga zugelassen, deren Forward-
Fenster (h Bars) VOR t abgeschlossen ist (e_j + h <= e_i). Nachbar-Fenster
werden per Non-Max-Suppression (Mindestabstand h Bars) dedupliziert, damit
nicht 40x dasselbe Ereignis abstimmt.

Exits: ATR-Stop, Target = rr * Stop, Zeit-Exit nach `horizon` Bars
(die Prognose der Analoga gilt genau fuer diesen Horizont).

BEFUND (2026-07-05, IS 2024-07..2025-12, 4 Majors, 4h, 54-Config-Sweep):
KEIN belastbarer Edge. Verluste entsprechen fast exakt dem Kosten-Drag;
Brutto-Edge ~0 ueber alle Configs (beste Zellen 4-11 Trades = Rauschen).
Bewusst als dokumentiertes Negativ-Ergebnis behalten — und als Demo fuer
den indicator()-Hook (Analog-Konsens-Subpane im Backtest-Chart).
"""
import numpy as np
import pandas as pd

STRATEGY_NAME = "pattern_knn"
RISK, LEV, COST, ACCOUNT = 0.005, 3.0, 0.003, 5000.0
P = {
    "win": 24,          # Musterlaenge in Bars
    "horizon": 12,      # Prognose-/Halte-Horizont in Bars
    "k": 40,            # Anzahl Analoga
    "agree": 0.70,      # Mindest-Einigkeit der Analoga (0.5..1)
    "min_edge": 1.5,    # Median-|fwd| muss > min_edge * COST sein
    "min_sim": 0.30,    # Mindest-Korrelation der gewaehlten Analoga (0..1)
    "vol_band": 2.0,    # Analog-Vol darf max. Faktor x von Query-Vol abweichen
    "min_hist": 400,    # Bars Historie, bevor ueberhaupt gehandelt wird
    "atr_window": 14,
    "sl_atr": 2.0,
    "rr": 1.2,
}
WATCHLIST = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT",
             "ADAUSDT", "LINKUSDT", "DOGEUSDT"]
BINANCE = "https://api.binance.com/api/v3/klines"


def _atr(df, window):
    pc = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(),
                    (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / window, adjust=False).mean()


def _analog_votes(close, L, h, k, min_hist, min_sim=0.0, vol_band=0.0):
    """Fuer jeden Bar: Einigkeit + Median-Forward-Return der k Analoga.

    Rueckgabe: (pos_share, med_fwd) als float-Arrays (NaN = kein Signal
    moeglich). Distanz = Korrelation der z-normalisierten Return-Fenster
    (Skalarprodukt normierter Vektoren — shape matching, skalenfrei).
    Votes sind aehnlichkeitsgewichtet; `min_sim` verwirft Bars, deren
    beste Analoga nur Rausch-Korrelation haben; `vol_band` > 1 laesst nur
    Analoga aus aehnlichem Vol-Regime zu (Faktor-Band um Query-Fenster-Vol)."""
    logc = np.log(close)
    r = np.diff(logc)                            # n-1 Returns
    nr = len(r)
    n = len(close)
    pos_share = np.full(n, np.nan)
    med_fwd = np.full(n, np.nan)
    if nr < min_hist + L + h:
        return pos_share, med_fwd

    # Fenster: W[e] = Returns r[e-L+1 .. e]  (e = Return-Index des Fensterendes)
    from numpy.lib.stride_tricks import sliding_window_view
    W = sliding_window_view(r, L).astype(np.float32)     # (nr-L+1, L)
    mu = W.mean(axis=1, keepdims=True)
    sd = W.std(axis=1, keepdims=True)
    sd[sd < 1e-12] = 1e-12
    Wn = (W - mu) / sd                                    # ||row||^2 = L
    nw = len(W)

    # Fenster w deckt Returns r[w..w+L-1] ab -> letzter benoetigter Close-Index
    # ist w+L (r[t] braucht close[t+1]). Forward startet also bei Close w+L.
    fwd = np.full(nw, np.nan, dtype=np.float32)
    ce = np.arange(nw) + L                                # Close-Index je Fensterende
    ok = ce + h < n
    fwd[ok] = (logc[ce[ok] + h] - logc[ce[ok]]).astype(np.float32)

    sdv = sd[:, 0]                                        # Fenster-Vol je Analog
    first = max(min_hist, L + h)                          # erster Query-Fensterindex
    take = min(4 * k, 256)                                # Kandidaten vor NMS
    chunk = 256
    for c0 in range(first, nw, chunk):
        c1 = min(c0 + chunk, nw)
        sims = Wn[c0:c1] @ Wn.T                           # (chunk, nw) Korrelation*L
        for i in range(c0, c1):
            hi = i - h                                    # Analog-Forward muss abgeschlossen sein
            if hi < k:
                continue
            s = sims[i - c0, :hi].copy()
            if vol_band and vol_band > 1.0:               # nur aehnliches Vol-Regime
                ratio = sdv[:hi] / max(sdv[i], 1e-12)
                s[(ratio > vol_band) | (ratio < 1.0 / vol_band)] = -1e9
            cand = np.argpartition(s, -min(take, hi))[-min(take, hi):]
            cand = cand[np.argsort(s[cand])[::-1]]        # beste zuerst
            picked = []
            for j in cand:                                # NMS: Mindestabstand h Bars
                if s[j] <= -1e8:
                    break
                if all(abs(int(j) - q) >= h for q in picked):
                    picked.append(int(j))
                    if len(picked) >= k:
                        break
            if len(picked) < k:
                continue
            f = fwd[picked]
            corr = s[picked] / L                          # Korrelation in [-1, 1]
            m = ~np.isnan(f)
            f, corr = f[m], corr[m]
            if len(f) < k * 0.8 or float(corr.mean()) < min_sim:
                continue
            w = np.clip(corr, 0.05, None)                 # aehnlichere Analoga zaehlen mehr
            ci = i + L                                    # Close-Index dieses Bars
            pos_share[ci] = float(w[f > 0].sum() / w.sum())
            med_fwd[ci] = float(np.median(f))
    return pos_share, med_fwd


_VOTE_CACHE: dict = {}                                    # (df/param-key) -> (pos, mfwd)


def _votes_cached(close_vals, index, p):
    key = (len(index), int(index[0].value), int(index[-1].value),
           int(p["win"]), int(p["horizon"]), int(p["k"]), int(p["min_hist"]),
           round(float(p.get("min_sim", 0.0)), 4), round(float(p.get("vol_band", 0.0)), 4))
    hit = _VOTE_CACHE.get(key)
    if hit is None:
        hit = _analog_votes(close_vals, int(p["win"]), int(p["horizon"]),
                            int(p["k"]), int(p["min_hist"]),
                            float(p.get("min_sim", 0.0)), float(p.get("vol_band", 0.0)))
        if len(_VOTE_CACHE) > 8:
            _VOTE_CACHE.clear()
        _VOTE_CACHE[key] = hit
    return hit


INDICATOR_NAME = "Analog-Konsens (Long-Anteil)"


def indicator(df, p):
    """Innensicht fuer die Plattform: Anteil der Analoga, die Long stimmen."""
    pos, _ = _votes_cached(df["close"].values.astype(np.float64), df.index, p)
    return pd.Series(pos, df.index)


def signals(df, p):
    close = df["close"]
    L, h = int(p["win"]), int(p["horizon"])
    global _H
    _H = h                                                # Zeit-Exit-Horizont fuer simulate()
    pos, mfwd = _votes_cached(close.values.astype(np.float64), df.index, p)
    pos = pd.Series(pos, df.index)
    mfwd = pd.Series(mfwd, df.index)

    agree = float(p["agree"])
    edge = float(p["min_edge"]) * COST
    long_e = ((pos >= agree) & (mfwd > edge)).fillna(False)
    short_e = ((pos <= 1 - agree) & (mfwd < -edge)).fillna(False)

    a = _atr(df, int(p["atr_window"]))
    sfrac = (float(p["sl_atr"]) * a / close).clip(lower=0.005, upper=0.12)
    tfrac = sfrac * float(p["rr"])
    slst = pd.Series(np.nan, df.index)
    tpst = pd.Series(np.nan, df.index)
    m = long_e | short_e
    slst[m] = sfrac[m]
    tpst[m] = tfrac[m]
    ewma = pd.Series(np.nan, df.index)            # kein Bias-Exit — Zeit-Exit in simulate()
    return long_e, short_e, slst, tpst, ewma


def simulate(df, long_e, short_e, slst, tpst, ewma):
    """Standard-Exit-Loop, aber Zeit-Exit nach P['horizon'] Bars —
    die Analog-Prognose gilt exakt fuer diesen Horizont."""
    close, high, low = df["close"].values, df["high"].values, df["low"].values
    ix = df.index
    n = len(df)
    le, se, slv, tpv = long_e.values, short_e.values, slst.values, tpst.values
    hmax = int(globals().get("_H", P["horizon"]))   # von signals() gesetzt (Param-Override!)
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
        if realized is None:                       # Zeit-Exit zum Horizont
            px = close[exit_i]
            realized = (px / entry - 1) if side == "Long" else (entry / px - 1)
        realized -= COST
        trades.append({"entry_time": ix[i], "exit_time": ix[exit_i], "side": side,
                       "entry_px": entry, "stop_px": stop, "target_px": target,
                       "risk_frac": sfrac, "trade_ret": realized, "exit_reason": reason})
        i = exit_i + 1
    return pd.DataFrame(trades)
