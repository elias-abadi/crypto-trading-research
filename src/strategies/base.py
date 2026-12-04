"""Strategy interface. Every strategy: a fixed parameter grid (bounded search space);
signals() returns entry/exit series (long + short) without look-ahead.
"""
import itertools
from dataclasses import dataclass, field

import pandas as pd


@dataclass
class Signals:
    entries: pd.Series
    exits: pd.Series
    short_entries: pd.Series | None = None
    short_exits: pd.Series | None = None
    # Optional: STRUCTURAL stops/targets per bar (fraction of the price at entry).
    # For strategies with a trade-specific SL/TP (e.g. SK: stop below point 0,
    # target at a Fib extension) instead of fixed ATR multiples.
    sl_stop: pd.Series | None = None
    tp_stop: pd.Series | None = None


class Strategy:
    name: str = "base"
    family: str = "base"
    # The grid is fixed BEFORE the agent loop, not extended dynamically.
    param_grid: dict[str, list] = {}

    def signals(self, df: pd.DataFrame, p: dict) -> Signals:
        raise NotImplementedError

    @classmethod
    def grid(cls) -> list[dict]:
        keys = list(cls.param_grid)
        return [dict(zip(keys, combo))
                for combo in itertools.product(*(cls.param_grid[k] for k in keys))]

    @classmethod
    def perturb(cls, p: dict, pct: float = 0.10) -> list[dict]:
        """±10% variants per numeric parameter (sensitivity check)."""
        variants = []
        for key, val in p.items():
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                continue
            for sign in (1 - pct, 1 + pct):
                new = dict(p)
                new_val = val * sign
                new[key] = max(2, round(new_val)) if isinstance(val, int) else round(new_val, 4)
                if new[key] != val:
                    variants.append(new)
        return variants
