"""Portfolio-Backtest des Multi-Asset-Fonds.

    Bar-Rendite = SUM_i w_i(t-1) * r_i(t)
    Kosten      = SUM_i |dw_i| * kosten(assetklasse_i)

Zwei Punkte, die den Unterschied zwischen ehrlich und geschoent ausmachen:

1. **Verzoegerung.** Gewichte werden mit `shift(1)` angewendet. Die Preise tragen
   ohnehin schon einen Ausfuehrungs-Lag (siehe prices_yf), das hier ist die
   zweite Absicherung auf Portfolio-Ebene.

2. **Kosten je Assetklasse.** Krypto kostet das Fuenffache eines Anleihen-ETF.
   Ein pauschaler Satz wuerde entweder Krypto subventionieren oder Anleihen
   bestrafen — bei monatlichem Rebalancing ueber 1000 Namen summiert sich das
   zum groessten Einzelposten.

Benchmarks sind Pflicht, nicht Zierde: eine Sharpe von 0.4 ist bedeutungslos,
solange 60/40 im selben Zeitraum 0.8 macht.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from src.fund.committee import run_committee
from src.fund.desks.base import DESKS, Desk
from src.fund.metrics import max_drawdown, sharpe
from src.fund.risk import RiskLimits
from src.fund.session import PanelSession
from src.fund.universe import UniverseConfig, load_universe

TRADING_DAYS = 252


@dataclass
class BacktestResult:
    equity: pd.Series
    returns: pd.Series
    weights: pd.DataFrame
    sharpe: float
    max_drawdown: float
    total_return: float
    cagr: float
    n_rebalances: int
    avg_gross: float
    avg_positions: float
    total_turnover: float
    cost_drag: float
    by_class: dict = field(default_factory=dict)
    benchmarks: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


def _bench(returns: pd.Series, name: str) -> dict:
    r = returns.dropna()
    if r.empty:
        return {}
    return {"total_return": float((1 + r).prod() - 1),
            "sharpe": sharpe(r, TRADING_DAYS),
            "max_drawdown": max_drawdown(r)}


def run_backtest(session: PanelSession, date_from: str, date_to: str,
                 step: str = "1ME", weights: dict[str, float] | None = None,
                 limits: RiskLimits | None = None, desks: list[Desk] | None = None,
                 min_strength: float = 0.05, cfg: UniverseConfig | None = None,
                 progress: bool = True) -> BacktestResult:
    cfg = cfg or load_universe()
    limits = limits or RiskLimits()
    weights = weights or {name: 1.0 for name in DESKS}
    notes: list[str] = []

    dates = session.rebalance_dates(date_from, date_to, step)
    if not len(dates):
        raise ValueError("keine Rebalance-Termine (Holdout-Riegel?)")

    targets: dict[pd.Timestamp, dict[str, float]] = {}
    gross_log, pos_log, class_log = [], [], []
    for i, ts in enumerate(dates, 1):
        panel = session.panel(ts)
        proposal = run_committee(panel, cfg, weights, limits, desks, min_strength)
        targets[panel.as_of] = proposal.weights()
        gross_log.append(proposal.book["gross"])
        pos_log.append(proposal.book["n_positions"])
        class_log.append(proposal.book.get("by_class", {}))
        if progress and (i % 10 == 0 or i == len(dates)):
            print(f"    ... {i}/{len(dates)}  {ts.date()}  brutto "
                  f"{proposal.book['gross']:.0%}  {proposal.book['n_positions']} Pos.")

    close = session.builder.features["close"]
    first, last = min(targets), max(targets)
    span = close.loc[(close.index >= first) & (close.index <= last)]
    asset_ret = span.pct_change().fillna(0.0)

    target_df = pd.DataFrame.from_dict(targets, orient="index")
    target_df = target_df.reindex(columns=asset_ret.columns).fillna(0.0)
    held = target_df.reindex(span.index.union(target_df.index)).ffill()
    held = held.reindex(span.index).fillna(0.0)

    effective = held.shift(1).fillna(0.0)
    gross_ret = (effective * asset_ret).sum(axis=1)

    # Kosten je Assetklasse auf den tatsaechlichen Gewichtswechsel.
    classes = {a.asset_id: a.asset_class for a in session.universe}
    cost_vec = pd.Series({c: cfg.cost(classes.get(c, "equity"))
                          for c in effective.columns})
    turnover_by_asset = effective.diff().abs().fillna(0.0)
    costs = turnover_by_asset.mul(cost_vec, axis=1).sum(axis=1)
    net_ret = gross_ret - costs

    equity = (1 + net_ret).cumprod()
    years = max((span.index[-1] - span.index[0]).days / 365.25, 1e-9)
    total = float(equity.iloc[-1] - 1) if len(equity) else 0.0

    benchmarks = {}
    if "ETF:SPY" in asset_ret.columns:
        benchmarks["SPY Buy&Hold"] = _bench(asset_ret["ETF:SPY"], "SPY")
        if "ETF:IEF" in asset_ret.columns:
            benchmarks["60/40 (SPY/IEF)"] = _bench(
                0.6 * asset_ret["ETF:SPY"] + 0.4 * asset_ret["ETF:IEF"], "60/40")
    etf_cols = [c for c in asset_ret.columns if c.startswith("ETF:")]
    if etf_cols:
        benchmarks["ETF-Kern gleichgewichtet"] = _bench(
            asset_ret[etf_cols].mean(axis=1), "eq")

    class_avg: dict[str, float] = {}
    for entry in class_log:
        for k, v in entry.items():
            class_avg[k] = class_avg.get(k, 0.0) + v
    class_avg = {k: round(v / len(class_log), 4) for k, v in sorted(class_avg.items())}

    return BacktestResult(
        equity=equity, returns=net_ret, weights=held,
        sharpe=sharpe(net_ret, TRADING_DAYS),
        max_drawdown=max_drawdown(net_ret),
        total_return=total,
        cagr=float((1 + total) ** (1 / years) - 1) if total > -1 else -1.0,
        n_rebalances=len(dates),
        avg_gross=float(np.mean(gross_log)) if gross_log else 0.0,
        avg_positions=float(np.mean(pos_log)) if pos_log else 0.0,
        total_turnover=float(turnover_by_asset.sum().sum()),
        cost_drag=float(costs.sum()),
        by_class=class_avg, benchmarks=benchmarks, notes=notes)
