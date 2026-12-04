"""Confluence-SK über die Watchlist, getestet auf MEHREREN 90-Tage-Fenstern.

Angepasste Strategie: SK+MTF + Confluence-Filter ("Golden Entry" nur an
übergeordneten Struktur-Levels) → wenige, hochwertige Setups, beide Richtungen.
Getestet auf 4 nicht-überlappenden 90-Tage-Fenstern, damit nicht ein einzelnes
günstiges Fenster täuscht (Bull, Bär und Chop sollen dabei sein).

    python -m src.agent.watchlist_windows
"""
import pandas as pd

from src.agent.holdout import funded_challenge
from src.backtest.sk_manage import simulate
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv

DOC = ROOT / "docs" / "WATCHLIST_WINDOWS.md"
RISK = 0.005
TF = "1h"
WIN = 90
N_WINDOWS = 4
ACCOUNT = 5000.0
WATCHLIST = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
             "DOGEUSDT", "AVAXUSDT", "LINKUSDT", "DOTUSDT", "LTCUSDT", "ATOMUSDT"]


def _max_lev(sym):
    return 5.0 if sym in ("BTCUSDT", "ETHUSDT") else 2.0


def _run_window(sim_by_sym, w_start, w_end):
    frames = []
    for sym, tr in sim_by_sym.items():
        sub = tr[(tr["entry_time"] >= w_start) & (tr["entry_time"] < w_end)].copy()
        sub["symbol"] = sym
        sub["max_lev"] = _max_lev(sym)
        frames.append(sub)
    allt = pd.concat(frames).sort_values("exit_time").reset_index(drop=True)
    if allt.empty:
        return None
    equity, peak, rows = 1.0, 1.0, []
    for t in allt.itertuples():
        pos = min(RISK / max(t.risk_frac, 1e-4), t.max_lev)
        impact = pos * t.trade_ret
        equity *= (1 + impact)
        peak = max(peak, equity)
        rows.append({"exit_time": t.exit_time, "acct_impact": impact,
                     "equity": equity, "dd": equity / peak - 1})
    led = pd.DataFrame(rows)
    ch = funded_challenge(led.assign(exit_time=pd.to_datetime(led["exit_time"])))
    return {
        "n": len(allt), "longs": int((allt["side"] == "Long").sum()),
        "shorts": int((allt["side"] == "Short").sum()),
        "total": equity - 1, "maxdd": led["dd"].min(),
        "wr": float((allt["trade_ret"] > 0).mean()),
        "freq": len(allt) / WIN * 7, "funded": ch["outcome"],
    }


def main():
    cfg = load_config()
    # Einmal simulieren (volle Historie), dann Fenster ausschneiden
    sim_by_sym = {}
    for sym in WATCHLIST:
        df = fetch_ohlcv(sym, TF, start=cfg["data_start"])
        sim_by_sym[sym] = simulate(df, momentum=True, confluence=True)

    now = max(tr["entry_time"].max() for tr in sim_by_sym.values())
    windows = []
    for k in range(N_WINDOWS):
        end = now - pd.Timedelta(days=WIN * k)
        start = end - pd.Timedelta(days=WIN)
        windows.append((f"Fenster {k+1}: {start.date()} → {end.date()}", start, end))

    L = ["# Confluence-SK über Watchlist — 4 verschiedene 90-Tage-Fenster", ""]
    L.append(f"_Angepasst: SK+MTF + Confluence-Filter (Golden Entry nur an "
             f"übergeordneten Struktur-Levels), beide Richtungen. {len(WATCHLIST)} große "
             f"Coins, {RISK:.1%} Risiko, SK-Management. Mehrere Fenster = ehrlicher "
             f"Robustheitstest über verschiedene Regime._")
    L.append("")
    L.append("| Fenster | Trades | L/S | Freq/Wo | Treffer | Rendite | Max-DD | 6%-Limit | Funded |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    pos_count = 0
    limit_count = 0
    for label, start, end in windows:
        r = _run_window(sim_by_sym, start, end)
        if r is None:
            L.append(f"| {label} | 0 | — | — | — | — | — | — | — |")
            continue
        pos_count += r["total"] > 0
        limit_count += r["maxdd"] > -0.06
        ok = "✅" if r["maxdd"] > -0.06 else "❌"
        L.append(f"| {label} | {r['n']} | {r['longs']}/{r['shorts']} | {r['freq']:.1f} | "
                 f"{r['wr']:.0%} | {r['total']:+.1%} | {r['maxdd']:.1%} | {ok} | {r['funded']} |")
        print(f"{label.split(':')[0]}: {r['n']} Tr ({r['longs']}L/{r['shorts']}S, "
              f"{r['freq']:.1f}/Wo), {r['total']:+.1%}, DD {r['maxdd']:.1%}, {r['funded']}")
    L.append("")
    L.append(f"**Bilanz:** {pos_count}/{N_WINDOWS} Fenster positiv · "
             f"{limit_count}/{N_WINDOWS} DD im 6%-Limit.")
    L.append("")
    L.append("_≥3/4 positiv + DD im Limit = robust über Regime. Gemischt = weiter "
             "regime-abhängig. Confluence soll Frequenz senken (Setups statt Masse) und "
             "Qualität heben. Finaler Test bleibt Forward-Paper._")
    DOC.write_text("\n".join(L), encoding="utf-8")
    print("geschrieben:", DOC)


if __name__ == "__main__":
    main()
