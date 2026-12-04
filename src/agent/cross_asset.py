"""Cross-Asset-Robustheitstest — ist der Edge echt oder war ADA Glück?

Die EXAKT eingefrorene Strategie (BTC-Train-Params, kein Per-Coin-Tuning) auf
mehreren nie berührten Assets, bei 0,5% Risiko/Trade. Entscheidungsregel:
Wenn die Mehrheit der frischen Assets positiv ist UND der Drawdown unter dem
6%-Limit bleibt, ist der Edge robust — sonst war ADA ein Ausreißer.

    python -m src.agent.cross_asset
"""
import pandas as pd

from src.agent.holdout import build_ledger, funded_challenge, summarize
from src.backtest.walkforward import walk_forward
from src.config import ROOT, load_config
from src.data.fetch import fetch_ohlcv
from src.data.splits import get_segment
from src.strategies.registry import get_strategy

DOC = ROOT / "docs" / "CROSS_ASSET.md"
RISK = 0.005
MAX_LEV = 2.0
TF = "1h"
STRATS = ["mtf_pullback", "sk_sequence"]
# ADA = Referenz (schon getestet), Rest = neu/unberührt
ASSETS = ["ADAUSDT", "LINKUSDT", "AVAXUSDT", "DOGEUSDT"]


def _frozen(strat_name, cfg):
    btc = fetch_ohlcv("BTCUSDT", TF, start=cfg["data_start"])
    train = get_segment(btc, "train", cfg["splits"]["train"], cfg["splits"]["validation"])
    return walk_forward(train, get_strategy(strat_name)(), TF,
                        cfg["walk_forward"]["train_days"], cfg["walk_forward"]["test_days"],
                        cfg["costs"]["fees"], cfg["costs"]["slippage"]).selected_params


def main():
    cfg = load_config()
    L = ["# Cross-Asset-Robustheitstest — 0,5% Risiko, frische Assets", ""]
    L.append(f"_Eingefrorene BTC-Train-Parameter, angewandt auf {len(ASSETS)} Assets ohne "
             f"Per-Coin-Tuning. {RISK:.1%} Risiko/Trade, max {MAX_LEV:.0f}:1, Zeitraum 180 "
             f"Tage. Frage: generalisiert der Edge, oder war ADA Glück?_")
    L.append("")

    for strat_name in STRATS:
        params = _frozen(strat_name, cfg)
        strat = get_strategy(strat_name)()
        L.append(f"## `{strat_name}`")
        L.append("")
        L.append("| Asset | Trades | Treffer | Ø R:R | Rendite (180T) | Max-DD | 6%-Limit | Funded |")
        L.append("|---|---|---|---|---|---|---|---|")
        pos, in_limit, passed, n = 0, 0, 0, 0
        for sym in ASSETS:
            df = fetch_ohlcv(sym, TF, start=cfg["data_start"])
            start = df.index[-1] - pd.Timedelta(days=180)
            led = build_ledger(df, start, strat, params, TF, cfg, MAX_LEV, risk_pct=RISK)
            s, ch = summarize(led), funded_challenge(led)
            n += 1
            if not s:
                L.append(f"| {sym} | 0 | — | — | — | — | — | — |")
                continue
            ok_limit = s["max_dd"] > -0.06
            pos += s["total"] > 0
            in_limit += ok_limit
            passed += ch["outcome"] == "PASS"
            L.append(f"| {sym} | {s['n']} | {s['wr']:.0%} | {s['avg_R']:+.2f}R | "
                     f"{s['total']:+.1%} | {s['max_dd']:.1%} | {'✅' if ok_limit else '❌'} | "
                     f"{ch['outcome']} |")
            print(f"{strat_name} {sym}: {s['total']:+.1%}, DD {s['max_dd']:.1%}, {ch['outcome']}")
        L.append("")
        L.append(f"**Bilanz {strat_name}:** {pos}/{n} positiv · {in_limit}/{n} DD im 6%-Limit · "
                 f"{passed}/{n} Funded-PASS.")
        L.append("")

    L.append("## Lesart")
    L.append("")
    L.append("- **≥ 3/4 positiv + DD im Limit** → robuster Edge, reif für Forward-Paper.")
    L.append("- **Gemischt (~2/4)** → dünner, regime-/asset-abhängiger Edge. Überlebt (DD "
             "im Limit), aber kein verlässlicher Profit.")
    L.append("- **≤ 1/4 positiv** → ADA war Glück; der Edge ist nicht robust.")
    L.append("")
    L.append("_Ein 180-Tage-Fenster pro Asset. Der finale Schiedsrichter bleibt echtes "
             "Forward-Paper über die kommenden Wochen._")

    DOC.write_text("\n".join(L), encoding="utf-8")
    print("geschrieben:", DOC)


if __name__ == "__main__":
    main()
