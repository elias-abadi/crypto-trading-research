"""Backtest wrapper around vectorbt. The agent orchestrates strategies and
parameters; the backtest mechanics come from the library.
"""
import numpy as np
import pandas as pd
import vectorbt as vbt

from src.metrics.core import max_drawdown, sharpe
from src.metrics.trades import compute_trade_stats
from src.strategies.base import Signals, Strategy
from src.strategies.indicators import atr as atr_ind

FREQ = {"15m": "15min", "30m": "30min", "1h": "1h", "4h": "4h",
        "8h": "8h", "12h": "12h", "1d": "1d"}
PERIODS_PER_YEAR = {"15m": 35040, "30m": 17520, "1h": 8760, "4h": 2190,
                    "8h": 1095, "12h": 730, "1d": 365}

TRADE_COLS = ["entry_time", "exit_time", "side", "entry_price",
              "exit_price", "return", "pnl"]


def _pick(df: pd.DataFrame, *names):
    for n in names:
        if n in df.columns:
            return df[n]
    return pd.Series([np.nan] * len(df))


def _extract_trades(pf) -> pd.DataFrame:
    """Single trades with entry/exit time: 'what & when' was traded."""
    rec = pf.trades.records_readable
    if len(rec) == 0:
        return pd.DataFrame(columns=TRADE_COLS)
    out = pd.DataFrame({
        "entry_time": _pick(rec, "Entry Timestamp", "Entry Index"),
        "exit_time": _pick(rec, "Exit Timestamp", "Exit Index"),
        "side": _pick(rec, "Direction"),
        "entry_price": _pick(rec, "Avg Entry Price"),
        "exit_price": _pick(rec, "Avg Exit Price"),
        "return": _pick(rec, "Return"),
        "pnl": _pick(rec, "PnL"),
    })
    return out.reset_index(drop=True)


def run_backtest(df: pd.DataFrame, strategy: Strategy, params: dict,
                 timeframe: str, fees: float = 0.001,
                 slippage: float = 0.0005) -> dict:
    """One backtest over the whole df. Returns metrics, bar returns and
    the single trades. Optional risk-management stops via the params
    'sl_stop'/'tp_stop' (fractions, e.g. 0.05 = 5%)."""
    sig: Signals = strategy.signals(df, params)
    kwargs = {}
    if sig.short_entries is not None:
        kwargs["short_entries"] = sig.short_entries.fillna(False)
        kwargs["short_exits"] = sig.short_exits.fillna(False)

    # Risk management. Priority: (1) structural stops from the signals
    # (trade-specific, e.g. SK), (2) ATR multiples, (3) fixed fractions.
    if sig.sl_stop is not None or sig.tp_stop is not None:
        if sig.sl_stop is not None:
            kwargs["sl_stop"] = sig.sl_stop.replace([np.inf, -np.inf], np.nan).fillna(10.0).to_numpy()
            # struct_trail: trail the structural stop (locks in profits during
            # the run -> addresses "was in profit, then ran into the stop"). The stop
            # starts at the structural level and then trails the high.
            if params.get("struct_trail"):
                kwargs["sl_trail"] = True
        # no_tp: no fixed distant target -> exit only via (trailing) stop
        # or bias exit. Directly tests the hypothesis "targets are too far".
        if sig.tp_stop is not None and not params.get("no_tp"):
            kwargs["tp_stop"] = sig.tp_stop.replace([np.inf, -np.inf], np.nan).fillna(10.0).to_numpy()
    elif params.get("sl_atr") or params.get("tp_atr"):
        a = atr_ind(df, int(params.get("atr_window", 14)))
        frac = (a / df["close"]).replace([np.inf, -np.inf], np.nan)
        if params.get("sl_atr"):
            kwargs["sl_stop"] = (float(params["sl_atr"]) * frac).to_numpy()
            if params.get("sl_trail"):
                kwargs["sl_trail"] = True  # trailing stop: locks in profits in a trend
        if params.get("tp_atr"):
            kwargs["tp_stop"] = (float(params["tp_atr"]) * frac).to_numpy()
    else:
        if params.get("sl_stop"):
            kwargs["sl_stop"] = float(params["sl_stop"])
        if params.get("tp_stop"):
            kwargs["tp_stop"] = float(params["tp_stop"])

    pf = vbt.Portfolio.from_signals(
        close=df["close"],
        entries=sig.entries.fillna(False),
        exits=sig.exits.fillna(False),
        fees=fees, slippage=slippage,
        init_cash=10_000, freq=FREQ[timeframe],
        **kwargs,
    )
    returns = pf.returns()
    ppy = PERIODS_PER_YEAR[timeframe]
    trades = _extract_trades(pf)
    stats = compute_trade_stats(trades)
    return {
        "returns": returns,
        "sharpe": sharpe(returns, ppy),
        "max_drawdown": max_drawdown(returns),
        "total_return": float(pf.total_return()),
        "n_trades": stats["n_trades"],
        "win_rate": stats["win_rate"],
        "trades": trades,
        "stats": stats,
    }
