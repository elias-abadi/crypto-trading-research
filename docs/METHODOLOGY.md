# Methodology

## Research question

Not "build a profitable bot", but: **does a systematic search agent that tests many crypto strategies find a real edge, or does it only produce overfitted results that collapse out of sample?**

A bot that makes 300 % in a backtest is trivial to build and almost always worthless. The value of this project is in proving whether a result is real, and in the discipline that enforces it.

## The core problem: data snooping

Test enough strategies, timeframes and parameters and something *will* look good in a backtest by pure chance (the multiple-comparison problem). The more you test, the more certain the false alarm. The whole architecture exists to prevent that and to make it measurable.

## Four lines of defence

**1. Fixed search space.** Strategies, timeframes and parameter grids are set *before* testing ([config/search_space.yaml](../config/search_space.yaml)) and never extended on the fly. That keeps the number of trials countable, which the statistical correction in point 4 needs.

| Family | Idea | Examples |
|---|---|---|
| Trend | follow trends | EMA cross, pullback, TrendPocket |
| Mean reversion | fade extremes | Bollinger z-score, RSI |
| Breakout | ride breakouts | Donchian |
| Volatility | compression → expansion | volatility squeeze |
| Composite | regime switch | efficiency-ratio switch |
| Price action / SMC | structure instead of indicators | Fibonacci golden pocket, multi-timeframe EMAs, order blocks, fair value gaps |

**2. Strict data split.** Chronological: **train 60 % / validation 20 % / holdout 20 %.**
- Train: the agent picks parameters here (walk-forward).
- Validation: **exactly one** pass per candidate, no re-optimisation.
- Holdout: technically **locked** (`get_segment` raises without an explicit flag), every access is audited, and it is opened **once**, at the end, for the final candidates.

**3. Walk-forward instead of a single backtest.** Rolling windows of 120 days train → 30 days test. In each window the best combination is chosen on the train part and measured on the following, unseen test part. Together the test parts form a real out-of-sample curve, which penalises strategies that only work in one market phase.

**4. Overfitting gates.** Every candidate has to survive a chain of gates:

1. **At least 30 trades.** Fewer is statistically meaningless.
2. **Out-of-sample Sharpe > 0.**
3. **Parameter sensitivity ±10 %.** A small parameter change must not make performance collapse.
4. **Deflated Sharpe ratio ≥ 0.90** (Bailey & López de Prado 2014). It corrects the Sharpe for the **total number of combinations ever tested**, so the bar rises with every trial. Failed runs count too.
5. **Validation pass**, run once.

## Why failed runs matter

A rejected run is not wasted. It correctly raises the deflated-Sharpe bar for every later run, and it documents what does *not* work, the most valuable and most often hidden part of trading research. Every run, pass or fail, produces a full artifact with the hypothesis, the parameter space, the choice per fold, every gate decision and the complete trade list.

## Costs and data

Binance public OHLCV, cached as Parquet. Backtest costs: 0.10 % fees + 0.05 % slippage per side. All runs are stored in SQLite (`db/runs.db`).

## Outcome

The first strategy that passed every gate (TrendPocket, +93 % out of sample on validation) only broke even on the locked holdout: see [HOLDOUT_RESULT.md](HOLDOUT_RESULT.md). That result led to the later work on structural entries, a hard-enforced stop and the confluence strategy described in the [README](../README.md).
