"""AI conversion: foreign strategy code -> lab agent contract.

Only called when an upload arrives WITHOUT its own signals(df, P)
(main.agent_upload). Sends the original code to the Groq API (OpenAI-
compatible chat-completions format, very fast inference) and asks for
a translation into the contract that agents.py expects.

Needs config.GROQ_API_KEY (env variable). Without a key main.py does not
attempt this path at all (see the error message there).
"""
from __future__ import annotations

import re

import requests

from . import config

_CONTRACT = """\
Lab-Agent-Contract (Python-Modul):

def signals(df, P):
    \"\"\"df: pandas DataFrame with columns open, high, low, close, volume
    (index = UTC timestamps, sorted ascending). P: dict of parameters.
    Must return EXACTLY 5 pandas Series of length len(df),
    NEVER scalars/floats, ALWAYS pd.Series with df.index:
      long_e  : bool series, True on the entry bar for longs
      short_e : bool series, True on the entry bar for shorts
      slst    : stop loss as a fraction of the entry price (0.02 = 2%),
                NaN where there is no signal
      tpst    : take profit as a fraction of the entry price, NaN where there is no signal
      ewma    : optional exit reference line (series). If price crosses it
                the 'wrong' way, the position closes early
                ('bias' exit). If the strategy does not need this:
                return pd.Series(np.nan, df.index) (stop/target only).
    \"\"\"

Module-level constants (optional, set sensible defaults):
  RISK, LEV, COST, ACCOUNT  (floats, e.g. RISK=0.0025 = 0.25% risk/trade)
  P            (dict, strategy parameters)
  WATCHLIST    (Liste Binance-Symbole, z. B. ["BTCUSDT", "ETHUSDT"])
  BINANCE      = "https://api.binance.com/api/v3/klines"

simulate(df, long_e, short_e, slst, tpst, ewma) is OPTIONAL. Only define it
if the original logic needs an exit that can NOT be expressed as
stop/target/bias (e.g. a time exit after N bars). Otherwise
leave it out; the lab automatically attaches the standard exit engine.

Use only pandas/numpy (already available). No network, no I/O,
no plots, no external packages.
"""


def _extract_code(text: str) -> str:
    m = re.search(r"```(?:python)?\s*\n(.*?)```", text, re.DOTALL)
    return (m.group(1) if m else text).strip()


def convert_to_contract(original_code: str) -> str:
    """Groq API: original_code -> lab contract code. Raises ValueError on a
    missing key, an API error or when no answer can be parsed."""
    if not config.GROQ_API_KEY:
        raise ValueError("GROQ_API_KEY not set")

    prompt = (
        "Below you get arbitrary trading strategy code (Python, "
        "pseudocode, another framework, etc.). Translate the trading logic it "
        "contains (entry conditions, stop/target, trend filters etc.) "
        "AS FAITHFULLY AS POSSIBLE into the following contract:\n\n"
        f"{_CONTRACT}\n\n"
        "Answer ONLY with the finished Python module in a single "
        "```python code block, no explanation before or after.\n\n"
        "--- ORIGINAL CODE ---\n"
        f"{original_code}\n"
        "--- ENDE ORIGINAL-CODE ---"
    )

    try:
        r = requests.post(
            config.GROQ_API_URL,
            headers={
                "Authorization": f"Bearer {config.GROQ_API_KEY}",
                "Content-Type": "application/json",
            },
            json={"model": config.GROQ_MODEL, "max_tokens": 4096,
                  "temperature": 0.2,
                  "messages": [{"role": "user", "content": prompt}]},
            timeout=60,
        )
    except requests.RequestException as e:
        raise ValueError(f"Groq API not reachable: {e}") from e

    if r.status_code != 200:
        raise ValueError(f"Groq API error {r.status_code}: {r.text[:200]}")

    choices = r.json().get("choices", [])
    text = choices[0]["message"]["content"] if choices else ""
    if not text:
        raise ValueError("Groq API returned no answer")
    return _extract_code(text)
