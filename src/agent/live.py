"""Live-Entscheidungs-Engine — der Agent liest den aktuellen Marktzustand und
gibt regelbasierte Entscheidungen aus (Funded-Account-Rahmen).

Für jeden eingefrorenen Kandidaten:
- aktueller Regime-Zustand (Weekly-EMA, Daily-EMA, 200-Tage-Linie)
- offene Position (rekonstruiert), Trailing-Stop-Level, unrealisierter P&L
- heutige Aktion: ENTER / HOLD / FLAT
- Positionsgröße nach Funded-Regeln: max 1% Risiko pro Trade, SL-Pflicht

WICHTIG (Methodik): Die Engine liest aktuelle Kurse (die im Holdout-Zeitraum
liegen), wertet aber KEINE Performance darüber aus — nur Zustandsrekonstruktion
für den operativen Betrieb. Jeder Lauf wird im Audit-Log vermerkt.

    python -m src.agent.live
"""
import time
from datetime import datetime, timezone

import pandas as pd
import requests
import vectorbt as vbt

from src.backtest.engine import FREQ
from src.backtest.walkforward import walk_forward
from src.config import ROOT, load_config
from src.data.fetch import BINANCE_URL, COLUMNS, TF_MS
from src.data.splits import get_segment
from src.logdb import runlog
from src.strategies.indicators import atr as atr_ind
from src.strategies.indicators import mtf_ema
from src.strategies.registry import get_strategy

DOC = ROOT / "docs" / "LIVE_STATUS.md"
ACCOUNT = 5000.0
RISK_PCT = 0.01          # max 1% Risiko pro Trade (Pflicht)
DAILY_LOSS = 0.04        # Breakout: 4% Daily-Loss-Limit

# Eingefrorene Kandidaten für den Live-Betrieb
CANDIDATES = [
    ("pa_trend_pocket", "BTCUSDT", "8h"),
    ("pa_tp_bear_slope", "BTCUSDT", "8h"),
    ("pa_tp_bear_slope", "SOLUSDT", "8h"),
]


def fetch_recent(symbol: str, timeframe: str, days: int = 500) -> pd.DataFrame:
    """Aktuelle Kurse direkt von Binance — bewusst OHNE Cache (der Research-Cache
    unter data/cache bleibt unangetastet). Letzte (unfertige) Kerze wird verworfen."""
    end_ms = int(pd.Timestamp.now(tz="UTC").timestamp() * 1000)
    cursor = end_ms - days * 86_400_000
    rows = []
    while cursor < end_ms:
        r = requests.get(BINANCE_URL, params={
            "symbol": symbol, "interval": timeframe,
            "startTime": cursor, "limit": 1000}, timeout=30)
        r.raise_for_status()
        batch = r.json()
        if not batch:
            break
        rows.extend(batch)
        cursor = batch[-1][0] + TF_MS[timeframe]
        time.sleep(0.1)
    df = pd.DataFrame(rows, columns=COLUMNS)
    df = df[["open_time", "open", "high", "low", "close", "volume"]].astype(float)
    df["open_time"] = pd.to_datetime(df["open_time"], unit="ms", utc=True)
    df = df.set_index("open_time").sort_index()
    df = df[~df.index.duplicated(keep="first")]
    return df.iloc[:-1]  # unfertige Kerze raus — nur geschlossene Bars zählen


def frozen_params(strat_name: str, symbol: str, tf: str, cfg) -> dict:
    """Selektierte Parameter aus dem Train-Walk-Forward (kein Live-Tuning)."""
    from src.data.fetch import fetch_ohlcv
    df = fetch_ohlcv(symbol, tf, start=cfg["data_start"])
    train = get_segment(df, "train", cfg["splits"]["train"], cfg["splits"]["validation"])
    wfo = walk_forward(train, get_strategy(strat_name)(), tf,
                       cfg["walk_forward"]["train_days"], cfg["walk_forward"]["test_days"],
                       cfg["costs"]["fees"], cfg["costs"]["slippage"])
    return wfo.selected_params


