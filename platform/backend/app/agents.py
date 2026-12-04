"""Agent registry / loader: makes strategies interchangeable.

Every .py file in `config.AGENTS_DIR` (default = AGENT_ROOT) or an `agents/`
subfolder that fulfils the contract can be selected in the UI and loaded
by name.

Agent contract (module level, like forward_standalone):
    signals(df, P) -> (long_e, short_e, slst, tpst, ewma)
    simulate(df, long_e, short_e, slst, tpst, ewma) -> trades DataFrame
        (columns: entry_time, exit_time, side, entry_px, stop_px, target_px,
                  risk_frac, trade_ret, exit_reason)
    P            : dict  (parameters)  — optional, default {}
    RISK, LEV, COST, ACCOUNT, BINANCE, WATCHLIST : optional, with fallbacks below

The loader imports each file in isolation (its own module name per agent) so
that several agents can be loaded at the same time without overwriting each other.
"""
from __future__ import annotations

import importlib.util
import sys
import threading
from pathlib import Path
from types import ModuleType

from . import config

# Fallbacks in case an agent does not define some constants.
_DEFAULTS = {"RISK": 0.0025, "LEV": 1.0, "COST": 0.003, "ACCOUNT": 5000.0,
             "BINANCE": "https://api.binance.com/api/v3/klines"}

_cache: dict[str, ModuleType] = {}
_lock = threading.Lock()


def _scan_dirs() -> list[Path]:
    dirs: list[Path] = []
    root = Path(config.AGENTS_DIR)
    if root.is_dir():
        dirs.append(root)
    sub = root / "agents"
    if sub.is_dir():
        dirs.append(sub)
    return dirs


def _looks_like_agent(path: Path) -> bool:
    """Cheap check without importing: does the file define signals()?
    simulate() is optional; if it is missing, the loader attaches the
    standard simulator (hard stop + target + optional bias exit)."""
    try:
        txt = path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return False
    return "def signals" in txt


def _default_simulate(module):
    """Generic trade simulator for agents without their own simulate().

    Same contract as everywhere: entry at the signal close, hard stop/target from
    slst/tpst, optional bias exit against the ewma line (ewma = NaN series
    => no bias exit, only stop/target). Costs from module.COST.
    """
    import numpy as np
    import pandas as pd

    cost = float(getattr(module, "COST", 0.003))

    def simulate(df, long_e, short_e, slst, tpst, ewma):
        close, high, low = df["close"].values, df["high"].values, df["low"].values
        wv = ewma.values if ewma is not None else np.full(len(df), np.nan)
        ix = df.index; n = len(df)
        le, se, slv, tpv = long_e.values, short_e.values, slst.values, tpst.values
        trades = []; i = 0
        while i < n:
            if not (le[i] or se[i]):
                i += 1; continue
            sfrac = slv[i]
            if np.isnan(sfrac) or sfrac <= 0:
                i += 1; continue
            side = "Long" if le[i] else "Short"; entry, tfrac = close[i], tpv[i]
            if side == "Long":
                stop, target = entry * (1 - sfrac), entry * (1 + tfrac)
            else:
                stop, target = entry * (1 + sfrac), entry * (1 - tfrac)
            realized, exit_i, reason = None, i, "eod"
            for j in range(i + 1, min(n, i + 300)):
                exit_i = j
                has_bias = not np.isnan(wv[j])
                if side == "Long":
                    if low[j] <= stop: realized, reason = stop / entry - 1, "stop"; break
                    if high[j] >= target: realized, reason = target / entry - 1, "target"; break
                    if has_bias and close[j] < wv[j]: realized, reason = close[j] / entry - 1, "bias"; break
                else:
                    if high[j] >= stop: realized, reason = entry / stop - 1, "stop"; break
                    if low[j] <= target: realized, reason = entry / target - 1, "target"; break
                    if has_bias and close[j] > wv[j]: realized, reason = entry / close[j] - 1, "bias"; break
            if realized is None:
                px = close[exit_i]
                realized = (px / entry - 1) if side == "Long" else (entry / px - 1)
            realized -= cost
            trades.append({"entry_time": ix[i], "exit_time": ix[exit_i], "side": side,
                           "entry_px": entry, "stop_px": stop, "target_px": target,
                           "risk_frac": sfrac, "trade_ret": realized, "exit_reason": reason})
            i = exit_i + 1
        return pd.DataFrame(trades)

    return simulate


def list_agents() -> list[dict]:
    """All available agents (file name without .py) + a short description."""
    seen: set[str] = set()
    out: list[dict] = []
    for d in _scan_dirs():
        for path in sorted(d.glob("*.py")):
            name = path.stem
            if name.startswith("_") or name in seen:
                continue
            if not _looks_like_agent(path):
                continue
            seen.add(name)
            txt = path.read_text(encoding="utf-8", errors="ignore")
            out.append({
                "name": name,
                "path": str(path),
                "doc": _first_docline(path),
                "is_default": name == config.DEFAULT_AGENT,
                "auto_exit": "def simulate" not in txt,   # nutzt Standard-Simulator
            })
    # default agent first
    out.sort(key=lambda a: (not a["is_default"], a["name"].lower()))
    return out


def _first_docline(path: Path) -> str:
    try:
        txt = path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return ""
    for line in txt.splitlines():
        s = line.strip().strip('"').strip("'")
        if s:
            return s[:90]
    return ""


def _find_path(name: str) -> Path | None:
    name = Path(name).stem  # tolerant gegenueber "foo.py"
    for d in _scan_dirs():
        p = d / f"{name}.py"
        if p.is_file():
            return p
    return None


def load_agent(name: str | None = None) -> ModuleType:
    """Load an agent module (cached). Raises ValueError if unknown/invalid."""
    name = Path(name or config.DEFAULT_AGENT).stem
    with _lock:
        if name in _cache:
            return _cache[name]
        path = _find_path(name)
        if path is None:
            raise ValueError(f"Agent '{name}' not found in {config.AGENTS_DIR}")

        # AGENT_ROOT on the path so agents can import sibling modules if needed.
        root = str(path.parent)
        if root not in sys.path:
            sys.path.insert(0, str(config.AGENT_ROOT))
            if root != str(config.AGENT_ROOT):
                sys.path.insert(0, root)

        mod_name = f"_lab_agent_{name}"
        spec = importlib.util.spec_from_file_location(mod_name, path)
        if spec is None or spec.loader is None:
            raise ValueError(f"Agent '{name}' cannot be loaded")
        module = importlib.util.module_from_spec(spec)
        sys.modules[mod_name] = module
        try:
            spec.loader.exec_module(module)
        except Exception as e:  # import/syntax error in the agent
            sys.modules.pop(mod_name, None)
            raise ValueError(f"Agent '{name}' Ladefehler: {e}") from e

        if not callable(getattr(module, "signals", None)):
            raise ValueError(f"Agent '{name}' does not fulfil the contract (missing: signals())")
        if not callable(getattr(module, "simulate", None)):
            module.simulate = _default_simulate(module)   # auto-Exit-Engine

        # fill missing constants with defaults (do not overwrite).
        if not hasattr(module, "P"):
            module.P = {}
        for k, v in _DEFAULTS.items():
            if not hasattr(module, k):
                setattr(module, k, v)

        _cache[name] = module
        return module


def clear_cache() -> None:
    """Clear the cache (e.g. after an agent script was edited)."""
    with _lock:
        _cache.clear()
