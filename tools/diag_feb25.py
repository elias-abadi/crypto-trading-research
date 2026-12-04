"""Diagnose: warum verlieren einzelne Trades am 25.02. viel mehr als 0,25%?"""
import warnings
warnings.filterwarnings("ignore")
import pandas as pd

from src.agent.holdout import build_ledger
from src.config import load_config
from src.data.fetch import fetch_ohlcv
from src.strategies.registry import get_strategy

cfg = load_config()
PARAMS = {"weekly_span": 20, "swing_lb": 20, "fvg_max_age": 40, "sweep_lb": 20,
          "min_wick_atr": 0.5, "rr": 3.5, "er_trend": 0.4, "er_chop": 0.2}
MAJORS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
          "LINKUSDT", "AVAXUSDT"]
strat = get_strategy("smc_final")()

rows = []
for sym in MAJORS:
    df = fetch_ohlcv(sym, "8h", start="2021-01-01")
    led = build_ledger(df.loc[:pd.Timestamp("2026-04-04", tz="UTC")],
                       pd.Timestamp("2026-01-05", tz="UTC"), strat, PARAMS, "8h",
                       cfg, 1.0, risk_pct=0.0025)
    led["symbol"] = sym
    rows.append(led)

allt = pd.concat(rows)
allt["exit_day"] = pd.to_datetime(allt["exit_time"]).dt.date
allt["acct_impact"] = allt["pos_frac"] * allt["trade_ret"]

feb25 = allt[allt["exit_day"] == pd.Timestamp("2026-02-25").date()]
print("=== Trades mit Exit am 25.02.2026 ===")
print(feb25[["symbol", "side", "entry_px", "stop_px", "stop_frac", "pos_frac",
             "trade_ret", "r_multiple", "acct_impact"]].to_string(index=False))
print(f"\nSumme acct_impact: {feb25['acct_impact'].sum():+.2%}")
print(f"Ø stop_frac (geplantes 1R): {feb25['stop_frac'].mean():.2%}")
print(f"Ø |trade_ret| der Verlierer: {feb25[feb25['trade_ret']<0]['trade_ret'].mean():.2%}")
print(f"Ø r_multiple der Verlierer: {feb25[feb25['trade_ret']<0]['r_multiple'].mean():.2f}R")
print(f"\nWorst r_multiple gesamt (Jan-Apr): {allt['r_multiple'].min():.1f}R")
print("Verteilung r_multiple <=-2 (Slippage durch Stop):",
      (allt['r_multiple'] <= -2).sum(), "von", len(allt), "Trades")
