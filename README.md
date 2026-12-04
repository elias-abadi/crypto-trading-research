# Crypto Trading Research Agent

**Can an autonomous agent find a real trading edge in crypto, or does it only overfit?**

This is a two-month research project. I designed the hypotheses and brought in the market knowledge, and the agent (built with Claude Code) ran the tests and kept the records. The question was never "build a bot that makes 300 % in a backtest", which is easy and almost always worthless. It was whether a result survives data the agent has never seen, and the project is built to enforce that discipline.

![Research summary: 15 iterations, 13 test windows, 1,356 trades](docs/screenshots/journey-top.png)

## Result in short

- **Textbook strategies fail.** EMA crosses, RSI, Bollinger and Donchian were all rejected. Without risk management they lost 60–95 % at their worst point.
- **The first good backtest broke on unseen data.** A trend strategy passed validation with +93 % out of sample, then only broke even on the locked holdout. The method did its job: it caught the self-deception.
- **A human check found an engine bug.** "Four trades at 0.25 % risk cannot lose 5.6 %." The backtester underestimated losses by up to 10×. After the fix, stops are hard-enforced and every loss is capped at 1R.
- **Final strategy:** multi-timeframe trend filter, a regime filter (efficiency ratio), a confluence score for entries (Fibonacci golden pocket, support/resistance, EMA stack, volume point of control), a fixed 3:1 reward-to-risk target and 0.25 % risk per trade.
- **Track record across 13 independent 90-day windows (2021–2026):** it passed the prop-firm challenge (+5 % target, −6 % max drawdown) in 7 of 13 windows and never blew up the account. It ran 1,356 trades at a 26 % hit rate.
- **Honest conclusion:** there is no universal edge. There is a narrow edge that only works in crypto; the same rules showed no edge on indices, forex or commodities. It survives every market regime but passes only about half the time.

![Return per 90-day window: green = passed, yellow = survived](docs/screenshots/track-record.png)

## How overfitting is prevented

| Safeguard | What it does |
|---|---|
| Fixed search space | Strategies, timeframes and parameter grids are fixed *before* testing ([config/search_space.yaml](config/search_space.yaml)), so the number of trials stays countable. |
| Chronological split 60/20/20 | Train, then exactly one validation pass per candidate. The holdout is technically locked: reading it without an explicit flag raises an error, and every access is audited. |
| Walk-forward | Rolling 120-day train and 30-day test windows. Parameters are chosen on one window and measured on the next, unseen one. |
| Gate chain | At least 30 trades → out-of-sample Sharpe > 0 → stable under ±10 % parameter changes → **Deflated Sharpe ≥ 0.90** (Bailey & López de Prado). The deflated Sharpe accounts for *every* combination ever tried, failed runs included. |
| Everything logged | Every run, rejections included, is stored in SQLite. |

The full write-up is in [docs/METHODOLOGY.md](docs/METHODOLOGY.md) (German), and the step-by-step results are in [docs/RESULTS_OVERVIEW.md](docs/RESULTS_OVERVIEW.md) and [docs/HOLDOUT_RESULT.md](docs/HOLDOUT_RESULT.md).

## Agent Lab, the test platform

![Agent Lab: backtest with live Binance data, metrics and automatic hints](docs/screenshots/agent-lab-backtest.png)

`platform/` is a local web app for the agent's strategies:

- a live price feed (Binance WebSocket) and charts for crypto, stocks and indices
- a paper broker with fees, slippage, stop-loss and take-profit
- backtests with Sharpe, Sortino, Calmar, drawdown and a robustness tab
- a prop-firm challenge simulation (daily loss, max drawdown, target)
- a signal API: an external agent posts its entries, and the platform trades them on paper
- automatic hints, for example "only 6 trades, statistically meaningless"

It is always paper or demo trading, never real money.

## Later experiments

After the strategy research, the project grew into a data platform:
- perpetual futures data for 277 markets
- order book microstructure and options open interest (Deribit)
- DeFi fundamentals (DefiLlama) and SEC fundamentals
- a multi-desk portfolio layer with time-series momentum, carry and an allocator

Most of these signals turned out to be real but too weak to trade after costs. That result is recorded in [docs/](docs/) as well.

## Structure

```
src/agent/        research runs, walk-forward, gates, reports
src/backtest/     vectorised backtester (fees 0.1 %, slippage 0.05 %)
src/strategies/   strategy building blocks (trend, mean reversion, breakout, SMC, price action)
src/metrics/      Sharpe, Deflated Sharpe, drawdown
src/data/         Binance OHLCV → Parquet cache, holdout lock
src/live/         paper "pods", ledger, prop guard, pass-rate estimate
src/fund/         multi-asset portfolio layer
platform/         Agent Lab (FastAPI + static web UI)
docs/             methodology, every test as its own report
```

## Run it

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt

# one research run: hypothesis × strategy family × timeframe
.venv\Scripts\python -m src.agent.run --hypothesis "Trend following works on 4h BTC" --family trend --timeframe 4h
.venv\Scripts\python -m src.agent.report

# Agent Lab
cd platform\backend
..\..\.venv\Scripts\pip install -r requirements.txt
..\..\.venv\Scripts\python -m uvicorn app.main:app --port 8200
```

Market data is downloaded from public Binance endpoints on first use and cached locally.

**Stack:** Python, pandas, NumPy, SciPy, vectorbt, FastAPI, WebSockets, SQLite, Parquet.

*This is a research project, not investment advice.*
