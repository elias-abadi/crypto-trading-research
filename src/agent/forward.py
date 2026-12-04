"""Forward-Paper-Engine — LIVE-Betrieb der gehärteten Strategie (Hermes/Taskplaner).

FIXIERT: sk_confluence · 4h · Score≥2 · 0,25% Risiko · DD-Wächter −4% · Majors.
Läuft nach jedem 4h-Close. Deterministisch, kein LLM im Loop → 0 Tokens.

Ausgabe:
  docs/FORWARD_STATUS.md   Konto, offene Positionen, heutige Signale mit Levels
  docs/forward_ledger.csv  alle Paper-Trades seit Live-Start

Aufruf:  .venv\\Scripts\\python -m src.agent.forward
"""
import json
import os
import time
import warnings
warnings.filterwarnings("ignore")

import pandas as pd
import requests

from src.backtest.managed_sim import simulate_from_signals
from src.config import ROOT
from src.data.fetch import BINANCE_URL, COLUMNS, TF_MS
from src.strategies.registry import get_strategy

STATUS = ROOT / "docs" / "FORWARD_STATUS.md"
LEDGER = ROOT / "docs" / "forward_ledger.csv"
SIGNALS_JSON = ROOT / "docs" / "forward_signals.json"
TF, RISK, LEV, ACCOUNT = "4h", 0.0025, 1.0, 5000.0
DAILY_STOP, GUARD, TARGET, MAXDD = 0.03, 0.04, 0.05, 0.06
# Go-Live per Umgebungsvariable überschreibbar (VPS): set FORWARD_LIVE_START=YYYY-MM-DD
LIVE_START = os.environ.get("FORWARD_LIVE_START", "2026-07-03")
PARAMS = {"swing": 12, "ema_fast": 20, "sr_tol": 0.015, "poc_tol": 0.02,
          "poc_window": 120, "min_score": 2, "sl_atr": 2.0, "rr": 3.0, "atr_window": 14}
WATCHLIST = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
             "LINKUSDT", "AVAXUSDT", "DOGEUSDT", "LTCUSDT", "DOTUSDT", "ATOMUSDT",
             "NEARUSDT", "TRXUSDT", "UNIUSDT", "FILUSDT", "INJUSDT"]


def fetch_recent(symbol, tf="4h", days=320):
    end = int(pd.Timestamp.now(tz="UTC").timestamp() * 1000)
    cur = end - days * 86_400_000
    rows = []
    while cur < end:
        r = requests.get(BINANCE_URL, params={"symbol": symbol, "interval": tf,
                         "startTime": cur, "limit": 1000}, timeout=30)
        r.raise_for_status()
        b = r.json()
        if not b:
            break
        rows.extend(b); cur = b[-1][0] + TF_MS[tf]; time.sleep(0.1)
    df = pd.DataFrame(rows, columns=COLUMNS)
    df = df[["open_time", "open", "high", "low", "close", "volume"]].astype(float)
    df["open_time"] = pd.to_datetime(df["open_time"], unit="ms", utc=True)
    df = df.set_index("open_time").sort_index()
    return df[~df.index.duplicated(keep="first")].iloc[:-1]   # offene Kerze verwerfen


