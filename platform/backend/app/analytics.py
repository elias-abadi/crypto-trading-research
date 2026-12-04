"""Quant analytics: metrics on a log-return basis (hedge-fund standard).

Computes, from the (exit-sorted) trade records of a backtest, the
metrics a quant desk wants to see:

- Sharpe / Sortino (annualised over trades/year, from log returns)
- CAGR, annualised volatility, Calmar (CAGR / |MaxDD|)
- Max drawdown + longest underwater duration (days to a new equity high)
- Expectancy in R multiples (trade_ret / risk_frac) + R distribution (histogram)
- Win/loss streaks, exposure (time in market), trades/year, avg holding time
- Monthly returns (compounded per calendar month, UTC) for the heatmap

Log returns instead of simple returns: additive aggregation, correct
compounding statistics, robust against outlier distortion when annualising.

For very short periods (<14 days) annualisation is clamped to 14 days
so that no absurd Sharpe/CAGR values appear.
"""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import datetime, timezone

_MIN_YEARS = 14 / 365.25          # Annualisierungs-Klemme
_R_LO, _R_HI, _R_STEP = -3.0, 5.0, 0.5


def compute(recs_exit: list[dict], risk: float, lev: float,
            start_balance: float) -> dict | None:
    """recs_exit: sorted by exit_time; fields symbol, entry_time, exit_time,
    trade_ret (net), risk_frac. -> analytics dict or None (no trades)."""
    if not recs_exit:
        return None

    n = len(recs_exit)
    pnls: list[float] = []          # equity share per trade (with sizing)
    logs: list[float] = []          # log returns per trade
    rmult: list[float] = []         # R multiples (return / risk)
    durations: list[float] = []     # holding time in hours

    equity = peak = start_balance
    peak_time = recs_exit[0]["exit_time"]
    maxdd = 0.0
    max_uw_days = 0.0               # laengste Underwater-Phase
    monthly: dict[str, float] = defaultdict(float)   # ym -> sum of log returns

    streak = best_win_streak = best_loss_streak = 0
    prev_win: bool | None = None

    for r in recs_exit:
        pos = min(risk / max(r["risk_frac"], 1e-4), lev)
        f = pos * r["trade_ret"]
        f = max(f, -0.9999)                          # guard: log of <=0
        pnls.append(f)
        lg = math.log1p(f)
        logs.append(lg)
        rmult.append(r["trade_ret"] / max(r["risk_frac"], 1e-4))
        durations.append((r["exit_time"] - r["entry_time"]) / 3600)

        equity *= (1 + f)
        if equity > peak:
            peak = equity
            peak_time = r["exit_time"]
        else:
            max_uw_days = max(max_uw_days, (r["exit_time"] - peak_time) / 86400)
        maxdd = min(maxdd, equity / peak - 1)

        ym = datetime.fromtimestamp(r["exit_time"], tz=timezone.utc).strftime("%Y-%m")
        monthly[ym] += lg

        win = r["trade_ret"] > 0
        if win == prev_win:
            streak += 1
        else:
            streak = 1
            prev_win = win
        if win:
            best_win_streak = max(best_win_streak, streak)
        else:
            best_loss_streak = max(best_loss_streak, streak)

    # ---- Zeitbasis ----
    span_sec = max(recs_exit[-1]["exit_time"] - recs_exit[0]["entry_time"], 1)
    years = max(span_sec / (365.25 * 86400), _MIN_YEARS)
    tpy = n / years                                   # trades per year

    # ---- Momente (Log-Returns) ----
    mean_l = sum(logs) / n
    var_l = sum((x - mean_l) ** 2 for x in logs) / (n - 1) if n > 1 else 0.0
    std_l = math.sqrt(var_l)
    downside = [x for x in logs if x < 0]
    dvar = sum(x * x for x in downside) / n if downside else 0.0
    dstd = math.sqrt(dvar)

    sharpe = round(mean_l / std_l * math.sqrt(tpy), 2) if std_l > 0 else None
    sortino = round(mean_l / dstd * math.sqrt(tpy), 2) if dstd > 0 else None
    cagr = math.exp(sum(logs) / years) - 1
    vol_ann = std_l * math.sqrt(tpy)
    calmar = round(cagr / abs(maxdd), 2) if maxdd < 0 else None

    # ---- R-Statistik ----
    wins_r = [x for x in rmult if x > 0]
    loss_r = [x for x in rmult if x <= 0]
    expectancy_r = sum(rmult) / n

    # ---- Exposure ----
    exposure = min(sum(durations) * 3600 / span_sec, 9.99)   # >1 = ueberlappend (Portfolio)

    # ---- R-Histogramm ----
    nbins = int((_R_HI - _R_LO) / _R_STEP)
    counts = [0] * nbins
    for x in rmult:
        i = int((min(max(x, _R_LO), _R_HI - 1e-9) - _R_LO) / _R_STEP)
        counts[i] += 1
    histogram = [{"x0": round(_R_LO + i * _R_STEP, 1),
                  "x1": round(_R_LO + (i + 1) * _R_STEP, 1),
                  "n": c} for i, c in enumerate(counts)]

    # ---- Monats-Returns (Log -> einfach) ----
    monthly_ret = {ym: round((math.exp(v) - 1) * 100, 2) for ym, v in sorted(monthly.items())}

    return {
        "sharpe": sharpe,
        "sortino": sortino,
        "cagr_pct": round(cagr * 100, 2),
        "vol_ann_pct": round(vol_ann * 100, 2),
        "calmar": calmar,
        "max_dd_pct": round(maxdd * 100, 2),
        "max_underwater_days": round(max_uw_days, 1),
        "expectancy_r": round(expectancy_r, 2),
        "avg_win_r": round(sum(wins_r) / len(wins_r), 2) if wins_r else 0.0,
        "avg_loss_r": round(sum(loss_r) / len(loss_r), 2) if loss_r else 0.0,
        "best_trade_r": round(max(rmult), 2),
        "worst_trade_r": round(min(rmult), 2),
        "win_streak": best_win_streak,
        "loss_streak": best_loss_streak,
        "exposure_pct": round(exposure * 100, 1),
        "trades_per_year": round(tpy, 1),
        "avg_duration_h": round(sum(durations) / n, 1),
        "trades": n,
        "log_basis": True,                      # marker: log-return basis
        "histogram": histogram,
        "monthly": monthly_ret,
    }
