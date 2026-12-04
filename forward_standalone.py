"""Forward-Paper-Engine (STANDALONE) — eine Datei, für Hermes/VPS.

Nur Abhängigkeiten: pandas, numpy, requests.  KEIN Projekt-Setup nötig.
Strategie fixiert: sk_confluence · 4h · Score>=2 · 0,25% Risiko · DD-Waechter -4%.

Einrichten:
    python3 -m venv .venv
    .venv/bin/pip install pandas numpy requests
Lauf (nach jedem 4h-Close):
    FORWARD_LIVE_START=2026-07-04 .venv/bin/python forward_standalone.py

Ausgabe:
    stdout          eine SIGNAL-Zeile je Setup (an Elias pushen)
    forward_signals.json    maschinenlesbar (equity, dd, guard, signals[])
    forward_ledger.csv      alle Paper-Trades seit Go-Live
"""
import json
import os
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import requests

warnings.filterwarnings("ignore")

# ---------------- Konfiguration ----------------
HERE = Path(__file__).resolve().parent
TF, RISK, LEV, ACCOUNT = "4h", 0.0025, 1.0, 5000.0
DAILY_STOP, GUARD, TARGET, MAXDD = 0.03, 0.04, 0.05, 0.06
COST = 0.003
LIVE_START = os.environ.get("FORWARD_LIVE_START", "2026-07-04")
P = {"swing": 12, "ema_fast": 20, "sr_tol": 0.015, "poc_tol": 0.02,
     "poc_window": 120, "min_score": 2, "sl_atr": 2.0, "rr": 3.0, "atr_window": 14}

# --- Elias-Erweiterung (2026-07-04): Struktur- + Equilibrium-Filter --------
# Zusaetzliche Entry-Gates auf der UEBERGEORDNETEN, bestaetigten Marktstruktur.
# Beide per Flag schaltbar; die SL-/Ziel-/Risikologik bleibt unangetastet.
USE_STRUCT = True     # Higher-High/Lower-Low: Long nur im bestaetigten Aufwaerts-
                      # Leg, Short nur im Abwaerts-Leg -> NICHT gegen Higher Highs
                      # shorten. confirmed_swings bestaetigt einen Pivot erst
                      # MAJOR_SWING Bars spaeter = "auf Bestaetigung warten".
USE_EQUI = True       # Equilibrium (0.5-Fib des Major-Swings): Long nur im
                      # Discount (< 0.5), Short nur im Premium (> 0.5) -> keine
                      # Entries nach bereits gelaufenem, massivem Impuls.
                      # ACHTUNG: im 10-Fenster-Test SEHR restriktiv (Frequenz
                      # stark runter). Bei zu wenigen Signalen zuerst hier False.
MAJOR_SWING = 34      # Lookback der uebergeordneten Struktur (Bestaetigungsfenster).
WATCHLIST = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
             "LINKUSDT", "AVAXUSDT", "DOGEUSDT", "LTCUSDT", "DOTUSDT", "ATOMUSDT",
             "NEARUSDT", "TRXUSDT", "UNIUSDT", "FILUSDT", "INJUSDT"]
BINANCE = "https://api.binance.com/api/v3/klines"
TF_MS = {"15m": 900_000, "1h": 3_600_000, "4h": 14_400_000,
         "8h": 28_800_000, "12h": 43_200_000, "1d": 86_400_000}

# ---------------- Daten ----------------
def fetch_recent(symbol, tf="4h", days=320):
    end = int(pd.Timestamp.now(tz="UTC").timestamp() * 1000)
    cur = end - days * 86_400_000
    rows = []
    while cur < end:
        r = requests.get(BINANCE, params={"symbol": symbol, "interval": tf,
                         "startTime": cur, "limit": 1000}, timeout=30)
        r.raise_for_status()
        b = r.json()
        if not b:
            break
        rows.extend(b); cur = b[-1][0] + TF_MS[tf]; time.sleep(0.1)
    cols = ["t", "open", "high", "low", "close", "volume", "x1", "x2", "x3", "x4", "x5", "x6"]
    df = pd.DataFrame(rows, columns=cols)[["t", "open", "high", "low", "close", "volume"]].astype(float)
    df["t"] = pd.to_datetime(df["t"], unit="ms", utc=True)
    df = df.set_index("t").sort_index()
    return df[~df.index.duplicated(keep="first")].iloc[:-1]