def live_state(strat_name: str, symbol: str, tf: str, params: dict, cfg) -> dict:
    df = fetch_recent(symbol, tf)
    strat = get_strategy(strat_name)()
    sig = strat.signals(df, params)

    a = atr_ind(df, int(params.get("atr_window", 14)))
    sl_frac = float(params.get("sl_atr", 3.0)) * a / df["close"]

    kwargs = {}
    if sig.short_entries is not None:
        kwargs["short_entries"] = sig.short_entries.fillna(False)
        kwargs["short_exits"] = sig.short_exits.fillna(False)
    pf = vbt.Portfolio.from_signals(
        close=df["close"], entries=sig.entries.fillna(False),
        exits=sig.exits.fillna(False), fees=cfg["costs"]["fees"],
        slippage=cfg["costs"]["slippage"], init_cash=10_000, freq=FREQ[tf],
        sl_stop=sl_frac.to_numpy(), sl_trail=True, **kwargs)

    rec = pf.trades.records_readable
    open_tr = rec[rec["Status"] == "Open"] if "Status" in rec.columns else rec.iloc[0:0]

    last = df.index[-1]
    price = float(df["close"].iloc[-1])
    wema = float(mtf_ema(df, "W", int(params.get("weekly_span", 20))).iloc[-1])
    dema = float(mtf_ema(df, "D", int(params.get("daily_span", 20))).iloc[-1])
    daily_close = df["close"].resample("D").last()
    sma200 = float(daily_close.rolling(200).mean().iloc[-1])

    position = None
    if len(open_tr):
        t = open_tr.iloc[-1]
        entry_ts = pd.Timestamp(t["Entry Timestamp"])
        entry_px = float(t["Avg Entry Price"])
        side = str(t["Direction"])
        frac = float(sl_frac.loc[:entry_ts].iloc[-1])
        since = df["close"].loc[entry_ts:]
        if side == "Long":
            stop = float(since.max()) * (1 - frac)
            upnl = price / entry_px - 1
        else:
            stop = float(since.min()) * (1 + frac)
            upnl = entry_px / price - 1
        position = {"side": side, "entry_ts": entry_ts, "entry_px": entry_px,
                    "stop": stop, "upnl": upnl}

    if position:
        action = f"HOLD {position['side'].upper()}"
    elif bool(sig.entries.fillna(False).iloc[-1]):
        action = "ENTER LONG"
    elif sig.short_entries is not None and bool(sig.short_entries.fillna(False).iloc[-1]):
        action = "ENTER SHORT"
    else:
        action = "FLAT (warten)"

    # Sizing nach Funded-Regeln: 1% Risiko / Stop-Distanz
    stop_frac_now = float(sl_frac.iloc[-1])
    pos_usd = (ACCOUNT * RISK_PCT) / stop_frac_now if stop_frac_now > 0 else 0.0

    return {"last": last, "price": price, "wema": wema, "dema": dema,
            "sma200": sma200, "position": position, "action": action,
            "stop_frac": stop_frac_now, "pos_usd": pos_usd, "params": params}


def main():
    cfg = load_config()
    now = datetime.now(timezone.utc)

    conn = runlog.connect()
    runlog.log_holdout_access(conn, None,
        "Live-Engine: Zustandsrekonstruktion über aktuelle Kurse (liegen im "
        "Holdout-Zeitraum). KEINE Performance-Auswertung, nur operativer Zustand.")
    conn.close()

    L = []
    L.append("# Live-Status — regelbasierte Entscheidungen des Agenten")
    L.append("")
    L.append(f"_Stand: {now.strftime('%Y-%m-%d %H:%M UTC')} · Konto {ACCOUNT:,.0f} USD · "
             f"max {RISK_PCT:.0%} Risiko/Trade (SL-Pflicht) · Daily-Loss-Limit {DAILY_LOSS:.0%} "
             f"(= max. 4 Stop-Outs pro Tag, dann Handelsstopp)._")
    L.append("")

    for strat_name, symbol, tf in CANDIDATES:
        params = frozen_params(strat_name, symbol, tf, cfg)
        s = live_state(strat_name, symbol, tf, params, cfg)
        print(f"{strat_name} {symbol} {tf}: {s['action']} @ {s['price']:,.0f}")

        L.append(f"## {symbol} {tf} — `{strat_name}`")
        L.append("")
        L.append(f"**Aktion: {s['action']}**")
        L.append("")
        L.append("| | |")
        L.append("|---|---|")
        L.append(f"| Letzte geschlossene Kerze | {s['last']} |")
        L.append(f"| Kurs | {s['price']:,.2f} |")
        L.append(f"| Weekly-EMA / Daily-EMA / 200d-Linie | {s['wema']:,.0f} / "
                 f"{s['dema']:,.0f} / {s['sma200']:,.0f} |")
        if s["position"]:
            p = s["position"]
            L.append(f"| Offene Position | {p['side']} seit {p['entry_ts'].date()} "
                     f"@ {p['entry_px']:,.2f} |")
            L.append(f"| **Trailing-Stop (verbindlich)** | **{p['stop']:,.2f}** |")
            L.append(f"| Unrealisiert | {p['upnl']:+.1%} |")
        else:
            L.append("| Offene Position | keine |")
        L.append(f"| Sizing bei neuem Entry | {s['pos_usd']:,.0f} USD "
                 f"({s['pos_usd'] / ACCOUNT:.0%} des Kontos) bei Stop-Distanz "
                 f"{s['stop_frac']:.1%} → Risiko {ACCOUNT * RISK_PCT:,.0f} USD |")
        L.append(f"| Parameter (eingefroren aus Train-WFO) | `{s['params']}` |")
        L.append("")

    L.append("---")
    L.append("_Regeln: Entry nur mit Stop (ATR-Trailing). Position = 1%-Risiko / "
             "Stop-Distanz. Kein Entry, wenn Tagesverlust bereits −4 % erreicht hat. "
             "Methodik-Hinweis: Dieser Report wertet keine Holdout-Performance aus; "
             "jeder Lauf wird in `holdout_access` auditiert._")
    DOC.write_text("\n".join(L), encoding="utf-8")
    print("geschrieben:", DOC)


if __name__ == "__main__":
    main()
