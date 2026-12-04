"""Watchlist-Test der FIXIERTEN Strategie über die großen Coins, 90 Tage.

FIXIERTE STRATEGIE (kein Tuning mehr):
- SK-Sequenz + MTF-Momentum-Filter (Entry erst bei Resumption über Fast-EMA)
- Feste SK-Doktrin-Parameter: swing 8, Weekly-EMA 20, Golden Pocket 50–66,7%,
  Fast-EMA 10 — KEIN Fitting auf irgendein Asset.
- SK-Trade-Management: Stop unter Punkt 0, BE bei 2R, 25% bei 3R, Rest an
  161,8% und 200% Extension, Bias-Exit als Sicherheitsnetz.
- Risiko: 0,5% pro Trade. Leverage: BTC/ETH 5:1, Alts 2:1 (Breakout).

    python -m src.agent.watchlist
"""
import pandas as pd

from src.agent.holdout import funded_challenge
from src.backtest.sk_manage import simulate
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv

DOC = ROOT / "docs" / "WATCHLIST_90D.md"
RISK = 0.005
TF = "1h"
WINDOW_DAYS = 90
ACCOUNT = 5000.0
WATCHLIST = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
             "DOGEUSDT", "AVAXUSDT", "LINKUSDT", "DOTUSDT", "LTCUSDT", "ATOMUSDT"]


def _max_lev(sym):
    return 5.0 if sym in ("BTCUSDT", "ETHUSDT") else 2.0


def main():
    cfg = load_config()
    frames, per_asset = [], {}
    for sym in WATCHLIST:
        df = fetch_ohlcv(sym, TF, start=cfg["data_start"])
        start = df.index[-1] - pd.Timedelta(days=WINDOW_DAYS)
        tr = simulate(df, momentum=True)          # fixierte Doktrin-Params
        tr = tr[tr["entry_time"] >= start].copy()
        tr["symbol"] = sym
        tr["max_lev"] = _max_lev(sym)
        per_asset[sym] = tr
        frames.append(tr)

    allt = pd.concat(frames).sort_values("exit_time").reset_index(drop=True)
    equity, peak, rows = 1.0, 1.0, []
    for t in allt.itertuples():
        pos_frac = min(RISK / max(t.risk_frac, 1e-4), t.max_lev)
        impact = pos_frac * t.trade_ret
        equity *= (1 + impact)
        peak = max(peak, equity)
        rows.append({"exit_time": t.exit_time, "symbol": t.symbol, "side": t.side,
                     "r_multiple": t.r_multiple, "acct_impact": impact,
                     "equity_usd": equity * ACCOUNT, "dd": equity / peak - 1})
    led = pd.DataFrame(rows)

    total = led["equity_usd"].iloc[-1] / ACCOUNT - 1
    maxdd = led["dd"].min()
    n = len(led)
    wins = int((led["acct_impact"] > 0).sum())
    freq = n / WINDOW_DAYS * 7
    per_month = total / WINDOW_DAYS * 30
    ch = funded_challenge(led.assign(exit_time=pd.to_datetime(led["exit_time"])))
    led.to_csv(ROOT / "docs" / "watchlist_90d_trades.csv", index=False)

    L = ["# Watchlist-Test (90 Tage) — FIXIERTE Strategie SK+MTF", ""]
    L.append(f"_{len(WATCHLIST)} große Coins, {TF}, letzte {WINDOW_DAYS} Tage. "
             f"{RISK:.1%} Risiko/Trade, SK-Management (BE 2R, 25% @ 3R, Rest 161,8%/200%). "
             f"Feste Parameter, kein Fitting. Konto {ACCOUNT:,.0f}$._")
    L.append("")
    L.append("## Gesamtergebnis")
    L.append("")
    L.append(f"- **Trades: {n}** ({wins} grün, {n - wins} rot) · **{freq:.1f}/Woche** aggregiert")
    L.append(f"- **Rendite: {total:+.1%}** ({per_month:+.1%}/Monat) · Endkapital "
             f"{led['equity_usd'].iloc[-1]:,.0f}$")
    L.append(f"- **Max-Drawdown: {maxdd:.1%}** ({'✅ im 6%-Limit' if maxdd > -0.06 else '❌ >6%'})")
    L.append(f"- **Funded-Challenge (5% Target): {ch['outcome']}** ({ch['reason']})")
    L.append(f"- Trefferquote {wins / n:.0%} · Ø R:R {led['r_multiple'].mean():+.2f}R")
    L.append("")
    L.append("## Beitrag je Coin")
    L.append("")
    L.append("| Coin | Trades | grün | Ø R:R | Rendite-Beitrag |")
    L.append("|---|---|---|---|---|")
    for sym in WATCHLIST:
        tr = per_asset[sym]
        contrib = led[led["symbol"] == sym]["acct_impact"].sum()
        if tr.empty:
            L.append(f"| {sym} | 0 | — | — | — |")
            continue
        L.append(f"| {sym} | {len(tr)} | {(tr['trade_ret'] > 0).sum()} | "
                 f"{tr['r_multiple'].mean():+.2f}R | {contrib:+.1%} |")
    L.append("")
    L.append("_Volles Ledger: `docs/watchlist_90d_trades.csv`. Feste, ungefittete Strategie "
             "über eine breite Watchlist = die belastbarste Backtest-Aussage bisher. Finaler "
             "Beweis bleibt Forward-Paper._")
    DOC.write_text("\n".join(L), encoding="utf-8")
    print(f"GESAMT: {n} Trades ({freq:.1f}/Wo), {total:+.1%} ({per_month:+.1%}/Mo), "
          f"DD {maxdd:.1%}, {ch['outcome']}")
    print("geschrieben:", DOC)


if __name__ == "__main__":
    main()
