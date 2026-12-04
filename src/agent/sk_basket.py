"""SK-Basket — die sichere SK-Strategie gleichzeitig über viele Coins.

Löst den Frequenz-Konflikt: jeder Coin liefert 0,3–0,7 Trades/Woche, aber der
Korb bündelt sie zu 3–7/Woche — bei tight-risk pro Trade. Mit dem klassischen
SK-Trade-Management (BE bei 2R, 25% bei 3R, Rest an 161,8%/200%).

Vergleicht SK klassik vs. SK+MTF-Momentum. Feste SK-Doktrin-Parameter (kein
Fitting). 0,5% Risiko/Trade. 3 NEUE, unberührte Assets.

    python -m src.agent.sk_basket
"""
import pandas as pd

from src.agent.holdout import funded_challenge
from src.backtest.sk_manage import simulate
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv

DOC = ROOT / "docs" / "SK_BASKET.md"
RISK = 0.005
MAX_LEV = 2.0
TF = "1h"
WINDOW_DAYS = 150
BASKET = ["DOTUSDT", "ATOMUSDT", "NEARUSDT"]     # neu, nie getestet
MODES = [("SK klassik", False), ("SK + MTF-Momentum", True)]


def _basket_ledger(cfg, momentum):
    frames = []
    per_asset = {}
    for sym in BASKET:
        df = fetch_ohlcv(sym, TF, start=cfg["data_start"])
        start = df.index[-1] - pd.Timedelta(days=WINDOW_DAYS)
        tr = simulate(df, momentum=momentum)
        tr = tr[tr["entry_time"] >= start].copy()
        tr["symbol"] = sym
        per_asset[sym] = tr
        frames.append(tr)
    allt = pd.concat(frames).sort_values("exit_time").reset_index(drop=True)
    # 0,5%-Risiko-Sizing auf eine gemeinsame Equity-Kurve
    equity, peak, rows = 1.0, 1.0, []
    for t in allt.itertuples():
        pos_frac = min(RISK / max(t.risk_frac, 1e-4), MAX_LEV)
        impact = pos_frac * t.trade_ret
        equity *= (1 + impact)
        peak = max(peak, equity)
        rows.append({"exit_time": t.exit_time, "symbol": t.symbol, "side": t.side,
                     "r_multiple": t.r_multiple, "acct_impact": impact,
                     "equity_usd": equity * 5000, "dd": equity / peak - 1})
    return pd.DataFrame(rows), per_asset, allt


def main():
    cfg = load_config()
    L = ["# SK-Basket — sichere SK-Strategie über viele Coins", ""]
    L.append(f"_{len(BASKET)} neue unberührte Assets ({', '.join(s[:-4] for s in BASKET)}), "
             f"{TF}, letzte {WINDOW_DAYS} Tage. {RISK:.1%} Risiko/Trade, max {MAX_LEV:.0f}:1. "
             f"SK-Management: BE bei 2R, 25% bei 3R, Rest an 161,8%/200%. Feste "
             f"SK-Doktrin-Parameter (kein Fitting)._")
    L.append("")

    for label, momentum in MODES:
        led, per_asset, allt = _basket_ledger(cfg, momentum)
        L.append(f"## {label}")
        L.append("")
        if led.empty:
            L.append("_Keine Trades im Fenster._")
            L.append("")
            continue
        total = led["equity_usd"].iloc[-1] / 5000 - 1
        maxdd = led["dd"].min()
        n = len(led)
        wins = (led["acct_impact"] > 0).sum()
        freq = n / WINDOW_DAYS * 7
        ch = funded_challenge(led.assign(exit_time=pd.to_datetime(led["exit_time"])))
        per_month = total / WINDOW_DAYS * 30
        L.append(f"- **Trades: {n}** ({wins} grün) · **{freq:.1f}/Woche** (aggregiert über {len(BASKET)} Coins)")
        L.append(f"- **Rendite: {total:+.1%}** ({per_month:+.1%}/Monat) · Max-DD: **{maxdd:.1%}** "
                 f"({'✅ im 6%-Limit' if maxdd > -0.06 else '❌ >6%'})")
        L.append(f"- Funded-Challenge: **{ch['outcome']}** ({ch['reason']})")
        L.append("")
        L.append("| Asset | Trades | grün | Ø R:R | Rendite-Beitrag |")
        L.append("|---|---|---|---|---|")
        for sym, tr in per_asset.items():
            if tr.empty:
                L.append(f"| {sym} | 0 | — | — | — |")
                continue
            contrib = led[led["symbol"] == sym]["acct_impact"].sum()
            L.append(f"| {sym} | {len(tr)} | {(tr['trade_ret']>0).sum()} | "
                     f"{tr['r_multiple'].mean():+.2f}R | {contrib:+.1%} |")
        L.append("")
        print(f"{label}: {n} Trades ({freq:.1f}/Wo), {total:+.1%} ({per_month:+.1%}/Mo), "
              f"DD {maxdd:.1%}, {ch['outcome']}")

    L.append("_Ein Fenster über 3 Coins = Indikation. Der Basket-Ansatz löst die Frequenz "
             "ohne Einzeltrade-Risiko zu erhöhen. Finaler Test bleibt Forward-Paper._")
    DOC.write_text("\n".join(L), encoding="utf-8")
    print("geschrieben:", DOC)


if __name__ == "__main__":
    main()