def main():
    strat = get_strategy("sk_confluence")()
    live_ts = pd.Timestamp(LIVE_START, tz="UTC")
    closed, open_pos, current = [], [], []

    for sym in WATCHLIST:
        try:
            df = fetch_recent(sym, TF)
        except Exception as e:
            print(f"{sym}: fetch ERR {str(e)[:50]}"); continue
        sig = strat.signals(df, PARAMS)
        trades = simulate_from_signals(df, sig, be_at=None)
        last_ts, px = df.index[-1], float(df["close"].iloc[-1])
        for t in trades.itertuples():
            if pd.Timestamp(t.entry_time) < live_ts:
                continue
            rec = {"symbol": sym, "entry_time": t.entry_time, "exit_time": t.exit_time,
                   "side": t.side, "entry_px": t.entry_px, "stop_px": t.stop_px,
                   "target_px": t.target_px, "trade_ret": t.trade_ret,
                   "r_multiple": t.r_multiple, "exit_reason": t.exit_reason,
                   "risk_frac": t.risk_frac}
            if t.exit_reason == "eod" and pd.Timestamp(t.exit_time) == last_ts:
                open_pos.append({**rec, "now_px": px})
            else:
                closed.append(rec)
        # frisches Entry-Signal auf dem letzten abgeschlossenen Bar?
        le = bool(sig.entries.fillna(False).iloc[-1])
        se = bool(sig.short_entries.fillna(False).iloc[-1]) if sig.short_entries is not None else False
        sig_info = None
        if le or se:
            side = "Long" if le else "Short"
            sfrac = float(sig.sl_stop.iloc[-1]) if not pd.isna(sig.sl_stop.iloc[-1]) else 0.0
            tfrac = float(sig.tp_stop.iloc[-1]) if not pd.isna(sig.tp_stop.iloc[-1]) else 0.0
            stop = px * (1 - sfrac) if side == "Long" else px * (1 + sfrac)
            target = px * (1 + tfrac) if side == "Long" else px * (1 - tfrac)
            posf = min(RISK / max(sfrac, 1e-4), LEV)
            sig_info = {"side": side, "entry": px, "stop": stop, "target": target,
                        "pos_usd": posf * ACCOUNT, "units": posf * ACCOUNT / px,
                        "sfrac": sfrac}
        current.append({"symbol": sym, "px": px, "last_ts": last_ts, "sig": sig_info})

    # Paper-Equity: 0,25% Risiko + Daily-Stop + DD-Wächter
    equity, peak, cur_d, dstart, blocked, halted, maxdd = ACCOUNT, ACCOUNT, None, ACCOUNT, False, False, 0.0
    for t in sorted(closed, key=lambda x: x["exit_time"]):
        d = pd.Timestamp(t["exit_time"]).date()
        if d != cur_d:
            cur_d, dstart, blocked = d, equity, False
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
        pd.DataFrame(closed).to_csv(LEDGER, index=False)
    ret = equity / ACCOUNT - 1
    wins = sum(1 for t in closed if t["trade_ret"] > 0)

    now = pd.Timestamp.now(tz="UTC")
    L = ["# Forward-Paper — Live-Status (sk_confluence)", ""]
    L.append(f"_Stand {now:%Y-%m-%d %H:%M UTC} · Go-Live {LIVE_START} · {TF} · Konto "
             f"{ACCOUNT:,.0f}$ · 0,25% Risiko · DD-Wächter −4% · Majors · fixiert._")
    L.append("")
    L.append("## Paper-Konto")
    L.append("")
    L.append(f"- **Equity: {equity:,.0f}$ ({ret:+.2%})** · Max-DD {maxdd:.1%}"
             + (" · ⚠️ DD-WÄCHTER AKTIV (keine neuen Trades bis Erholung)" if halted else ""))
    L.append(f"- Geschlossene Trades: {len(closed)} ({wins} grün) · Offene: {len(open_pos)}")
    L.append(f"- Funded-Ziel +5%: {ret/0.05:.0%} des Wegs · 6%-DD: "
             f"{'❌ GERISSEN' if maxdd<=-MAXDD else 'OK'}")
    L.append("")
    L.append("## Offene Positionen")
    L.append("")
    if open_pos:
        L.append("| Coin | Seite | Entry | Stop | Ziel | akt. | unreal. |")
        L.append("|---|---|---|---|---|---|---|")
        for p in open_pos:
            u = (p["now_px"]/p["entry_px"]-1) if p["side"] == "Long" else (p["entry_px"]/p["now_px"]-1)
            L.append(f"| {p['symbol']} | {p['side']} | {p['entry_px']:,.4f} | {p['stop_px']:,.4f} | "
                     f"{p['target_px']:,.4f} | {p['now_px']:,.4f} | {u:+.1%} |")
    else:
        L.append("_Keine offenen Positionen._")
    L.append("")
    L.append("## 🔔 Heutige Signale (handelbar)")
    L.append("")
    active = [c for c in current if c["sig"]]
    if active:
        L.append("| Coin | Seite | Entry | Stop-Loss | Ziel (3:1) | Größe | Einheiten |")
        L.append("|---|---|---|---|---|---|---|")
        for c in active:
            s = c["sig"]
            L.append(f"| {c['symbol']} | **{s['side']}** | {s['entry']:,.4f} | "
                     f"{s['stop']:,.4f} | {s['target']:,.4f} | {s['pos_usd']:,.0f}$ | "
                     f"{s['units']:,.4f} |")
    else:
        L.append("_Kein frisches Setup auf dem letzten 4h-Bar — abwarten._")
    L.append("")
    L.append("## Marktlage je Coin")
    L.append("")
    L.append("| Coin | Kurs | letztes Bar |")
    L.append("|---|---|---|")
    for c in current:
        L.append(f"| {c['symbol']} | {c['px']:,.4f} | {c['last_ts']:%Y-%m-%d %H:%M} |")
    L.append("")
    L.append("_Signal = frischer Score≥2-Entry auf dem letzten abgeschlossenen 4h-Bar. "
             "Größe = 0,25%-Risiko / Stop-Distanz. Ledger: `docs/forward_ledger.csv`._")
    STATUS.write_text("\n".join(L), encoding="utf-8")

    # --- Maschinen-lesbare Ausgabe für Hermes (JSON + saubere stdout-Zeilen) ---
    sig_list = [{"symbol": c["symbol"], "side": c["sig"]["side"],
                 "entry": round(c["sig"]["entry"], 6), "stop": round(c["sig"]["stop"], 6),
                 "target": round(c["sig"]["target"], 6),
                 "size_usd": round(c["sig"]["pos_usd"], 2),
                 "units": round(c["sig"]["units"], 6), "rr": "3:1"} for c in active]
    payload = {"time": now.isoformat(), "tf": TF, "account": ACCOUNT,
               "equity": round(equity, 2), "return_pct": round(ret * 100, 2),
               "max_dd_pct": round(maxdd * 100, 2), "guard_active": halted,
               "target_progress_pct": round(ret / TARGET * 100, 1),
               "open_positions": len(open_pos), "closed_trades": len(closed),
               "signals": sig_list}
    SIGNALS_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print(f"EQUITY {equity:,.0f} ({ret:+.2%}) DD {maxdd:.1%} closed={len(closed)} "
          f"open={len(open_pos)}" + (" HALT" if halted else ""))
    for s in sig_list:
        print(f"SIGNAL {s['symbol']} {s['side'].upper()} entry={s['entry']} "
              f"SL={s['stop']} TP={s['target']} size={s['size_usd']}$ ({s['units']} units)")
    if not sig_list:
        print("SIGNAL none")


if __name__ == "__main__":
    main()
