"""HOLDOUT-TEST — der einmalige, finale Beweis auf komplett ungesehenen Daten.

Öffnet den gesperrten Holdout GENAU EINMAL für vorab eingefrorene Kandidaten
(Strategie + exakte Parameter aus dem Train-Walk-Forward, kein Re-Tuning).
Erzeugt für jeden Trade eine vollständige Dokumentation im Funded-Modell:
Entry, Size, Stop-Loss-Level, R:R, Rendite, Konto-Impact, laufende Equity.

Regeln (Breakout 5k Step 1): 5% Target, 6% Max-DD, 4% Daily-Loss.
Sizing: max 1% Risiko pro Trade, SL-Pflicht (ATR-Trailing).

    python -m src.agent.holdout
"""
import numpy as np
import pandas as pd

from src.backtest.engine import run_backtest
from src.backtest.walkforward import walk_forward
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.data.splits import get_segment, split_bounds
from src.logdb import runlog
from src.strategies.indicators import atr as atr_ind
from src.strategies.registry import get_strategy

DOC = ROOT / "docs" / "HOLDOUT_RESULT.md"
ACCOUNT = 5000.0
RISK_PCT = 0.01
RULES = {"profit_target": 0.05, "max_dd": 0.06, "daily_loss": 0.04}

# EINGEFRORENE Kandidaten (vor Holdout-Öffnung festgelegt). max_lev = Breakout-Limit.
FROZEN = [
    ("pa_trend_pocket", "BTCUSDT", "8h", "PRIMÄR — long-only, sauber validiert", 5.0),
    ("pa_tp_bear_slope", "BTCUSDT", "8h", "SEKUNDÄR — long+short (Validation kontaminiert)", 5.0),
]


def build_ledger(df_full, holdout_start, strat, params, tf, cfg, max_lev, risk_pct=RISK_PCT):
    """Vollständiges Trade-Ledger im Fixed-Risk-Funded-Modell (Standard 1%).

    Stop-Distanz je Trade: strukturell aus den Signals (sig.sl_stop) falls
    vorhanden (z.B. SK), sonst ATR-basiert. So stimmt Sizing/R:R für beide Typen.
    """
    bt = run_backtest(df_full, strat, params, tf, cfg["costs"]["fees"], cfg["costs"]["slippage"])
    tr = bt["trades"].copy()
    tr["entry_time"] = pd.to_datetime(tr["entry_time"])
    tr["exit_time"] = pd.to_datetime(tr["exit_time"])
    tr = tr[tr["entry_time"] >= holdout_start].reset_index(drop=True)

    sig = strat.signals(df_full, params)
    struct_sl = sig.sl_stop if sig.sl_stop is not None else None
    a = atr_ind(df_full, int(params.get("atr_window", 14)))
    sl_mult = float(params.get("sl_atr", 3.0))

    rows = []
    equity = 1.0
    peak = 1.0
    for t in tr.itertuples():
        if struct_sl is not None:
            stop_frac = float(struct_sl.loc[:t.entry_time].iloc[-1])
        else:
            stop_frac = float((sl_mult * a).loc[:t.entry_time].iloc[-1] / t.entry_price)
        stop_frac = max(stop_frac, 1e-4)
        if t.side == "Long":
            stop_px = t.entry_price * (1 - stop_frac)
        else:
            stop_px = t.entry_price * (1 + stop_frac)
        pos_frac = min(risk_pct / stop_frac, max_lev)   # Positionsgröße (Anteil Konto)
        trade_ret = float(t._6)                          # Preis-Rendite des Trades
        r_multiple = trade_ret / stop_frac               # realisiertes R:R
        acct_impact = pos_frac * trade_ret               # Konto-Impact
        equity *= (1 + acct_impact)
        peak = max(peak, equity)
        rows.append({
            "entry_time": t.entry_time, "exit_time": t.exit_time, "side": t.side,
            "entry_px": t.entry_price, "stop_px": stop_px, "stop_frac": stop_frac,
            "exit_px": t.exit_price, "pos_frac": pos_frac, "pos_usd": pos_frac * ACCOUNT,
            "trade_ret": trade_ret, "r_multiple": r_multiple,
            "acct_impact": acct_impact, "equity_usd": equity * ACCOUNT,
            "dd": equity / peak - 1,
        })
    return pd.DataFrame(rows)


