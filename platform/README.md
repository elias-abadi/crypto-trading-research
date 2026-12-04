# Agent Lab

A local web app for testing trading agents: backtests, robustness checks and live paper trading on Binance data. **Always paper or demo, never real money.**

## What it does

- **Interchangeable agents.** Any `.py` file in the repo root or `agents/` that defines `signals(df, P)` can be picked in the UI. If it has no `simulate()`, the lab adds a standard exit engine (stop, target, optional bias exit).
- **Backtests** on one or several markets, with entry/exit markers on the chart and quant metrics on a log-return basis: Sharpe, Sortino, CAGR, Calmar, max drawdown, R-multiple distribution, monthly heatmap.
- **Robustness tab.** The period is split 70/30 into in-sample and out-of-sample; each agent runs over symbol × timeframe, plus a Monte Carlo drawdown. The result is a score from 0 to 100 and a verdict: ROBUST, MIXED, FRAGILE or OVERFIT-SUSPECT.
- **Leaderboard and strategy finder.** All agents on the same data and costs. The finder recommends the most robust strategy, not the best backtest.
- **Prop-firm simulation.** Profit target, trailing or static max drawdown, daily loss limit and leverage caps, also as a campaign that restarts the challenge every month.
- **Strategy builder.** Indicator + condition + exits → a readable agent file, without writing code.
- **Live paper trading.** Binance WebSocket feed, a paper broker with fees and slippage, and a signal API (`POST /api/v1/signals`) that an external agent can post entries to.
- **Equities and indices** via Yahoo Finance (backtest and chart only).

## Run

```powershell
# from the repo root, with the research venv active
pip install -r platform\backend\requirements.txt
cd platform\backend
python -m uvicorn app.main:app --port 8200
# → http://127.0.0.1:8200

# optional, in a second terminal: post the live signals of an agent to the lab
cd platform
python -m agent_client.run --agent forward_standalone --tf 4h --once
```

Optional environment variables: `AGENT_ROOT` (where agents are loaded from, default: repo root), `LAB_API_KEY` (signal API key), `GROQ_API_KEY` (lets the lab translate uploaded strategy code without `signals()` into the contract).

## Structure

```
backend/app/
  main.py          FastAPI routes + WebSocket
  agents.py        agent registry and loader
  backtest.py      backtest engine, leaderboard, portfolio
  robust.py        in-sample/out-of-sample robustness score
  analytics.py     quant metrics
  funded.py        prop-firm rules
  paper.py         in-memory paper broker
  binance_feed.py  live multi-symbol feed
  builder.py       strategy builder
backend/static/    single-page dashboard (Lightweight Charts)
agent_client/      process that evaluates an agent and posts its signals
```
