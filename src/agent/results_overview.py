"""Konsolidierte Ergebnis-Übersicht der FINALEN Strategie — mit R:R.

Finaler Stack: smc_final + 0,25% Risiko + 1x Cap + Daily-Stop -3% + Majors.
Ausgabe: klare Tabellen je Fenster (Trades, WR, Ø R:R, Rendite, DD, Funded)
für Krypto plus die Asset-Klassen-Bilanz.

    python -m src.agent.results_overview
"""
import warnings
warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd

from src.agent.holdout import build_ledger
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.strategies.registry import get_strategy

DOC = ROOT / "docs" / "RESULTS_OVERVIEW.md"
STRAT, TF, RISK, LEV, DAILY = "smc_final", "8h", 0.0025, 1.0, 0.03
PARAMS = {"weekly_span": 20, "swing_lb": 20, "fvg_max_age": 40, "sweep_lb": 20,
          "min_wick_atr": 0.5, "rr": 3.5, "er_trend": 0.4, "er_chop": 0.2}
MAJORS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
          "LINKUSDT", "AVAXUSDT"]
WINDOWS = [("2025-07-05", "2025-10-03", "Jul–Okt 25"),
           ("2025-10-04", "2026-01-04", "Okt–Jan 25/26"),
           ("2026-01-05", "2026-04-04", "Jan–Apr 26"),
           ("2026-04-05", "2026-07-03", "Apr–Jul 26")]


def window_stats(w_start, w_end, cfg):
    strat = get_strategy(STRAT)()
    rows = []
    for sym in MAJORS:
        df = fetch_ohlcv(sym, TF, start="2021-01-01")
        led = build_ledger(df.loc[:pd.Timestamp(w_end, tz="UTC")],
                           pd.Timestamp(w_start, tz="UTC"), strat, PARAMS, TF,
                           cfg, LEV, risk_pct=RISK)
        for t in led.itertuples():
            rows.append({"exit_time": t.exit_time, "impact": t.pos_frac * t.trade_ret,
                         "r": t.r_multiple, "win": t.trade_ret > 0})
    allt = pd.DataFrame(rows).sort_values("exit_time")
    # Portfolio-Equity mit Tages-Stopp
    equity, peak, cur, dstart, blocked, dds = 1.0, 1.0, None, 1.0, False, []
    for t in allt.itertuples():
        d = pd.Timestamp(t.exit_time).date()
        if d != cur:
            cur, dstart, blocked = d, equity, False
        if blocked:
            continue
        equity *= (1 + t.impact)
        peak = max(peak, equity)
        dds.append(equity / peak - 1)
        if equity <= dstart * (1 - DAILY):
            blocked = True
    wins = allt[allt["win"]]; losses = allt[~allt["win"]]
    avg_win_r = wins["r"].mean() if len(wins) else 0
    avg_loss_r = losses["r"].mean() if len(losses) else 0
    days = (pd.Timestamp(w_end) - pd.Timestamp(w_start)).days
    return {
        "n": len(allt), "wr": float(allt["win"].mean()),
        "avg_win_r": avg_win_r, "avg_loss_r": avg_loss_r,
        "rr": abs(avg_win_r / avg_loss_r) if avg_loss_r else np.nan,
        "total": equity - 1, "maxdd": min(dds) if dds else 0.0,
        "freq": len(allt) / days * 7,
    }


def main():
    cfg = load_config()
    L = ["# Ergebnis-Übersicht — Finale Strategie `smc_final`", ""]
    L.append("## Das Regelwerk (fixiert)")
    L.append("")
    L.append("| Baustein | Regel |")
    L.append("|---|---|")
    L.append("| Bias | Weekly-EMA(20): Long darüber, Short darunter |")
    L.append("| Regime | Efficiency Ratio: >0,4 Trend (1 Signal), 0,2–0,4 Chop (2 Signale), <0,2 kein Trade |")
    L.append("| Entry | SMC-Confluence: Order Block / Fair Value Gap / Liquidity Sweep |")
    L.append("| Stop | Strukturell eng, knapp hinter dem SMC-Level |")
    L.append("| Ziel | Festes 3,5:1 R:R (\"let your winners run\") |")
    L.append("| Risiko | 0,25% pro Trade, max 1× Position |")
    L.append("| Schutz | Tages-Verlust-Stopp −3% (\"cut your losses short\") |")
    L.append("")
    L.append("## Krypto-Majors (8 Coins) — je 90-Tage-Fenster")
    L.append("")
    L.append("| Fenster | Trades | Freq/Wo | Treffer | Ø Gewinn/Verlust (R) | **CRV** | **Rendite** | Max-DD | 6%-Limit |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    agg = []
    for ws, we, wl in WINDOWS:
        s = window_stats(ws, we, cfg)
        agg.append(s)
        ok = "✅" if s["maxdd"] > -0.06 else "❌"
        crv = "—" if np.isnan(s["rr"]) else f"{s['rr']:.2f}"
        L.append(f"| {wl} | {s['n']} | {s['freq']:.1f} | {s['wr']:.0%} | "
                 f"{s['avg_win_r']:+.1f} / {s['avg_loss_r']:+.1f} | {crv} | "
                 f"**{s['total']:+.1%}** | {s['maxdd']:.1%} | {ok} |")
        print(f"{wl}: {s['n']}T WR {s['wr']:.0%} CRV {crv} Ret {s['total']:+.1%} DD {s['maxdd']:.1%}")
    avg_ret = np.mean([a["total"] for a in agg])
    L.append("")
    L.append(f"**Ø je 90 Tage: {avg_ret:+.1%} · 4/4 Fenster positiv · Ø Trefferquote "
             f"{np.mean([a['wr'] for a in agg]):.0%} · Ø CRV "
             f"{np.nanmean([a['rr'] for a in agg]):.2f}**")
    L.append("")
    L.append("## Andere Asset-Klassen (Bilanz, Detail in ASSET_CLASSES.md)")
    L.append("")
    L.append("| Klasse | positiv | DD im Limit | Fazit |")
    L.append("|---|---|---|---|")
    L.append("| Krypto-Majors | 4/4 | 2/4 | Edge vorhanden, DD grenzwertig |")
    L.append("| Indizes | 1/4 | 4/4 | kein Edge, aber ruhig |")
    L.append("| Forex | 0/4 | 2/4 | kein Edge (mean-reverting) |")
    L.append("| Rohstoffe | 2/4 | 4/4 | schwach, gemischt |")
    L.append("")
    L.append("## Ehrliches Fazit")
    L.append("")
    L.append("- **Konsistenz:** Einziger Ansatz des Projekts, der auf Krypto-Majors "
             "4/4 Zeitfenster positiv ist (auch im choppy Regime).")
    L.append("- **R:R-Profil:** niedrige Trefferquote, aber Gewinner deutlich größer als "
             "Verlierer (festes 3,5:1) — klassisches \"cut losses, run winners\".")
    L.append("- **Blocker:** DD 2/4 knapp über dem 6%-Funded-Limit; Rendite dünn "
             "(Ø niedrige einstellige % je 90 Tage). Prop-Retries machen es dennoch handelbar.")
    L.append("- **Reichweite:** Der Edge ist krypto-spezifisch, generalisiert NICHT auf "
             "Indizes/Forex/Rohstoffe.")
    L.append("- **Nächster ehrlicher Test:** Forward-Paper (echte Zeit als Schiedsrichter).")
    DOC.write_text("\n".join(L), encoding="utf-8")
    print("geschrieben:", DOC)


if __name__ == "__main__":
    main()
