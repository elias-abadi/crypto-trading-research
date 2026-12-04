"""Asset-Klassen NEU mit gefixter Engine + echte Funded-Pass-Bewertung.

"Bestehen" heißt: +5% Target erreichen, BEVOR der Drawdown −6% (trailing) oder
ein Tagesverlust −4% reißt. Ein positives Endergebnis reicht NICHT — wer zwischen-
durch −6% DD hat, ist raus.

Gefixte Engine (managed_sim, harter Stop), 0,25% Risiko, Daily-Stop −3%.

    python -m src.agent.asset_classes_fixed
"""
import warnings
warnings.filterwarnings("ignore")

import pandas as pd

from src.backtest.managed_sim import simulate_from_signals
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.data.fetch_yf import fetch_yf
from src.strategies.registry import get_strategy

DOC = ROOT / "docs" / "ASSET_CLASSES_FIXED.md"
TF, RISK, LEV = "8h", 0.0025, 1.0
TARGET, MAXDD, DAILY_LIM, DAILY_STOP = 0.05, 0.06, 0.04, 0.03
PARAMS = {"weekly_span": 20, "swing_lb": 20, "fvg_max_age": 40, "sweep_lb": 20,
          "min_wick_atr": 0.5, "rr": 3.5, "er_trend": 0.4, "er_chop": 0.2}
WINDOWS = [("2025-07-05", "2025-10-03", "Jul-Okt 25"),
           ("2025-10-04", "2026-01-04", "Okt-Jan"),
           ("2026-01-05", "2026-04-04", "Jan-Apr 26"),
           ("2026-04-05", "2026-07-03", "Apr-Jul 26")]
GROUPS = {
    "Krypto-Majors": (fetch_ohlcv, ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT",
                                    "XRPUSDT", "ADAUSDT", "LINKUSDT", "AVAXUSDT"]),
    "Indizes": (fetch_yf, ["^GSPC", "^NDX", "^GDAXI"]),
    "Forex": (fetch_yf, ["EURUSD=X", "GBPUSD=X", "USDJPY=X"]),
    "Rohstoffe": (fetch_yf, ["GC=F", "CL=F", "SI=F"]),
}


def trades_for(fetch_fn, tickers):
    strat = get_strategy("smc_final")()
    per = {}
    for tk in tickers:
        try:
            df = fetch_fn(tk, TF) if fetch_fn is fetch_yf else fetch_fn(tk, TF, start="2021-01-01")
            sig = strat.signals(df, PARAMS)
            tr = simulate_from_signals(df, sig, be_at=None)
            per[tk] = tr
        except Exception as e:
            print(f"  {tk}: ERR {str(e)[:50]}")
    return per


def challenge(per, w_start, w_end):
    ws = pd.Timestamp(w_start, tz="UTC"); we = pd.Timestamp(w_end, tz="UTC")
    rows = []
    for tk, tr in per.items():
        sub = tr[(tr["entry_time"] >= ws) & (tr["entry_time"] < we)]
        for t in sub.itertuples():
            pos = min(RISK / max(t.risk_frac, 1e-4), LEV)
            rows.append({"exit_time": pd.Timestamp(t.exit_time), "impact": pos * t.trade_ret,
                         "win": t.trade_ret > 0})
    if not rows:
        return None
    allt = pd.DataFrame(rows).sort_values("exit_time")
    equity, peak, cur, dstart, dpnl, blocked = 1.0, 1.0, None, 1.0, 0.0, False
    outcome, maxdd = "OPEN", 0.0
    for t in allt.itertuples():
        d = t.exit_time.date()
        if d != cur:
            cur, dstart, blocked = d, equity, False
        if blocked:
            continue
        equity *= (1 + t.impact)
        peak = max(peak, equity)
        maxdd = min(maxdd, equity / peak - 1)
        if equity / dstart - 1 <= -DAILY_LIM:      # Tagesverlust-Limit
            outcome = "FAIL (Daily)"; break
        if equity / peak - 1 <= -MAXDD:            # Max-DD-Limit
            outcome = "FAIL (DD)"; break
        if equity - 1 >= TARGET:                   # Target erreicht
            outcome = "PASS"; break
        if equity <= dstart * (1 - DAILY_STOP):    # eigener Tages-Stopp
            blocked = True
    return {"n": len(allt), "final": equity - 1, "maxdd": maxdd,
            "wr": float(allt["win"].mean()), "outcome": outcome}


def main():
    cfg = load_config()
    L = ["# Asset-Klassen (gefixte Engine) — echte Funded-Pass-Bewertung", ""]
    L.append(f"_\"Bestehen\" = +{TARGET:.0%} erreichen VOR −{MAXDD:.0%} DD / −{DAILY_LIM:.0%} "
             f"Tagesverlust. Gefixte Engine, {RISK:.2%} Risiko, Daily-Stop −{DAILY_STOP:.0%}._")
    L.append("")
    summary = []
    for gname, (fetch_fn, tickers) in GROUPS.items():
        per = trades_for(fetch_fn, tickers)
        L.append(f"## {gname}")
        L.append("")
        L.append("| Fenster | Trades | Treffer | End-Rendite | Max-DD | **Challenge** |")
        L.append("|---|---|---|---|---|---|")
        n_pass = 0
        for ws, we, wl in WINDOWS:
            r = challenge(per, ws, we)
            if r is None:
                L.append(f"| {wl} | 0 | — | — | — | — |")
                continue
            n_pass += r["outcome"] == "PASS"
            L.append(f"| {wl} | {r['n']} | {r['wr']:.0%} | {r['final']:+.1%} | "
                     f"{r['maxdd']:.1%} | **{r['outcome']}** |")
            print(f"{gname[:10]} {wl}: {r['final']:+.1%} DD {r['maxdd']:.1%} -> {r['outcome']}")
        L.append("")
        L.append(f"**Bestanden: {n_pass}/4 Fenster.**")
        L.append("")
        summary.append((gname, n_pass))

    L.append("## Gesamtbild — Pass-Quote je Asset-Klasse")
    L.append("")
    L.append("| Asset-Klasse | Funded-PASS |")
    L.append("|---|---|")
    for gname, n in summary:
        L.append(f"| {gname} | {n}/4 |")
    L.append("")
    L.append("_PASS = +5% erreicht ohne −6%-DD-Verstoß. Der ehrliche Maßstab: nicht "
             "überleben, sondern bestehen._")
    DOC.write_text("\n".join(L), encoding="utf-8")
    print("geschrieben:", DOC)


if __name__ == "__main__":
    main()