def funded_challenge(ledger):
    """Step-1-Simulation: Target vor Verstoß? Daily-Loss aus Tages-Summen."""
    if ledger.empty:
        return {"outcome": "KEINE TRADES", "reason": "—", "final": 0.0}
    daily = ledger.groupby(ledger["exit_time"].dt.date)["acct_impact"].sum()
    equity, peak = 1.0, 1.0
    for day, day_ret in daily.items():
        if day_ret <= -RULES["daily_loss"]:
            return {"outcome": "FAIL", "reason": f"Daily-Loss {day_ret:.2%} am {day}",
                    "final": equity - 1}
        equity *= (1 + day_ret)
        if equity / peak - 1 <= -RULES["max_dd"]:
            return {"outcome": "FAIL", "reason": f"Max-DD {equity/peak-1:.2%} am {day}",
                    "final": equity - 1}
        peak = max(peak, equity)
        if equity - 1 >= RULES["profit_target"]:
            return {"outcome": "PASS", "reason": f"Target {RULES['profit_target']:.0%} am {day}",
                    "final": equity - 1}
    return {"outcome": "OFFEN", "reason": "Zeitraum endete vor Target/Verstoß",
            "final": equity - 1}


def summarize(ledger):
    if ledger.empty:
        return {}
    r = ledger["acct_impact"]
    wins = r[r > 0]
    losses = r[r <= 0]
    return {
        "n": len(ledger), "wins": len(wins), "losses": len(losses),
        "wr": len(wins) / len(ledger),
        "avg_R": ledger["r_multiple"].mean(),
        "total": ledger["equity_usd"].iloc[-1] / ACCOUNT - 1,
        "max_dd": ledger["dd"].min(),
        "avg_win": wins.mean() if len(wins) else 0,
        "avg_loss": losses.mean() if len(losses) else 0,
        "longs": int((ledger["side"] == "Long").sum()),
        "shorts": int((ledger["side"] == "Short").sum()),
    }


