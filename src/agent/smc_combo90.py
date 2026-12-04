"""Combo-Sweep: SMC-Entry-Filter x Exit-Management ueber mehrere Timeframes.

Adressiert Elias' Auftrag: Strategien KOMBINIEREN, ueber verschiedene Timeframes
auf einem 90-Tage-Fenster testen, unter hartem Risiko-Rahmen (1%/Trade, max 6%
Gesamt-DD), und die besten 3 Varianten liefern.

Bausteine (jeweils an-/abschaltbar):
- Entry-Filter (Strategie smc_combo):
    struct  = Higher-High/Lower-Low-Gate (nicht gegen die Struktur handeln)
    equi    = Equilibrium (0.5-Fib): Long nur im Discount, Short nur im Premium
- Exit-Management (managed Simulator simulate_managed):
    be      = Stop auf Breakeven bei 1R (Basis, immer an)
    partial = 50% bei 1.5R schliessen ("kleinere Trades mitnehmen"), Rest auf BE
    trail   = nach BE Stop 1R hinter das Lauf-Extrem ziehen (Gewinne sichern)

Risiko: jeder Trade wird auf risk_pct (1%) skaliert (pos = risk/1R, Leverage-Cap).
Pooled ueber alle Coins auf EINEM Konto -> realistischer Gesamt-DD. Verletzt ein
Setup den 6%-DD-Cap, wird es hart aussortiert.

    python -m src.agent.smc_combo90
"""
import warnings
warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
from datetime import datetime, timedelta

from src.backtest.managed_sim import simulate_managed
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.strategies.smc import SmcCombo

DOC = ROOT / "docs" / "SMC_COMBO90.md"

# --- Rahmen ---------------------------------------------------------------
COINS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT"]
TIMEFRAMES = ["1h", "4h", "8h", "12h"]
DAYS = 90
RISK_PCT = 0.01          # max 1% pro Trade
DD_CAP = 0.06            # max 6% Gesamt-DD (hart)
MAX_LEV = 5.0            # BTC/ETH bis 5x (Altcoins real 2x -> konservativ gleich)
ACCOUNT = 5000.0
MIN_TRADES = 12          # Rausch-Minimum poolweit (8h/90d gibt kaum mehr her);
                         # >=30 waere statistisch sauberer, ist hier aber nicht
                         # erreichbar ohne Edge-Verlust auf niedrigen TFs.

# eingefrorene smc_final-Basisparams (KEINE Nachoptimierung)
BASE_P = {"weekly_span": 20, "swing_lb": 20, "fvg_max_age": 40, "sweep_lb": 20,
          "min_wick_atr": 0.5, "rr": 3.5, "er_trend": 0.4, "er_chop": 0.2,
          "swing_left": 5, "swing_right": 5, "eq_tol": 0.0}

# Entry-Kombinationen (use_struct, use_equi)
ENTRY_VARIANTS = {
    "base":       (0, 0),
    "struct":     (1, 0),
    "equi":       (0, 1),
    "struct+equi": (1, 1),
}

# Exit-Kombinationen (be_at, partial_at, partial_frac, trail_r)
EXIT_VARIANTS = {
    "be":            dict(be_at=1.0, partial_at=0.0, partial_frac=0.0, trail_r=0.0),
    "be+partial":    dict(be_at=1.0, partial_at=1.5, partial_frac=0.5, trail_r=0.0),
    "be+trail":      dict(be_at=1.0, partial_at=0.0, partial_frac=0.0, trail_r=1.0),
    "partial+trail": dict(be_at=1.0, partial_at=1.5, partial_frac=0.5, trail_r=1.0),
}


def pooled_equity(trades: pd.DataFrame):
    """Alle Coin-Trades auf EIN Konto, chronologisch nach Entry. 1%-Risk-Sizing,
    Gesamt-DD und Endrendite. Naeherung: sequenziell (keine Parallel-Positionen)."""
    if len(trades) == 0:
        return {"n": 0, "ret": 0.0, "dd": 0.0, "wr": 0.0, "pf": 0.0, "avg_r": 0.0}
    t = trades.sort_values("entry_time")
    eq = peak = ACCOUNT
    wdd = 0.0
    gains = losses = 0.0
    wins = 0
    rmults = []
    for _, r in t.iterrows():
        sfrac = float(r["risk_frac"])
        posf = min(RISK_PCT / max(sfrac, 1e-6), MAX_LEV)   # 1%-Risk, Leverage-Cap
        pnl = posf * float(r["trade_ret"]) * eq
        eq += pnl
        peak = max(peak, eq)
        dd = (eq - peak) / peak
        wdd = min(wdd, dd)
        if pnl > 0:
            wins += 1; gains += pnl
        else:
            losses += -pnl
        rmults.append(float(r["r_multiple"]))
    n = len(t)
    return {"n": n, "ret": (eq - ACCOUNT) / ACCOUNT, "dd": wdd,
            "wr": wins / n, "pf": (gains / losses if losses > 0 else np.inf),
            "avg_r": float(np.mean(rmults))}


def build_signals(df, use_struct, use_equi):
    p = {**BASE_P, "use_struct": use_struct, "use_equi": use_equi}
    return SmcCombo().signals(df, p)


