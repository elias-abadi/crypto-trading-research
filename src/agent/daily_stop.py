"""Jan-Apr-Verlust-Analyse + Tages-Verlust-Stopp (Circuit Breaker).

Teil 1: Wo clustern die Verluste im -9,5%-DD-Fenster (Jan-Apr)?
Teil 2: Regelbasierter Tages-Verlust-Stopp — sobald der Tagesverlust X% erreicht,
        keine neuen Trades an dem Tag ("cut your losses short"). Gewinner laufen
        weiter über das feste 3,5:1-R:R ("let your winners run").

Strategie UNVERÄNDERT (smc_final), 0,25% Risiko, 1x, Majors.

    python -m src.agent.daily_stop
"""
import warnings
warnings.filterwarnings("ignore")

import pandas as pd

from src.agent.holdout import build_ledger
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.strategies.registry import get_strategy

DOC = ROOT / "docs" / "DAILY_STOP.md"
STRAT, TF, RISK, LEV = "smc_final", "8h", 0.0025, 1.0
PARAMS = {"weekly_span": 20, "swing_lb": 20, "fvg_max_age": 40, "sweep_lb": 20,
          "min_wick_atr": 0.5, "rr": 3.5, "er_trend": 0.4, "er_chop": 0.2}
MAJORS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
          "LINKUSDT", "AVAXUSDT"]
WINDOWS = [("2025-07-05", "2025-10-03", "Jul-Okt 25"),
           ("2025-10-04", "2026-01-04", "Okt-Jan"),
           ("2026-01-05", "2026-04-04", "Jan-Apr 26"),
           ("2026-04-05", "2026-07-03", "Apr-Jul 26")]


def collect_trades(w_start, w_end, cfg):
    strat = get_strategy(STRAT)()
    rows = []
    for sym in MAJORS:
        df = fetch_ohlcv(sym, TF, start="2021-01-01")
        led = build_ledger(df.loc[:pd.Timestamp(w_end, tz="UTC")],
                           pd.Timestamp(w_start, tz="UTC"), strat, PARAMS, TF,
                           cfg, LEV, risk_pct=RISK)
        for t in led.itertuples():
            rows.append({"entry_time": t.entry_time, "exit_time": t.exit_time,
                         "symbol": sym, "impact": t.pos_frac * t.trade_ret})
    return pd.DataFrame(rows).sort_values("exit_time").reset_index(drop=True)


def sim(trades, daily_limit=None):
    """Portfolio-Equity; optional Tages-Verlust-Stopp (Circuit Breaker)."""
    equity, peak = 1.0, 1.0
    cur_day, day_start, blocked = None, 1.0, False
    dds = []
    for t in trades.itertuples():
        d = pd.Timestamp(t.exit_time).date()
        if d != cur_day:
            cur_day, day_start, blocked = d, equity, False
        if daily_limit is not None and blocked:
            continue
        equity *= (1 + t.impact)
        peak = max(peak, equity)
        dds.append(equity / peak - 1)
        if daily_limit is not None and equity <= day_start * (1 - daily_limit):
            blocked = True
    return {"total": equity - 1, "maxdd": min(dds) if dds else 0.0}


def main():
    cfg = load_config()
    L = ["# Tages-Verlust-Stopp — Analyse + Fix", ""]

    # --- Teil 1: Jan-Apr-Verlust-Analyse ---
    ja = collect_trades("2026-01-05", "2026-04-04", cfg)
    ja["day"] = pd.to_datetime(ja["exit_time"]).dt.date
    daily = ja.groupby("day")["impact"].sum().sort_values()
    L.append("## 1. Jan-Apr: Wo clustern die Verluste?")
    L.append("")
    L.append(f"- {len(ja)} Trades, {ja['day'].nunique()} Handelstage")
    L.append(f"- Schlechtester Tag: **{daily.iloc[0]:+.2%}** am {daily.index[0]}")
    L.append(f"- Top-5-Verlusttage summiert: **{daily.head(5).sum():+.2%}** "
             f"(von {len(daily)} Tagen)")
    L.append("")
    L.append("| Schlechteste Tage | Konto-Impact | Trades an dem Tag |")
    L.append("|---|---|---|")
    for day, imp in daily.head(6).items():
        cnt = (ja["day"] == day).sum()
        L.append(f"| {day} | {imp:+.2%} | {cnt} |")
    L.append("")
    L.append("_Wenn wenige Tage den Großteil des DD verursachen, kappt ein "
             "Tages-Verlust-Stopp genau diese — ohne die Entry-Logik zu ändern._")
    L.append("")

    # --- Teil 2: Daily-Stop über alle Fenster ---
    L.append("## 2. Tages-Verlust-Stopp über alle Fenster (0,25% Risiko, Majors)")
    L.append("")
    for limit_label, limit in [("OHNE Stopp", None), ("Stopp -3%/Tag", 0.03),
                               ("Stopp -2%/Tag", 0.02)]:
        L.append(f"### {limit_label}")
        L.append("")
        L.append("| Fenster | Rendite | Max-DD | 6%-Limit |")
        L.append("|---|---|---|---|")
        pos, lim = 0, 0
        for ws, we, wl in WINDOWS:
            tr = collect_trades(ws, we, cfg)
            r = sim(tr, limit)
            pos += r["total"] > 0
            lim += r["maxdd"] > -0.06
            ok = "OK" if r["maxdd"] > -0.06 else "UEBER"
            L.append(f"| {wl} | **{r['total']:+.1%}** | {r['maxdd']:.1%} | {ok} |")
            print(f"{limit_label} {wl}: {r['total']:+.1%} DD {r['maxdd']:.1%} {ok}")
        L.append("")
        L.append(f"**Bilanz:** {pos}/4 positiv · {lim}/4 DD im 6%-Limit.")
        L.append("")

    DOC.write_text("\n".join(L), encoding="utf-8")
    print("geschrieben:", DOC)


if __name__ == "__main__":
    main()
