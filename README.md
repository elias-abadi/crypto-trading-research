# Crypto Trading Research Agent

**Can an autonomous agent find a real trading edge in crypto, or does it only overfit?**

A two-month research project. I set the hypotheses and brought the market knowledge; the agent (built with Claude Code) ran the tests and kept the records. The goal was never a bot with a pretty backtest, but an answer to one question: does a result survive data the agent has never seen?

![Research summary: 15 iterations, 13 test windows, 1,356 trades](docs/screenshots/journey-top.png)

## Result in short

- **Textbook strategies fail.** EMA crosses, RSI, Bollinger and Donchian were all rejected; without risk management they lost 60–95 % at their worst point.
- **The first good backtest broke on unseen data.** A trend strategy made +93 % out of sample on validation, then only broke even on the locked holdout ([details](docs/HOLDOUT_RESULT.md)).
- **A human check found an engine bug.** "Four trades at 0.25 % risk cannot lose 5.6 %." The backtester underestimated losses by up to 10×; after the fix every loss is capped at 1R.
- **Final strategy:** multi-timeframe trend filter, regime filter, a confluence score for entries, a fixed 3:1 reward-to-risk and 0.25 % risk per trade.
- **13 independent 90-day windows (2021–2026):** passed the prop-firm challenge (+5 % target, −6 % max drawdown) in 7 of 13 and never blew up the account.
- **Honest conclusion:** no universal edge. There is a narrow edge that only works in crypto, survives every market regime, and passes about half the time.

![Return per 90-day window: green = passed, yellow = survived](docs/screenshots/track-record.png)

## How overfitting is prevented

| Safeguard | What it does |
|---|---|
| Fixed search space | Strategies, timeframes and parameter grids are fixed *before* testing ([search_space.yaml](config/search_space.yaml)), so the number of trials stays countable. |
| Chronological split 60/20/20 | One validation pass per candidate. The holdout is locked in code, and every access is audited. |
| Walk-forward | Parameters are chosen on a 120-day window and measured on the next, unseen 30 days. |
| Gate chain | ≥ 30 trades → out-of-sample Sharpe > 0 → stable under ±10 % parameter changes → **Deflated Sharpe ≥ 0.90**, which counts every combination ever tried. |

More in [docs/METHODOLOGY.md](docs/METHODOLOGY.md). The full interactive report is [docs/index.html](docs/index.html).

## Agent Lab

![Agent Lab: backtest with live Binance data, metrics and automatic hints](docs/screenshots/agent-lab-backtest.png)

[`platform/`](platform/) is a local web app for testing agents: backtests with quant metrics, an in-sample/out-of-sample robustness score, a prop-firm simulation, a live paper broker on Binance data and a signal API for external agents. Always paper, never real money.

## Structure

```
src/agent/        research runs, gates, holdout test, reports
src/backtest/     backtester with walk-forward and hard-enforced stops
src/strategies/   strategy families (trend, mean reversion, breakout, SMC, price action)
src/metrics/      Sharpe, Deflated Sharpe, sensitivity, trade stats
src/data/         Binance OHLCV → Parquet cache, locked holdout
agents/           standalone agents for the Agent Lab
platform/         Agent Lab (FastAPI + web UI)
```

## Run it

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt

# one research run: hypothesis × strategy family × timeframe
.venv\Scripts\python -m src.agent.run --hypothesis "Trend following works on 4h BTC" --family trend --timeframe 4h
.venv\Scripts\python -m src.agent.report
```

Market data comes from public Binance endpoints and is cached locally on first use.

**Stack:** Python, pandas, NumPy, SciPy, vectorbt, FastAPI, WebSockets, SQLite.

*Research project, not investment advice.*