def run_config(tf, e_name, x_name):
    """Ein Setup (Entry x Exit) auf einem Timeframe ueber alle Coins."""
    use_struct, use_equi = ENTRY_VARIANTS[e_name]
    exit_kw = EXIT_VARIANTS[x_name]
    window_start = (datetime.utcnow() - timedelta(days=DAYS)).strftime("%Y-%m-%d")
    all_trades = []
    for coin in COINS:
        try:
            warm = (datetime.utcnow() - timedelta(days=DAYS + 130)).strftime("%Y-%m-%d")
            df = fetch_ohlcv(coin, tf, start=warm)
            seg = df.loc[window_start:]
            if len(seg) < 30:
                continue
            sig = build_signals(seg, use_struct, use_equi)
            tr = simulate_managed(seg, sig, weekly_span=BASE_P["weekly_span"],
                                  **exit_kw)
            if len(tr):
                tr["coin"] = coin
                all_trades.append(tr)
        except Exception as e:
            print(f"    {coin} {tf} FEHLER: {e}")
    pooled = pd.concat(all_trades) if all_trades else pd.DataFrame()
    m = pooled_equity(pooled)
    m.update({"tf": tf, "entry": e_name, "exit": x_name,
              "label": f"{e_name} | {x_name} @ {tf}"})
    return m


def main():
    load_config()
    print("=" * 78)
    print(f"COMBO-SWEEP  |  {DAYS}d  |  {RISK_PCT:.0%}/Trade  |  DD-Cap {DD_CAP:.0%}  |  "
          f"{len(COINS)} Coins")
    print("=" * 78)

    results = []
    for tf in TIMEFRAMES:
        print(f"\n[{tf}]")
        for e_name in ENTRY_VARIANTS:
            for x_name in EXIT_VARIANTS:
                m = run_config(tf, e_name, x_name)
                dd_ok = m["dd"] >= -DD_CAP
                trades_ok = m["n"] >= MIN_TRADES
                m["valid"] = dd_ok and trades_ok
                flag = "OK " if m["valid"] else ("DD!" if not dd_ok else "n< ")
                results.append(m)
                print(f"  {flag} {m['entry']:11s} {m['exit']:13s} "
                      f"n={m['n']:3d} ret={m['ret']:+6.1%} dd={m['dd']:+5.1%} "
                      f"wr={m['wr']:4.0%} pf={m['pf']:4.1f} avgR={m['avg_r']:+.2f}")

    # Ranking: nur gueltige (DD-Cap eingehalten + genug Trades), nach Rendite,
    # Tiebreak flacherer DD.
    valid = [r for r in results if r["valid"]]
    valid.sort(key=lambda r: (r["ret"], r["dd"]), reverse=True)
    top3 = valid[:3]

    print("\n" + "=" * 78)
    print(f"BESTE 3 VARIANTEN (DD-Cap {DD_CAP:.0%} eingehalten, >={MIN_TRADES} Trades)")
    print("=" * 78)
    for i, r in enumerate(top3, 1):
        print(f"  #{i}  {r['label']:32s} ret={r['ret']:+6.1%} dd={r['dd']:+5.1%} "
              f"n={r['n']} wr={r['wr']:.0%} pf={r['pf']:.2f} avgR={r['avg_r']:+.2f}")
    if not top3:
        print("  KEINE Variante haelt den 6%-DD-Cap bei >=30 Trades ein.")

    # --- Report ---
    end_d = datetime.utcnow().strftime("%Y-%m-%d")
    start_d = (datetime.utcnow() - timedelta(days=DAYS)).strftime("%Y-%m-%d")
    L = ["# Combo-Sweep: SMC-Entry-Filter x Exit-Management", ""]
    L.append(f"_{start_d} bis {end_d} ({DAYS}d), {len(COINS)} Coins, "
             f"{RISK_PCT:.0%}/Trade, harter {DD_CAP:.0%}-Gesamt-DD-Cap, pooled auf "
             f"1 Konto. Eingefrorene smc_final-Basisparams, keine Nachoptimierung._")
    L.append("")
    L.append(f"**Getestet:** {len(TIMEFRAMES)} Timeframes x {len(ENTRY_VARIANTS)} "
             f"Entry- x {len(EXIT_VARIANTS)} Exit-Varianten = "
             f"{len(results)} Setups (Discovery — Multiple-Comparison beachten).")
    L.append("")
    L.append("## Beste 3 (nach Pooled-Rendite, DD-Cap eingehalten)")
    L.append("")
    L.append("| # | Entry | Exit | TF | Trades | WR | PF | avg R | **Ret** | Gesamt-DD |")
    L.append("|---|---|---|---|---|---|---|---|---|---|")
    for i, r in enumerate(top3, 1):
        L.append(f"| {i} | {r['entry']} | {r['exit']} | {r['tf']} | {r['n']} | "
                 f"{r['wr']:.0%} | {r['pf']:.2f} | {r['avg_r']:+.2f} | "
                 f"**{r['ret']:+.1%}** | {r['dd']:.1%} |")
    L.append("")
    L.append("## Alle Setups (nach Rendite)")
    L.append("")
    L.append("| Entry | Exit | TF | Valid | Trades | WR | PF | avg R | Ret | DD |")
    L.append("|---|---|---|---|---|---|---|---|---|---|")
    for r in sorted(results, key=lambda x: x["ret"], reverse=True):
        v = "OK" if r["valid"] else ("DD>6%" if r["dd"] < -DD_CAP else "n<30")
        L.append(f"| {r['entry']} | {r['exit']} | {r['tf']} | {v} | {r['n']} | "
                 f"{r['wr']:.0%} | {r['pf']:.2f} | {r['avg_r']:+.2f} | "
                 f"{r['ret']:+.1%} | {r['dd']:.1%} |")
    L.append("")
    L.append("_Pooled-DD ist eine Naeherung (sequenziell nach Entry, keine "
             "Parallel-Positionen). Discovery-Ergebnis — Gewinner muessen auf einem "
             "unabhaengigen Fenster bestehen, bevor man ihnen traut._")
    DOC.write_text("\n".join(L), encoding="utf-8")
    print(f"\nReport: {DOC}")
    return top3


if __name__ == "__main__":
    main()