# ---------------- Indikatoren ----------------
def ema(s, span):
    return s.ewm(span=span, adjust=False).mean()

def atr(df, window=14):
    pc = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(),
                    (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / window, adjust=False).mean()

def mtf_ema(df, rule, span):
    h = df["close"].resample(rule).last()
    e = h.ewm(span=span, adjust=False).mean().shift(1)
    return e.reindex(df.index, method="ffill")

def confirmed_swings(df, left, right):
    high, low = df["high"].values, df["low"].values
    n = len(df)
    lsh = lsl = np.nan; ish = isl = -1
    osh = np.full(n, np.nan); osl = np.full(n, np.nan); oup = np.zeros(n, bool)
    for t in range(n):
        c = t - right
        if c - left >= 0:
            if high[c] == high[c - left:t + 1].max():
                lsh, ish = high[c], c
            if low[c] == low[c - left:t + 1].min():
                lsl, isl = low[c], c
        osh[t], osl[t], oup[t] = lsh, lsl, isl < ish
    ix = df.index
    return pd.Series(osh, ix), pd.Series(osl, ix), pd.Series(oup, ix)

def volume_poc(df, window=120, bins=24):
    tp = ((df["high"] + df["low"] + df["close"]) / 3).values
    vol = df["volume"].values
    n = len(df); poc = np.full(n, np.nan)
    for i in range(window, n):
        p = tp[i - window:i]; v = vol[i - window:i]
        lo, hi = p.min(), p.max()
        if hi <= lo:
            continue
        idx = ((p - lo) / (hi - lo) * (bins - 1)).astype(int)
        vb = np.bincount(idx, weights=v, minlength=bins)
        poc[i] = lo + (int(vb.argmax()) + 0.5) / bins * (hi - lo)
    return pd.Series(poc, df.index)

# ---------------- Strategie (sk_confluence) ----------------
def signals(df, p):
    close = df["close"]
    e_fast = ema(close, int(p["ema_fast"]))
    e_4h = mtf_ema(df, "4h", 20); e_d = mtf_ema(df, "D", 20); e_w = mtf_ema(df, "W", 20)
    bias_long = (close > e_d) & (close > e_w)
    bias_short = (close < e_d) & (close < e_w)
    sh, sl, up = confirmed_swings(df, int(p["swing"]), int(p["swing"]))
    rng = sh - sl
    gp_l = up & (close >= sh - 0.667 * rng) & (close <= sh - 0.5 * rng) & (rng > 0)
    gp_s = (~up) & (close >= sl + 0.5 * rng) & (close <= sl + 0.667 * rng) & (rng > 0)
    tol = float(p["sr_tol"])
    sr_l = ((close - sl).abs() / close <= tol); sr_s = ((close - sh).abs() / close <= tol)
    st_l = (close > e_fast) & (close > e_4h); st_s = (close < e_fast) & (close < e_4h)
    poc = volume_poc(df, int(p["poc_window"]), 24)
    pn = ((close - poc).abs() / close <= float(p["poc_tol"])).fillna(False)
    sc_l = gp_l.astype(int) + sr_l.astype(int) + st_l.astype(int) + pn.astype(int)
    sc_s = gp_s.astype(int) + sr_s.astype(int) + st_s.astype(int) + pn.astype(int)
    ms = int(p["min_score"])
    long_e = (bias_long & (sc_l >= ms)).fillna(False)
    short_e = (bias_short & (sc_s >= ms)).fillna(False)

    # --- Elias-Filter: uebergeordnete Struktur + Equilibrium (Bestaetigung) --
    # Long nur im bestaetigten Aufwaerts-Leg & im Discount; Short nur im
    # bestaetigten Abwaerts-Leg & im Premium. confirmed_swings(MAJOR_SWING)
    # liefert erst mit Verzoegerung ein Signal = wartet auf die Bestaetigung.
    if USE_STRUCT or USE_EQUI:
        shM, slM, upM = confirmed_swings(df, MAJOR_SWING, MAJOR_SWING)
        allow_l = pd.Series(True, index=df.index)
        allow_s = pd.Series(True, index=df.index)
        if USE_STRUCT:
            upM = upM.fillna(False)
            allow_l = allow_l & upM            # Long nur im Aufwaerts-Leg
            allow_s = allow_s & (~upM)         # Short nur im Abwaerts-Leg (kein HH-Short)
        if USE_EQUI:
            eqM = (shM + slM) / 2.0
            allow_l = allow_l & (close <= eqM).fillna(False)   # Discount -> Long
            allow_s = allow_s & (close >= eqM).fillna(False)   # Premium  -> Short
        long_e = (long_e & allow_l).fillna(False)
        short_e = (short_e & allow_s).fillna(False)

    a = atr(df, int(p["atr_window"]))
    sfrac = (float(p["sl_atr"]) * a / close).clip(lower=0.005, upper=0.12)
    tfrac = sfrac * float(p["rr"])
    slst = pd.Series(np.nan, df.index); tpst = pd.Series(np.nan, df.index)
    m = long_e | short_e
    slst[m] = sfrac[m]; tpst[m] = tfrac[m]
    return long_e, short_e, slst, tpst, e_w

