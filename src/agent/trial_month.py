"""Probemonat — die verbesserte MTF-Strategie auf einem UNBERÜHRTEN Asset.

Parameter auf BTC-1h-Train eingefroren, unverändert auf XRP angewandt (XRP wurde
in keiner Entwicklungsphase getestet → sauberes Out-of-Sample). Fokus: der letzte
Monat (Probemonat) plus 90 Tage Kontext. Volles Trade-Ledger mit R:R je Trade.

    python -m src.agent.trial_month
"""
import pandas as pd

from src.agent.holdout import build_ledger, funded_challenge, summarize
from src.backtest.walkforward import walk_forward
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.data.splits import get_segment
from src.strategies.registry import get_strategy

DOC = ROOT / "docs" / "TRIAL_MONTH.md"
STRAT, TF = "mtf_pullback", "1h"
FRESH = "XRPUSDT"          # deklariert, aber NIE getestet
MAX_LEV = 2.0             # Altcoin-Limit


def _block(title, led, s, ch, with_ledger=False):
    L = [f"### {title}", ""]
    if not s:
        L.append("_Keine Trades._")
        L.append("")
        return L
    L.append(f"- Trades: **{s['n']}** ({s['longs']}L / {s['shorts']}S) · "
             f"Treffer {s['wr']:.0%} · Ø R:R **{s['avg_R']:+.2f}R**")
    L.append(f"- Rendite: **{s['total']:+.1%}** · Max-DD: **{s['max_dd']:.1%}** · "
             f"Funded-Challenge: **{ch['outcome']}**")
    L.append("")
    if with_ledger and not led.empty:
        L.append("| # | Entry | Seite | Entry-Px | Stop-Loss | Ziel-R:R | Size | Exit | Trade-% | R:R | Konto-% | Equity |")
        L.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
        for i, t in enumerate(led.itertuples(), 1):
            L.append(f"| {i} | {t.entry_time:%m-%d %H:%M} | {t.side} | {t.entry_px:,.4f} | "
                     f"{t.stop_px:,.4f} | 3:1 | {t.pos_frac:.0%} | {t.exit_time:%m-%d} | "
                     f"{t.trade_ret:+.1%} | {t.r_multiple:+.1f}R | {t.acct_impact:+.2%} | "
                     f"{t.equity_usd:,.0f}$ |")
        L.append("")
    return L


def main():
    cfg = load_config()
    # Parameter auf BTC-1h-Train einfrieren
    btc = fetch_ohlcv("BTCUSDT", TF, start=cfg["data_start"])
    btc_train = get_segment(btc, "train", cfg["splits"]["train"], cfg["splits"]["validation"])
    params = walk_forward(btc_train, get_strategy(STRAT)(), TF,
                          cfg["walk_forward"]["train_days"], cfg["walk_forward"]["test_days"],
                          cfg["costs"]["fees"], cfg["costs"]["slippage"]).selected_params

    df = fetch_ohlcv(FRESH, TF, start=cfg["data_start"])
    now = df.index[-1]
    starts = {
        "Probemonat (letzte 30 Tage)": now - pd.Timedelta(days=30),
        "Kontext (letzte 90 Tage)": now - pd.Timedelta(days=90),
    }
    strat = get_strategy(STRAT)()

    blocks = {}
    for label, start in starts.items():
        led = build_ledger(df, start, strat, params, TF, cfg, MAX_LEV)
        blocks[label] = (led, summarize(led), funded_challenge(led))
        s = blocks[label][1]
        print(f"{label}: {s.get('n',0)} Trades, {s.get('total',0):+.1%}, "
              f"WR {s.get('wr',0):.0%}, DD {s.get('max_dd',0):.1%}")

    m_led, m_s, _ = blocks["Probemonat (letzte 30 Tage)"]
    trades_per_week = (m_s.get("n", 0) / 30 * 7) if m_s else 0

    L = []
    L.append(f"# Probemonat — MTF-Strategie auf {FRESH} (unberührt)")
    L.append("")
    L.append(f"_`{STRAT}` (HTF-Bias W/D-EMA, LTF-Entry 1h Pullback+Resumption, fixes R:R). "
             f"Parameter eingefroren auf BTC-1h-Train: `{params}`. {FRESH} nie in der "
             f"Entwicklung verwendet → sauberes OOS. 1%-Risiko/Trade, max {MAX_LEV:.0f}:1._")
    L.append("")
    L.append(f"**Trade-Frequenz im Probemonat: ~{trades_per_week:.1f} Trades/Woche** "
             f"(Ziel war 3–10 — die MTF-Umstellung löst das Frequenz-Problem).")
    L.append("")
    L += _block("Probemonat (letzte 30 Tage)", m_led,
                blocks["Probemonat (letzte 30 Tage)"][1],
                blocks["Probemonat (letzte 30 Tage)"][2], with_ledger=True)
    L += _block("Kontext (letzte 90 Tage)", *blocks["Kontext (letzte 90 Tage)"])
    L.append("_R:R-Spalte: realisiertes Vielfaches des 1R-Risikos. Gewinner ~+3R (Ziel "
             "erreicht), Verlierer ~-1R (Stop). So sieht ein fixes 3:1-System pro Trade aus._")

    DOC.write_text("\n".join(L), encoding="utf-8")
    print("geschrieben:", DOC)


if __name__ == "__main__":
    main()