def main():
    cfg = load_config()
    df_by = {}

    conn = runlog.connect()
    runlog.log_holdout_access(conn, None,
        "FINALER Holdout-Test. Eingefrorene Kandidaten: "
        + "; ".join(f"{n} {s} {tf}" for n, s, tf, _, _ in FROZEN)
        + ". Parameter aus Train-WFO, kein Re-Tuning.")
    conn.close()

    L = []
    L.append("# HOLDOUT-TEST — finaler Beweis auf ungesehenen Daten")
    L.append("")
    L.append("> ⚠️ Der Holdout wurde hiermit EINMALIG geöffnet (auditiert in "
             "`holdout_access`). Diese Kandidaten werden danach nicht mehr getunt — "
             "das Ergebnis steht, egal wie es ausfällt.")
    L.append("")

    results = []
    for strat_name, symbol, tf, note, max_lev in FROZEN:
        df = fetch_ohlcv(symbol, tf, start=cfg["data_start"])
        df_by[symbol] = df
        bounds = split_bounds(df, cfg["splits"]["train"], cfg["splits"]["validation"])
        holdout_start = bounds["holdout"][0]
        # Frozen params aus Train (kein Holdout-Leak)
        train = get_segment(df, "train", cfg["splits"]["train"], cfg["splits"]["validation"])
        params = walk_forward(train, get_strategy(strat_name)(), tf,
                              cfg["walk_forward"]["train_days"], cfg["walk_forward"]["test_days"],
                              cfg["costs"]["fees"], cfg["costs"]["slippage"]).selected_params
        # Holdout MIT Warmup öffnen (allow_holdout), Ledger nur ab holdout_start
        df_h = get_segment(df, "holdout", cfg["splits"]["train"], cfg["splits"]["validation"],
                           allow_holdout=True, warmup_days=260)
        ledger = build_ledger(df_h, holdout_start, get_strategy(strat_name)(), params,
                              tf, cfg, max_lev)
        ledger.to_csv(ROOT / "docs" / f"holdout_trades_{strat_name}_{symbol}_{tf}.csv", index=False)
        summ = summarize(ledger)
        chall = funded_challenge(ledger)
        results.append((strat_name, symbol, tf, note, params, ledger, summ, chall,
                        holdout_start, bounds["holdout"][1]))
        print(f"{strat_name} {symbol} {tf}: {summ.get('n',0)} Trades, "
              f"Rendite {summ.get('total',0):+.1%}, MaxDD {summ.get('max_dd',0):.1%} "
              f"-> Challenge {chall['outcome']}")

    L.append("## Basis dieses Tests")
    L.append("")
    hs = results[0][8]
    he = results[0][9]
    L.append(f"- **Datenfenster:** {hs.date()} → {he.date()} (komplett ungesehen, "
             f"weder Train noch Validation)")
    L.append(f"- **Konto:** {ACCOUNT:,.0f} USD · **Risiko/Trade:** {RISK_PCT:.0%} (SL-Pflicht) · "
             f"**Regeln:** Target {RULES['profit_target']:.0%}, Max-DD {RULES['max_dd']:.0%}, "
             f"Daily-Loss {RULES['daily_loss']:.0%}")
    L.append("- **Sizing:** Positionsgröße = 1%-Risiko ÷ Stop-Distanz. Stop = ATR-Trailing. "
             "R:R = realisiertes Vielfaches des 1R-Anfangsrisikos.")
    L.append("")

    L.append("## Zusammenfassung je Kandidat")
    L.append("")
    L.append("| Kandidat | Rolle | Trades (L/S) | Treffer | Ø R:R | Rendite | Max-DD | Funded-Challenge |")
    L.append("|---|---|---|---|---|---|---|---|")
    for sn, sy, tf, note, p, led, s, ch, _, _ in results:
        if not s:
            L.append(f"| `{sn}` {sy} {tf} | {note} | 0 | — | — | — | — | KEINE TRADES |")
            continue
        L.append(f"| `{sn}` {sy} {tf} | {note} | {s['n']} ({s['longs']}/{s['shorts']}) | "
                 f"{s['wr']:.0%} | {s['avg_R']:+.2f} | {s['total']:+.1%} | {s['max_dd']:.1%} | "
                 f"**{ch['outcome']}** ({ch['reason']}) |")
    L.append("")

    # Vollständiges Trade-Ledger je Kandidat
    for sn, sy, tf, note, p, led, s, ch, _, _ in results:
        L.append(f"## Trade-Ledger — `{sn}` {sy} {tf}")
        L.append("")
        L.append(f"_Parameter (eingefroren): `{p}`_")
        L.append("")
        if led.empty:
            L.append("_Keine Trades im Holdout-Zeitraum (Regime-Gate blieb geschlossen)._")
            L.append("")
            continue
        L.append("| # | Entry | Seite | Entry-Px | **Stop-Loss** | Stop-Dist | Size | Exit | Exit-Px | Trade-% | R:R | Konto-% | Equity |")
        L.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
        for i, t in enumerate(led.itertuples(), 1):
            L.append(
                f"| {i} | {t.entry_time:%y-%m-%d %H:%M} | {t.side} | {t.entry_px:,.0f} | "
                f"**{t.stop_px:,.0f}** | {t.stop_frac:.1%} | {t.pos_frac:.0%} "
                f"({t.pos_usd:,.0f}$) | {t.exit_time:%y-%m-%d} | {t.exit_px:,.0f} | "
                f"{t.trade_ret:+.1%} | {t.r_multiple:+.1f}R | {t.acct_impact:+.2%} | "
                f"{t.equity_usd:,.0f}$ |")
        L.append("")
        L.append(f"Ø Gewinn {s['avg_win']:+.2%} · Ø Verlust {s['avg_loss']:+.2%} · "
                 f"Endkapital {led['equity_usd'].iloc[-1]:,.0f}$ · Vollständig in "
                 f"`docs/holdout_trades_{sn}_{sy}_{tf}.csv`.")
        L.append("")

    DOC.write_text("\n".join(L), encoding="utf-8")
    print("geschrieben:", DOC)


if __name__ == "__main__":
    main()
