"""smc_final auf Indizes, Forex, Rohstoffen — cross-asset-class Robustheitstest.

Voller Risiko-Stack: 0,25% Risiko, 1x, Tages-Verlust-Stopp -3%, strukturelles
Entry-Stop-Sizing, echtes Portfolio je Asset-Klasse. Strategie UNVERÄNDERT.

Daten via yfinance (1h -> 8h). ~2 Jahre verfügbar -> 4 Fenster wie bei Krypto.

    python -m src.agent.asset_classes
"""
import warnings
warnings.filterwarnings("ignore")

import pandas as pd

from src.agent.holdout import build_ledger
from src.config import ROOT, load_config
from src.data.fetch_yf import fetch_yf
from src.strategies.registry import get_strategy

DOC = ROOT / "docs" / "ASSET_CLASSES.md"
STRAT, TF, RISK, LEV, DAILY = "smc_final", "8h", 0.0025, 1.0, 0.03
PARAMS = {"weekly_span": 20, "swing_lb": 20, "fvg_max_age": 40, "sweep_lb": 20,
          "min_wick_atr": 0.5, "rr": 3.5, "er_trend": 0.4, "er_chop": 0.2}
CLASSES = {
    "Indizes": {"^GSPC": "S&P500", "^NDX": "Nasdaq100", "^GDAXI": "DAX"},
    "Forex": {"EURUSD=X": "EUR/USD", "GBPUSD=X": "GBP/USD", "USDJPY=X": "USD/JPY"},
    "Rohstoffe": {"GC=F": "Gold", "CL=F": "Öl (WTI)", "SI=F": "Silber"},
}
WINDOWS = [("2025-07-05", "2025-10-03", "Jul-Okt 25"),
           ("2025-10-04", "2026-01-04", "Okt-Jan"),
           ("2026-01-05", "2026-04-04", "Jan-Apr 26"),
           ("2026-04-05", "2026-07-03", "Apr-Jul 26")]


def sim_daily(trades, daily_limit=DAILY):
    equity, peak = 1.0, 1.0
    cur_day, day_start, blocked, dds = None, 1.0, False, []
    for t in trades.itertuples():
        d = pd.Timestamp(t.exit_time).date()
        if d != cur_day:
            cur_day, day_start, blocked = d, equity, False
        if blocked:
            continue
        equity *= (1 + t.impact)
        peak = max(peak, equity)
        dds.append(equity / peak - 1)
        if equity <= day_start * (1 - daily_limit):
            blocked = True
    return equity - 1, (min(dds) if dds else 0.0)


def portfolio(tickers, w_start, w_end, cfg):
    strat = get_strategy(STRAT)()
    rows = []
    for tk in tickers:
        try:
            df = fetch_yf(tk, TF)
            if len(df) < 50 or df.index[-1] < pd.Timestamp(w_start, tz="UTC"):
                continue
            led = build_ledger(df.loc[:pd.Timestamp(w_end, tz="UTC")],
                               pd.Timestamp(w_start, tz="UTC"), strat, PARAMS, TF,
                               cfg, LEV, risk_pct=RISK)
            for t in led.itertuples():
                rows.append({"exit_time": t.exit_time, "impact": t.pos_frac * t.trade_ret,
                             "win": t.trade_ret > 0})
        except Exception as e:
            print(f"    {tk}: ERR {str(e)[:60]}")
    if not rows:
        return None
    allt = pd.DataFrame(rows).sort_values("exit_time")
    total, maxdd = sim_daily(allt)
    return {"n": len(allt), "total": total, "maxdd": maxdd,
            "wr": float(allt["win"].mean())}


def main():
    cfg = load_config()
    L = ["# smc_final auf Indizes, Forex, Rohstoffe", ""]
    L.append(f"_Strategie UNVERÄNDERT. Voller Risiko-Stack: {RISK:.2%} Risiko, {LEV:.0f}x, "
             f"Tages-Stopp {DAILY:.0%}. {TF} (aus 1h via yfinance). Echtes Portfolio je Klasse._")
    L.append("")

    summary = []
    for cls, tickers in CLASSES.items():
        L.append(f"## {cls}")
        L.append("")
        L.append(f"_{', '.join(tickers.values())}_")
        L.append("")
        L.append("| Fenster | Trades | Treffer | Portfolio-Rendite | Max-DD | 6%-Limit |")
        L.append("|---|---|---|---|---|---|")
        pos, lim, n_win = 0, 0, 0
        for ws, we, wl in WINDOWS:
            r = portfolio(list(tickers), ws, we, cfg)
            if r is None:
                L.append(f"| {wl} | 0 | — | — | — | — |")
                continue
            n_win += 1
            pos += r["total"] > 0
            lim += r["maxdd"] > -0.06
            ok = "OK" if r["maxdd"] > -0.06 else "UEBER"
            L.append(f"| {wl} | {r['n']} | {r['wr']:.0%} | **{r['total']:+.1%}** | "
                     f"{r['maxdd']:.1%} | {ok} |")
            print(f"{cls} {wl}: {r['total']:+.1%} DD {r['maxdd']:.1%} {ok}")
        L.append("")
        L.append(f"**Bilanz {cls}:** {pos}/{n_win} positiv · {lim}/{n_win} DD im 6%-Limit.")
        L.append("")
        summary.append((cls, pos, lim, n_win))

    L.append("## Gesamtbild")
    L.append("")
    L.append("| Asset-Klasse | positiv | DD im Limit |")
    L.append("|---|---|---|")
    for cls, pos, lim, n in summary:
        L.append(f"| {cls} | {pos}/{n} | {lim}/{n} |")
    L.append("")
    L.append("_Krypto-Vergleich (Majors, gleicher Stack): 4/4 positiv, 2/4 DD im Limit. "
             "Session-basierte Märkte (Indizes) haben Gaps → 8h-Bars weniger sauber; "
             "ehrlich als Indikation zu lesen._")
    DOC.write_text("\n".join(L), encoding="utf-8")
    print("geschrieben:", DOC)


if __name__ == "__main__":
    main()
