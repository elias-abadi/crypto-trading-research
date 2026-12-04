"""SK-Varianten-Trial auf frischem Asset — Fokus: Rendite UND Geschwindigkeit.

Drei SK-Versionen (klassik, Fast-Target, SK+MTF), BTC-Train-Params eingefroren,
auf LTCUSDT (unberührt), 0,5% Risiko. Kürzere Fenster (30/60/90T) + Rendite/Monat,
weil der klassische SK-Grind (180T für ~3,5%) zu langsam ist.

    python -m src.agent.sk_variants
"""
import pandas as pd

from src.agent.holdout import build_ledger, funded_challenge, summarize
from src.backtest.walkforward import walk_forward
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.data.splits import get_segment
from src.strategies.registry import get_strategy

DOC = ROOT / "docs" / "SK_VARIANTS.md"
FRESH = "LTCUSDT"
RISK = 0.005
MAX_LEV = 2.0
TF = "1h"
VARIANTS = [
    ("sk_sequence", "V1 klassik (Ziel 161,8%)"),
    ("sk_fast", "V2 Fast-Target (Ziel 100%)"),
    ("sk_mtf", "V3 SK + MTF-Momentum"),
]
WINDOWS = {"30 Tage": 30, "60 Tage": 60, "90 Tage": 90}


def _frozen(strat_name, cfg):
    btc = fetch_ohlcv("BTCUSDT", TF, start=cfg["data_start"])
    train = get_segment(btc, "train", cfg["splits"]["train"], cfg["splits"]["validation"])
    return walk_forward(train, get_strategy(strat_name)(), TF,
                        cfg["walk_forward"]["train_days"], cfg["walk_forward"]["test_days"],
                        cfg["costs"]["fees"], cfg["costs"]["slippage"]).selected_params


def main():
    cfg = load_config()
    df = fetch_ohlcv(FRESH, TF, start=cfg["data_start"])
    now = df.index[-1]

    L = [f"# SK-Varianten auf {FRESH} (unberührt) — Rendite & Geschwindigkeit", ""]
    L.append(f"_BTC-Train-Params eingefroren, {RISK:.1%} Risiko/Trade, max {MAX_LEV:.0f}:1. "
             f"Kürzere Fenster + Rendite/Monat, weil der klassische SK-Grind zu langsam war._")
    L.append("")

    month_ledgers = {}
    for strat_name, label in VARIANTS:
        params = _frozen(strat_name, cfg)
        strat = get_strategy(strat_name)()
        L.append(f"## {label} — `{strat_name}`")
        L.append("")
        L.append("| Fenster | Trades | Freq/Wo | Treffer | Ø R:R | Rendite | **Rendite/Monat** | Max-DD | 6%-Limit | Funded |")
        L.append("|---|---|---|---|---|---|---|---|---|---|")
        for wlabel, wdays in WINDOWS.items():
            start = now - pd.Timedelta(days=wdays)
            led = build_ledger(df, start, strat, params, TF, cfg, MAX_LEV, risk_pct=RISK)
            s, ch = summarize(led), funded_challenge(led)
            if wlabel == "30 Tage":
                month_ledgers[strat_name] = led
            if not s:
                L.append(f"| {wlabel} | 0 | — | — | — | — | — | — | — | — |")
                continue
            per_month = s["total"] / wdays * 30
            freq = s["n"] / wdays * 7
            ok = "✅" if s["max_dd"] > -0.06 else "❌"
            L.append(f"| {wlabel} | {s['n']} | {freq:.1f} | {s['wr']:.0%} | {s['avg_R']:+.2f}R | "
                     f"{s['total']:+.1%} | **{per_month:+.1%}** | {s['max_dd']:.1%} | {ok} | {ch['outcome']} |")
            print(f"{strat_name} {wlabel}: {s['n']}Tr {s['total']:+.1%} ({per_month:+.1%}/Mo) "
                  f"DD {s['max_dd']:.1%} {ch['outcome']}")
        L.append("")

    L.append("## Trade-Ledger (30 Tage, je Variante)")
    L.append("")
    for strat_name, label in VARIANTS:
        led = month_ledgers.get(strat_name)
        L.append(f"### {label}")
        L.append("")
        if led is None or led.empty:
            L.append("_Keine Trades in 30 Tagen._")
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

    L.append("_Ziel: eine Version, die das +5%-Target in Wochen statt Monaten anpeilt, "
             "ohne die 6%-DD-Grenze zu reißen. Ein Asset/Fenster = Indikation, kein Beweis._")
    DOC.write_text("\n".join(L), encoding="utf-8")
    print("geschrieben:", DOC)


if __name__ == "__main__":
    main()
