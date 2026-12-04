# Holdout test: the final check on unseen data

The locked holdout was opened **once** (audited in `holdout_access`) for two candidates frozen beforehand. They were not tuned afterwards; the result stands as it is.

## Setup

- **Data window:** 2025-05-27 → 2026-07-03, never seen in train or validation
- **Account:** 5,000 USD · **risk per trade:** 1 % with a mandatory stop · **rules:** +5 % target, 6 % max drawdown, 4 % daily loss
- **Sizing:** position size = 1 % risk ÷ stop distance; ATR trailing stop. R:R = realised multiple of the initial 1R risk.
- **Frozen parameters:** `atr_window 14, daily_span 20, weekly_span 20, sl_atr 3.0, trailing stop`. The second candidate adds a 200-day regime filter and a weekly EMA falling for 3 weeks as the short condition.

## Result

| Candidate | Role | Trades (L/S) | Hit rate | Avg R:R | Return | Max DD | Funded challenge |
|---|---|---|---|---|---|---|---|
| `pa_trend_pocket` BTCUSDT 8h | primary, long-only, cleanly validated | 22 (22/0) | 18 % | −0.08 | −1.7 % | −2.5 % | **open** (period ended before target or breach) |
| `pa_tp_bear_slope` BTCUSDT 8h | secondary, long + short | 41 (21/20) | 17 % | +0.01 | +0.1 % | −3.7 % | **open** (period ended before target or breach) |

## Reading

- The strategy that made +93 % out of sample on validation only **broke even** on the holdout. The backtest edge did not survive.
- Risk management held: no trade lost much more than 1R, and the drawdown stayed well below the 6 % limit.
- Most losses came from choppy, trendless phases (19 % hit rate there vs. 38 % in trends). That finding led to the chop filter, the hard-enforced stop and the confluence strategy described in the [README](../README.md).

This is the result the method is built for: it caught the self-deception before any money was at risk.
