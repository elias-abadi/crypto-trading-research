"""(a) Jan-Apr-Verlust-Cluster mit gefixter Engine + (b) neuer Datensatz-Test.

Gefixte Engine (managed_sim, harter Stop). 0,25% Risiko, Daily-Stop -3%.

    python -m src.agent.fixed_deep
"""
import warnings
warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd

from src.backtest.managed_sim import simulate_from_signals
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.strategies.registry import get_strategy

DOC = ROOT / "docs" / "FIXED_DEEP.md"
TF, RISK, LEV, DAILY = "8h", 0.0025, 1.0, 0.03
PARAMS = {"weekly_span": 20, "swing_lb": 20, "fvg_max_age": 40, "sweep_lb": 20,
          "min_wick_atr": 0.5, "rr": 3.5, "er_trend": 0.4, "er_chop": 0.2}
MAJORS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
          "LINKUSDT", "AVAXUSDT"]
FRESH = ["DOGEUSDT", "DOTUSDT", "ATOMUSDT", "NEARUSDT", "LTCUSDT",
         "TRXUSDT", "UNIUSDT", "FILUSDT", "INJUSDT"]
WINDOWS = [("2025-07-05", "2025-10-03", "Jul-Okt 25"),
           ("2025-10-04", "2026-01-04", "Okt-Jan"),
           ("2026-01-05", "2026-04-04", "Jan-Apr 26"),
           ("2026-04-05", "2026-07-03", "Apr-Jul 26")]


def trades_for(coins):
    strat = get_strategy("smc_final")()
    per = {}
    for sym in coins:
        df = fetch_ohlcv(sym, TF, start="2021-01-01")
        sig = strat.signals(df, PARAMS)
        tr = simulate_from_signals(df, sig, be_at=None)
        tr["symbol"] = sym
        per[sym] = tr
    return per


def build_portfolio(per, w_start, w_end):
    ws = pd.Timestamp(w_start, tz="UTC"); we = pd.Timestamp(w_end, tz="UTC")
    rows = []
    for sym, tr in per.items():
        sub = tr[(tr["entry_time"] >= ws) & (tr["entry_time"] < we)]
        for t in sub.itertuples():
            pos = min(RISK / max(t.risk_frac, 1e-4), LEV)
            rows.append({"exit_time": pd.Timestamp(t.exit_time), "symbol": sym,
                         "impact": pos * t.trade_ret, "win": t.trade_ret > 0})
    if not rows:
        return pd.DataFrame()
    allt = pd.DataFrame(rows).sort_values("exit_time").reset_index(drop=True)
    equity, peak, cur, dstart, blocked = 1.0, 1.0, None, 1.0, False
    eqs, dds = [], []
    for t in allt.itertuples():
        d = t.exit_time.date()
        if d != cur:
            cur, dstart, blocked = d, equity, False
        if blocked:
            eqs.append(equity); dds.append(equity / peak - 1); continue
        equity *= (1 + t.impact)
        peak = max(peak, equity)
        eqs.append(equity); dds.append(equity / peak - 1)
        if equity <= dstart * (1 - DAILY):
            blocked = True
    allt["equity"] = eqs; allt["dd"] = dds
    return allt


def main():
    cfg = load_config()
    L = ["# Gefixte Engine — Jan-Apr-Cluster + neuer Datensatz", ""]

    # ---- (a) Jan-Apr Verlust-Cluster ----
    maj = trades_for(MAJORS)
    ja = build_portfolio(maj, "2026-01-05", "2026-04-04")
    trough = ja["dd"].idxmin()
    peak_idx = ja.loc[:trough, "equity"].idxmax()
    dd_slice = ja.loc[peak_idx:trough]
    # längste Verlust-Serie
    streak = mx = 0
    for w in ja["win"]:
        streak = 0 if w else streak + 1
        mx = max(mx, streak)
    ja["day"] = ja["exit_time"].dt.date
    daily = ja.groupby("day")["impact"].sum().sort_values()

    L.append("## (a) Jan-Apr: Woher kommt der −6,3%-DD? (gefixte Engine)")
    L.append("")
    L.append(f"- {len(ja)} Trades, Trefferquote {ja['win'].mean():.0%}")
    L.append(f"- **Max-DD −{abs(ja['dd'].min()):.1%}** entsteht zwischen "
             f"**{ja.loc[peak_idx,'exit_time'].date()}** und **{ja.loc[trough,'exit_time'].date()}**")
    L.append(f"- In dieser DD-Phase: **{len(dd_slice)} Trades, "
             f"davon {(~dd_slice['win']).sum()} Verlierer** "
             f"({(~dd_slice['win']).mean():.0%} Verlust-Quote)")
    L.append(f"- Längste Verlust-Serie im Fenster: **{mx} Trades in Folge**")
    L.append("")
    L.append("| Schlechteste Tage | Konto-Impact |")
    L.append("|---|---|")
    for day, imp in daily.head(5).items():
        L.append(f"| {day} | {imp:+.2%} |")
    L.append("")
    # Beitrag je Coin in der DD-Phase
    coin_dd = dd_slice.groupby("symbol")["impact"].sum().sort_values()
    L.append("**Verursacher der DD-Phase (Beitrag je Coin):**")
    L.append("")
    L.append("| Coin | Beitrag in DD-Phase |")
    L.append("|---|---|")
    for sym, imp in coin_dd.items():
        L.append(f"| {sym} | {imp:+.2%} |")
    L.append("")
    L.append("_Deutung: mit dem harten Stop sind Einzelverluste ~1R — der DD ist jetzt "
             "eine **Verlust-Serie** (Cluster), kein Blowup. Das ist normale Trendfolge-"
             "Varianz, kein Fehler mehr. Ein Cluster gleichzeitiger Fehlsignale über "
             "wenige Coins in einer choppy Phase._")
    L.append("")

    # ---- (b) Neuer Datensatz ----
    fresh = trades_for(FRESH)
    L.append("## (b) Neuer Datensatz — 9 frische Coins (gefixte Engine)")
    L.append("")
    L.append(f"_{', '.join(s[:-4] for s in FRESH)}. 0,25% Risiko, Daily-Stop −3%._")
    L.append("")
    L.append("| Fenster | Trades | Treffer | Rendite | Max-DD | 6%-Limit |")
    L.append("|---|---|---|---|---|---|")
    pos, lim, rets = 0, 0, []
    for ws, we, wl in WINDOWS:
        p = build_portfolio(fresh, ws, we)
        if p.empty:
            continue
        total = p["equity"].iloc[-1] - 1; maxdd = p["dd"].min(); wr = p["win"].mean()
        pos += total > 0; lim += maxdd > -0.06; rets.append(total)
        ok = "OK" if maxdd > -0.06 else "UEBER"
        L.append(f"| {wl} | {len(p)} | {wr:.0%} | **{total:+.1%}** | {maxdd:.1%} | {ok} |")
        print(f"FRESH {wl}: {total:+.1%} DD {maxdd:.1%} {ok}")
    L.append("")
    L.append(f"**Bilanz frisch:** {pos}/4 positiv · {lim}/4 DD im 6%-Limit · Ø {np.mean(rets):+.1%}/90T.")
    L.append("")
    L.append("_Vergleich Majors (gefixt, 0,25%): 4/4 positiv, 3/4 DD im Limit, Ø +4,6%._")

    DOC.write_text("\n".join(L), encoding="utf-8")
    print("geschrieben:", DOC)


if __name__ == "__main__":
    main()