# ---------------- Trade-Simulation (harter Stop) ----------------
def simulate(df, long_e, short_e, slst, tpst, ewma):
    close, high, low = df["close"].values, df["high"].values, df["low"].values
    wv = ewma.values; ix = df.index; n = len(df)
    le, se, slv, tpv = long_e.values, short_e.values, slst.values, tpst.values
    trades = []; i = 0
    while i < n:
        isl, iss = le[i], se[i]
        if not (isl or iss):
            i += 1; continue
        sfrac = slv[i]
        if np.isnan(sfrac) or sfrac <= 0:
            i += 1; continue
        side = "Long" if isl else "Short"; entry = close[i]; tfrac = tpv[i]
        if side == "Long":
            stop = entry * (1 - sfrac); target = entry * (1 + tfrac)
        else:
            stop = entry * (1 + sfrac); target = entry * (1 - tfrac)
        realized, exit_i, reason = None, i, "eod"
        for j in range(i + 1, min(n, i + 300)):
            exit_i = j
            if side == "Long":
                if low[j] <= stop:
                    realized = stop / entry - 1; reason = "stop"; break
                if high[j] >= target:
                    realized = target / entry - 1; reason = "target"; break
                if close[j] < wv[j]:
                    realized = close[j] / entry - 1; reason = "bias"; break
            else:
                if high[j] >= stop:
                    realized = entry / stop - 1; reason = "stop"; break
                if low[j] <= target:
                    realized = entry / target - 1; reason = "target"; break
                if close[j] > wv[j]:
                    realized = entry / close[j] - 1; reason = "bias"; break
        if realized is None:
            px = close[exit_i]
            realized = (px / entry - 1) if side == "Long" else (entry / px - 1)
        realized -= COST
        trades.append({"entry_time": ix[i], "exit_time": ix[exit_i], "side": side,
                       "entry_px": entry, "stop_px": stop, "target_px": target,
                       "risk_frac": sfrac, "trade_ret": realized, "exit_reason": reason})
        i = exit_i + 1
    return pd.DataFrame(trades)

