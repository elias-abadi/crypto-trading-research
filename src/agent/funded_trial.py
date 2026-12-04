"""Funded-Trial bei 0,5% Risiko auf einem FRISCHEN Asset.

Testet die besten Kandidaten (MTF-Pullback, SK-Sequenz) mit Parametern, die auf
BTC-Train eingefroren sind, auf einem unberührten Coin — bei 0,5% Risiko/Trade
(Elias' Präferenz für Funded). Kernfrage: Hält der Drawdown unter 6%, und ist
das Ergebnis positiv?

    python -m src.agent.funded_trial
"""
import pandas as pd

from src.agent.holdout import build_ledger, funded_challenge, summarize
from src.backtest.walkforward import walk_forward
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.data.splits import get_segment
from src.strategies.registry import get_strategy

DOC = ROOT / "docs" / "FUNDED_TRIAL.md"
FRESH = "ADAUSDT"          # neu, nie in Entwicklung verwendet
RISK = 0.005              # 0,5% pro Trade
MAX_LEV = 2.0
CANDIDATES = [("mtf_pullback", "1h"), ("sk_sequence", "1h")]


def _frozen(strat_name, tf, cfg):
    btc = fetch_ohlcv("BTCUSDT", tf, start=cfg["data_start"])
    train = get_segment(btc, "train", cfg["splits"]["train"], cfg["splits"]["validation"])
    return walk_forward(train, get_strategy(strat_name)(), tf,
                        cfg["walk_forward"]["train_days"], cfg["walk_forward"]["test_days"],
                        cfg["costs"]["fees"], cfg["costs"]["slippage"]).selected_params


def main():
    cfg = load_config()
    df = fetch_ohlcv(FRESH, TF := "1h", start=cfg["data_start"])
    now = df.index[-1]
    windows = {
        "Probemonat (30 T.)": now - pd.Timedelta(days=30),
        "90 Tage": now - pd.Timedelta(days=90),
        "180 Tage": now - pd.Timedelta(days=180),
    }

    L = [f"# Funded-Trial — 0,5% Risiko auf {FRESH} (unberührt)", ""]
    L.append(f"_Kandidaten mit BTC-Train-Parametern eingefroren, angewandt auf {FRESH}. "
             f"**{RISK:.1%} Risiko/Trade**, max {MAX_LEV:.0f}:1. Breakout 5k: 5% Target, "
             f"6% Max-DD, 4% Daily-Loss._")
    L.append("")

    ledgers = {}
    for strat_name, tf in CANDIDATES:
        params = _frozen(strat_name, tf, cfg)
        strat = get_strategy(strat_name)()
        L.append(f"## `{strat_name}` ({tf})")
        L.append("")
        L.append(f"_Parameter: `{params}`_")
        L.append("")
        L.append("| Fenster | Trades | Freq/Wo | Treffer | Ø R:R | Rendite | Max-DD | 6%-Limit | Funded |")
        L.append("|---|---|---|---|---|---|---|---|---|")
        for label, start in windows.items():
            led = build_ledger(df, start, strat, params, tf, cfg, MAX_LEV, risk_pct=RISK)
            s = summarize(led)
            ch = funded_challenge(led)
            if label == "Probemonat (30 T.)":
                ledgers[strat_name] = led
            if not s:
                L.append(f"| {label} | 0 | — | — | — | — | — | — | — |")
                continue
            days = (now - start).days
            freq = s["n"] / days * 7
            limit_ok = "✅" if s["max_dd"] > -0.06 else "❌ >6%"
            L.append(f"| {label} | {s['n']} | {freq:.1f} | {s['wr']:.0%} | {s['avg_R']:+.2f}R | "
                     f"{s['total']:+.1%} | {s['max_dd']:.1%} | {limit_ok} | {ch['outcome']} |")
            print(f"{strat_name} {label}: {s['n']} Tr, {s['total']:+.1%}, DD {s['max_dd']:.1%}, {ch['outcome']}")
        L.append("")

    # Ledger des besseren Kandidaten (Probemonat) zeigen
    L.append("## Trade-Ledger Probemonat (Referenz)")
    L.append("")
    for strat_name, led in ledgers.items():
        L.append(f"### `{strat_name}`")
        L.append("")
        if led.empty:
            L.append("_Keine Trades im Probemonat._")
            L.append("")
            continue
        L.append("| # | Entry | Seite | Entry | Stop-Loss | Size | Exit | Trade-% | R:R | Konto-% | Equity |")
        L.append("|---|---|---|---|---|---|---|---|---|---|---|")
        for i, t in enumerate(led.itertuples(), 1):
            L.append(f"| {i} | {t.entry_time:%m-%d %H:%M} | {t.side} | {t.entry_px:,.4f} | "
                     f"{t.stop_px:,.4f} | {t.pos_frac:.0%} | {t.exit_time:%m-%d} | "
                     f"{t.trade_ret:+.1%} | {t.r_multiple:+.1f}R | {t.acct_impact:+.2%} | "
                     f"{t.equity_usd:,.0f}$ |")
        L.append("")

    L.append("_Bei 0,5% Risiko halbiert sich sowohl Drawdown als auch Rendite ggü. 1%. "
             "Ziel hier: den DD dauerhaft unter die 6%-Grenze bringen — Überleben vor "
             "Rendite. Ein einzelnes frisches Pair ist eine Indikation, kein Beweis._")

    DOC.write_text("\n".join(L), encoding="utf-8")
    print("geschrieben:", DOC)


if __name__ == "__main__":
    main()
