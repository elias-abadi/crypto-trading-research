"""Central configuration of the backend.

Single user for now, but all symbol/TF/auth values go through this file
so that a move to multi-user happens in one place.
"""
from __future__ import annotations

import os

# Binance public endpoints (no API keys needed for market data)
BINANCE_REST = "https://api.binance.com/api/v3/klines"
BINANCE_WS = "wss://stream.binance.com:9443/ws"
BINANCE_WS_COMBINED = "wss://stream.binance.com:9443/stream"

# Chart-Defaults
DEFAULT_SYMBOL = "BTCUSDT"
DEFAULT_INTERVAL = "4h"          # the agent runs on 4h -> same chart default
HISTORY_LIMIT = 500

# TF on which all watchlist symbols are streamed for mark-to-market / SL-TP
PRICE_TF = "1m"

# Allowed intervals (Binance notation), CHRONOLOGICALLY ascending 1m -> 1M.
# The order of this list is the display/sort order in the UI.
INTERVALS = ["1m", "5m", "15m", "30m", "1h", "2h", "4h", "6h", "8h", "12h",
             "1d", "3d", "1w", "1M"]
ALLOWED_INTERVALS = set(INTERVALS)

# Seconds per TF (for sorting, bucketing, markers). 1M = approx. 30 days.
TF_SECONDS = {"1m": 60, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600,
              "2h": 7200, "4h": 14400, "6h": 21600, "8h": 28800, "12h": 43200,
              "1d": 86400, "3d": 259200, "1w": 604800, "1M": 2592000}


def intervals_sorted() -> list[str]:
    """Allowed TFs in chronological order (1m ... 1M)."""
    return sorted(ALLOWED_INTERVALS, key=lambda x: TF_SECONDS.get(x, 0))

# Watchlist (same as forward_standalone.WATCHLIST; hard-coded here
# so the web backend does not have to import the whole strategy module)
WATCHLIST = [
    "BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
    "LINKUSDT", "AVAXUSDT", "DOGEUSDT", "LTCUSDT", "DOTUSDT", "ATOMUSDT",
    "NEARUSDT", "TRXUSDT", "UNIUSDT", "FILUSDT", "INJUSDT",
]

# Equities + indices (Yahoo Finance, no key). Backtest/chart only, no
# live feed (the Binance WS only streams crypto), no live paper orders.
STOCKS = {
    "AAPL": "Apple", "MSFT": "Microsoft", "NVDA": "Nvidia", "AMD": "AMD",
    "TSLA": "Tesla", "AMZN": "Amazon", "GOOGL": "Alphabet", "META": "Meta",
    "SPY": "S&P 500 ETF", "QQQ": "Nasdaq-100 ETF", "SPXL": "S&P 3x Bull",
}
INDICES = {
    "^GSPC": "S&P 500", "^NDX": "Nasdaq 100", "^DJI": "Dow Jones",
    "^GDAXI": "DAX", "^VIX": "VIX",
}

# Signal-API-Key (Single-User-Default; per Env ueberschreibbar)
API_KEY = os.environ.get("LAB_API_KEY", "dev-key")

# Where is the trading agent (forward_standalone.py)? The platform is separate
# from the agent (own folder) and only reads the strategy from here. On other
# machines set the AGENT_ROOT env variable. Default: root of this repo.
AGENT_ROOT = os.environ.get(
    "AGENT_ROOT", os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..")))

# Directory searched for agent scripts (.py). Every file that fulfils the
# agent contract (signals() + simulate()) can be selected in the UI.
# Default: AGENT_ROOT. An optional 'agents/' subfolder is scanned too.
AGENTS_DIR = os.environ.get("AGENTS_DIR", AGENT_ROOT)

# Default agent (file name without .py): the existing strategy.
DEFAULT_AGENT = os.environ.get("DEFAULT_AGENT", "forward_standalone")

# ---------------- AI conversion for agent uploads ----------------
# Optional: uploaded code without its own signals(df, P) is translated
# automatically into the lab contract via the Groq API (OpenAI-compatible,
# very fast inference), see app/ai_convert.py. Only active if GROQ_API_KEY is
# set; otherwise a normal error message, nothing required.
# Key only via environment variable.

GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
GROQ_MODEL = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")
GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"

# ---------------- Funded / prop-firm simulation ----------------
# Presets for the funded evaluation in the backtest (Breakout-style rules).
# balance = account size, profit_target/max_dd/daily_loss as fractions (0.08 = 8 %).
# reset_hour_utc = day boundary for the daily loss limit (Breakout: 00:30 UTC).
FUNDED_PRESETS = {
    "breakout_5k": {"label": "Breakout 5k", "balance": 5000.0, "profit_target": 0.08,
                    "max_drawdown": 0.06, "daily_loss": 0.04, "reset_hour_utc": 0.5,
                    "trailing_dd": True, "lev_major": 5.0, "lev_alt": 2.0},
    "breakout_10k": {"label": "Breakout 10k", "balance": 10000.0, "profit_target": 0.08,
                     "max_drawdown": 0.06, "daily_loss": 0.04, "reset_hour_utc": 0.5,
                     "trailing_dd": True, "lev_major": 5.0, "lev_alt": 2.0},
    "conservative": {"label": "Konservativ 3 %", "balance": 5000.0, "profit_target": 0.08,
                     "max_drawdown": 0.03, "daily_loss": 0.02, "reset_hour_utc": 0.5,
                     "trailing_dd": True, "lev_major": 5.0, "lev_alt": 2.0},
}
# Symbols with a higher leverage limit (major coins). Everything else = altcoin limit.
FUNDED_MAJORS = {"BTCUSDT", "ETHUSDT"}