# ---------------- Forward-Main ----------------
def main():
    live = pd.Timestamp(LIVE_START, tz="UTC")
    closed, open_pos, active = [], [], []
    for sym in WATCHLIST:
        try:
            df = fetch_recent(sym, TF)
        except Exception as e:
            print(f"# {sym} fetch ERR {str(e)[:40]}"); continue
        le, se, slst, tpst, ewma = signals(df, P)
        tr = simulate(df, le, se, slst, tpst, ewma)
        last_ts, px = df.index[-1], float(df["close"].iloc[-1])
        for t in tr.itertuples():
            if pd.Timestamp(t.entry_time) < live:
                continue
            rec = {"symbol": sym, "entry_time": str(t.entry_time), "exit_time": str(t.exit_time),
                   "side": t.side, "entry_px": t.entry_px, "stop_px": t.stop_px,
                   "target_px": t.target_px, "trade_ret": t.trade_ret,
                   "exit_reason": t.exit_reason, "risk_frac": t.risk_frac}
            if t.exit_reason == "eod" and pd.Timestamp(t.exit_time) == last_ts:
                open_pos.append({**rec, "now_px": px})
            else:
                closed.append(rec)
        if bool(le.iloc[-1]) or bool(se.iloc[-1]):
            side = "Long" if le.iloc[-1] else "Short"
            sfrac = float(slst.iloc[-1]) if not pd.isna(slst.iloc[-1]) else 0.0
            tfrac = float(tpst.iloc[-1]) if not pd.isna(tpst.iloc[-1]) else 0.0
            stop = px * (1 - sfrac) if side == "Long" else px * (1 + sfrac)
            tgt = px * (1 + tfrac) if side == "Long" else px * (1 - tfrac)
            posf = min(RISK / max(sfrac, 1e-4), LEV)
            active.append({"symbol": sym, "side": side, "entry": px, "stop": stop,
                           "target": tgt, "size_usd": posf * ACCOUNT, "units": posf * ACCOUNT / px})

    equity, peak, cur, dstart, blocked, halted, maxdd = ACCOUNT, ACCOUNT, None, ACCOUNT, False, False, 0.0
    for t in sorted(closed, key=lambda x: x["exit_time"]):
        d = pd.Timestamp(t["exit_time"]).date()
        if d != cur:
            cur, dstart, blocked = d, equity, False
        if blocked or halted:
            continue
        pos = min(RISK / max(t["risk_frac"], 1e-4), LEV)
        equity *= (1 + pos * t["trade_ret"]); peak = max(peak, equity)
        maxdd = min(maxdd, equity / peak - 1)
        if equity / peak - 1 <= -GUARD:
            halted = True
        if equity <= dstart * (1 - DAILY_STOP):
            blocked = True
    if closed:
        pd.DataFrame(closed).to_csv(HERE / "forward_ledger.csv", index=False)
    ret = equity / ACCOUNT - 1

    sigs = [{"symbol": a["symbol"], "side": a["side"], "entry": round(a["entry"], 6),
             "stop": round(a["stop"], 6), "target": round(a["target"], 6),
             "size_usd": round(a["size_usd"], 2), "units": round(a["units"], 6),
             "rr": "3:1"} for a in active]
    payload = {"time": pd.Timestamp.now(tz="UTC").isoformat(), "tf": TF, "account": ACCOUNT,
               "equity": round(equity, 2), "return_pct": round(ret * 100, 2),
               "max_dd_pct": round(maxdd * 100, 2), "guard_active": halted,
               "target_progress_pct": round(ret / TARGET * 100, 1),
               "open_positions": len(open_pos), "closed_trades": len(closed), "signals": sigs}
    (HERE / "forward_signals.json").write_text(json.dumps(payload, indent=2))

    print(f"EQUITY {equity:,.0f} ({ret:+.2%}) DD {maxdd:.1%} closed={len(closed)} "
          f"open={len(open_pos)}" + (" HALT" if halted else ""))
    for s in sigs:
        print(f"SIGNAL {s['symbol']} {s['side'].upper()} entry={s['entry']} "
              f"SL={s['stop']} TP={s['target']} size={s['size_usd']}$ ({s['units']} units)")
    if not sigs:
        print("SIGNAL none")


if __name__ == "__main__":
    main()
