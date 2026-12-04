"""Frisches-Pair-Test — die vereinte Strategie auf einem NIE berührten Coin.

Parameter werden auf BTC (Train) eingefroren und unverändert auf ein neues Pair
angewandt. Da dieser Coin in KEINER Entwicklungsphase verwendet wurde, ist seine
gesamte Historie sauberes Out-of-Sample — der ehrlichste verfügbare Test, ob der
Edge assetübergreifend generalisiert (kein Per-Coin-Tuning).

Fokus zusätzlich auf den jüngsten Zeitraum (ab Holdout-Start), der auch für BTC
der schwierige Test war (choppy Top + 2026-Crash).

    python -m src.agent.fresh_pair
"""
import pandas as pd

from src.agent.holdout import build_ledger, funded_challenge, summarize
from src.backtest.walkforward import walk_forward
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.data.splits import get_segment, split_bounds
from src.strategies.registry import get_strategy

DOC = ROOT / "docs" / "FRESH_PAIR_TEST.md"
STRAT, TF = "pa_tp_unified", "8h"
FRESH = "BNBUSDT"          # in der Symbol-Liste deklariert, aber NIE getestet
MAX_LEV = 2.0             # Breakout: Altcoins max 2:1


def _report(name, led, s, ch):
    L = [f"### {name}", ""]
    if not s:
        L.append("_Keine Trades._")
        return L
    L.append(f"- Trades: **{s['n']}** ({s['longs']}L / {s['shorts']}S) · "
             f"Treffer {s['wr']:.0%} · Ø R:R {s['avg_R']:+.2f}")
    L.append(f"- Rendite: **{s['total']:+.1%}** · Max-DD: **{s['max_dd']:.1%}**")
    L.append(f"- Funded-Challenge: **{ch['outcome']}** ({ch['reason']})")
    L.append("")
    return L


def main():
    cfg = load_config()

    # 1) Parameter auf BTC-Train einfrieren (kein Tuning auf dem frischen Pair)
    btc = fetch_ohlcv("BTCUSDT", TF, start=cfg["data_start"])
    btc_train = get_segment(btc, "train", cfg["splits"]["train"], cfg["splits"]["validation"])
    params = walk_forward(btc_train, get_strategy(STRAT)(), TF,
                          cfg["walk_forward"]["train_days"], cfg["walk_forward"]["test_days"],
                          cfg["costs"]["fees"], cfg["costs"]["slippage"]).selected_params

    # 2) Auf das frische Pair anwenden — gesamte Historie + jüngster Zeitraum
    df = fetch_ohlcv(FRESH, TF, start=cfg["data_start"])
    full_start = df.index[0]
    recent_start = split_bounds(btc, cfg["splits"]["train"], cfg["splits"]["validation"])["holdout"][0]

    strat = get_strategy(STRAT)()
    led_full = build_ledger(df, full_start, strat, params, TF, cfg, MAX_LEV)
    led_recent = build_ledger(df, recent_start, strat, params, TF, cfg, MAX_LEV)

    s_full, ch_full = summarize(led_full), funded_challenge(led_full)
    s_rec, ch_rec = summarize(led_recent), funded_challenge(led_recent)
    led_full.to_csv(ROOT / "docs" / f"fresh_{FRESH}_{TF}_full.csv", index=False)

    print(f"{FRESH} {TF} FULL: {s_full.get('n',0)} Trades, {s_full.get('total',0):+.1%}, "
          f"DD {s_full.get('max_dd',0):.1%} -> {ch_full['outcome']}")
    print(f"{FRESH} {TF} RECENT: {s_rec.get('n',0)} Trades, {s_rec.get('total',0):+.1%}, "
          f"DD {s_rec.get('max_dd',0):.1%} -> {ch_rec['outcome']}")

    L = []
    L.append(f"# Frisches-Pair-Test — vereinte Strategie auf {FRESH}")
    L.append("")
    L.append(f"_`{STRAT}`, Parameter eingefroren auf BTC-Train (kein Per-Coin-Tuning): "
             f"`{params}`. {FRESH} wurde in KEINER Entwicklungsphase verwendet → gesamte "
             f"Historie ist sauberes Out-of-Sample. 1%-Risiko/Trade, SL-Pflicht, max "
             f"{MAX_LEV:.0f}:1 (Altcoin-Limit)._")
    L.append("")
    L.append("## Ergebnis")
    L.append("")
    L += _report(f"Gesamte Historie ({full_start.date()} → heute)", led_full, s_full, ch_full)
    L += _report(f"Jüngster Zeitraum ({recent_start.date()} → heute) — der schwierige "
                 f"choppy/Crash-Abschnitt", led_recent, s_rec, ch_rec)

    L.append("## Trade-Ledger (jüngster Zeitraum)")
    L.append("")
    if led_recent.empty:
        L.append("_Keine Trades im jüngsten Zeitraum (Chop-Filter/Regime-Gate blieb zu)._")
    else:
        L.append("| # | Entry | Seite | Entry-Px | Stop-Loss | Size | Exit | Trade-% | R:R | Konto-% | Equity |")
        L.append("|---|---|---|---|---|---|---|---|---|---|---|")
        for i, t in enumerate(led_recent.itertuples(), 1):
            L.append(f"| {i} | {t.entry_time:%y-%m-%d} | {t.side} | {t.entry_px:,.2f} | "
                     f"{t.stop_px:,.2f} | {t.pos_frac:.0%} | {t.exit_time:%y-%m-%d} | "
                     f"{t.trade_ret:+.1%} | {t.r_multiple:+.1f}R | {t.acct_impact:+.2%} | "
                     f"{t.equity_usd:,.0f}$ |")
    L.append("")
    L.append("_Hinweis: Ein einzelnes frisches Pair ist eine Indikation, kein Beweis. "
             "Der Goldstandard bleibt echtes Forward-Paper-Trading._")

    DOC.write_text("\n".join(L), encoding="utf-8")
    print("geschrieben:", DOC)


if __name__ == "__main__":
    main()
