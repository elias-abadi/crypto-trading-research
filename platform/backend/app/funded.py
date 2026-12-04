"""Funded / prop-firm simulation.

Evaluates the (exit-sorted) trades of a backtest against a
prop-firm rulebook (Breakout-style):

- Profit target   : the account passes as soon as equity >= balance*(1+profit_target).
- Max drawdown    : trailing (from the peak) OR static (from the start) -> breach = fail.
- Daily loss limit: per UTC trading day (boundary reset_hour_utc, Breakout 00:30 UTC);
                    if equity falls intraday below day_start*(1-daily_loss) -> fail.
- Leverage caps   : position size per trade capped by asset class
                    (major = BTC/ETH, otherwise the altcoin limit). This changes the
                    equity path compared to the pure research curve.

The first event to occur (breach or target) decides the outcome.
"""
from __future__ import annotations

import math

from . import config


def _lev_cap(symbol: str, lev_major: float, lev_alt: float) -> float:
    return lev_major if symbol.upper() in config.FUNDED_MAJORS else lev_alt


def evaluate(recs_exit: list[dict], params: dict, agent_risk: float) -> dict:
    """recs_exit: trade records sorted by exit_time with
    symbol, risk_frac, trade_ret, exit_time. -> funded verdict dict.
    """
    balance = float(params.get("balance", 5000.0))
    profit_target = float(params.get("profit_target", 0.08))
    max_dd = float(params.get("max_drawdown", 0.06))
    daily_loss = float(params.get("daily_loss", 0.04))
    reset_hour = float(params.get("reset_hour_utc", 0.5))
    trailing = bool(params.get("trailing_dd", True))
    lev_major = float(params.get("lev_major", 5.0))
    lev_alt = float(params.get("lev_alt", 2.0))

    reset_off = reset_hour * 3600.0
    target_equity = balance * (1 + profit_target)

    equity = peak = balance
    max_dd_actual = 0.0
    worst_day = 0.0
    cur_day = None
    day_start = balance
    days = set()

    curve = [{"time": recs_exit[0]["exit_time"] if recs_exit else 0,
              "value": round(balance, 2)}]
    outcome, breach, breach_time = "open", None, None

    for r in recs_exit:
        # determine the trading day (boundary at reset_hour UTC)
        day = math.floor((r["exit_time"] - reset_off) / 86400.0)
        if day != cur_day:
            cur_day = day
            day_start = equity          # equity at the start of the day (before this trade)
        days.add(day)

        # position size with the funded leverage cap. Combined trades bring their
        # own agent risk (r["risk"]), otherwise agent_risk applies globally.
        lev = _lev_cap(r["symbol"], lev_major, lev_alt)
        pos = min(float(r.get("risk", agent_risk)) / max(r["risk_frac"], 1e-4), lev)
        equity *= (1 + pos * r["trade_ret"])
        peak = max(peak, equity)
        if curve and curve[-1]["time"] == r["exit_time"]:
            curve[-1] = {"time": r["exit_time"], "value": round(equity, 2)}
        else:
            curve.append({"time": r["exit_time"], "value": round(equity, 2)})

        # Kennzahlen
        dd = (equity / peak - 1) if trailing else (equity / balance - 1)
        max_dd_actual = min(max_dd_actual, dd)
        day_ret = equity / day_start - 1
        worst_day = min(worst_day, day_ret)

        if outcome != "open":
            continue

        # 1) Drawdown-Breach
        if dd <= -max_dd:
            outcome, breach, breach_time = "failed", "max_drawdown", r["exit_time"]
            continue
        # 2) Daily-Loss-Breach
        if day_ret <= -daily_loss:
            outcome, breach, breach_time = "failed", "daily_loss", r["exit_time"]
            continue
        # 3) Profit-Target erreicht
        if equity >= target_equity:
            outcome, breach, breach_time = "passed", "profit_target", r["exit_time"]

    return {
        "balance": round(balance, 2),
        "profit_target_pct": round(profit_target * 100, 2),
        "max_dd_pct": round(max_dd * 100, 2),
        "daily_loss_pct": round(daily_loss * 100, 2),
        "reset_hour_utc": reset_hour,
        "trailing_dd": trailing,
        "lev_major": lev_major,
        "lev_alt": lev_alt,
        "outcome": outcome,                         # passed | failed | open
        "breach": breach,                           # profit_target | max_drawdown | daily_loss | None
        "breach_time": breach_time,
        "target_equity": round(target_equity, 2),
        "end_equity": round(equity, 2),
        "end_return_pct": round((equity / balance - 1) * 100, 2),
        "max_dd_actual_pct": round(max_dd_actual * 100, 2),
        "worst_day_pct": round(worst_day * 100, 2),
        "days_traded": len(days),
        "trades": len(recs_exit),
        "curve": curve,
    }


def campaign(recs_exit: list[dict], params: dict, agent_risk: float,
             start_every_days: int = 30) -> dict:
    """Challenge campaign: the same trade history, many start dates.

    A real prop challenge starts on a given date and ENDS at the
    target or a breach. A single long backtest window underestimates
    the pass chance (trailing DD over years); the honest metric is:
    how often does the strategy pass if the challenge is started at the beginning
    of every month in the period? -> pass_rate, median duration, fail reasons.
    """
    if not recs_exit:
        return {"windows": 0}
    t0, t1 = recs_exit[0]["exit_time"], recs_exit[-1]["exit_time"]
    step = start_every_days * 86400
    outcomes: list[dict] = []
    start = t0
    while start <= t1 - step:                       # skip the last starts without data
        subset = [r for r in recs_exit if r["exit_time"] >= start]
        if len(subset) < 5:
            break
        res = evaluate(subset, {**params, "campaign": None}, agent_risk)
        dur = ((res["breach_time"] or subset[-1]["exit_time"]) - start) / 86400.0
        outcomes.append({"start": start, "outcome": res["outcome"],
                         "breach": res["breach"], "days": round(dur, 1)})
        start += step
    n = len(outcomes)
    passed = [o for o in outcomes if o["outcome"] == "passed"]
    failed = [o for o in outcomes if o["outcome"] == "failed"]
    fail_reasons: dict = {}
    for o in failed:
        fail_reasons[o["breach"]] = fail_reasons.get(o["breach"], 0) + 1
    pd_days = sorted(o["days"] for o in passed)
    return {
        "windows": n,
        "passed": len(passed),
        "failed": len(failed),
        "open": n - len(passed) - len(failed),
        "pass_rate_pct": round(len(passed) / n * 100, 1) if n else None,
        "median_days_to_pass": pd_days[len(pd_days) // 2] if pd_days else None,
        "fail_reasons": fail_reasons,
        "outcomes": outcomes,
    }
