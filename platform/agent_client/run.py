"""Agent client: connects your sk_confluence agent to the lab.

Decoupled: runs as its own process, imports the strategy logic from
`forward_standalone.py` (single source of truth) and POSTs entry signals to the
lab's signal API. Any other agent can replace it 1:1 with the same
contract.

Usage:
    # Evaluate once (catch-up, visible immediately):
    python -m saas.agent_client.run --once --tf 4h

    # Continuous: sleeps until the next candle close, then re-evaluates:
    python -m saas.agent_client.run --tf 4h

Several TFs = several processes (--tf 4h, --tf 1h, ...).

Important: sk_confluence is tuned on 4h. Other TFs run technically but are
NOT validated (a robustness question).
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import sys
import time
from pathlib import Path

import requests

# The agent strategy lives apart from the platform. Default: root of this repo;
# otherwise set the AGENT_ROOT env variable.
ROOT = Path(os.environ.get("AGENT_ROOT", Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(ROOT))

TF_SEC = {"1m": 60, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600,
          "2h": 7200, "4h": 14400, "6h": 21600, "8h": 28800, "12h": 43200,
          "1d": 86400, "3d": 259200, "1w": 604800, "1M": 2592000}


def load_agent(name: str):
    """Load an agent module (file name without .py) from AGENT_ROOT or AGENT_ROOT/agents."""
    stem = Path(name).stem
    for base in (ROOT, ROOT / "agents"):
        path = base / f"{stem}.py"
        if path.is_file():
            spec = importlib.util.spec_from_file_location(f"_agent_{stem}", path)
            mod = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = mod
            spec.loader.exec_module(mod)
            return mod
    raise SystemExit(f"Agent '{name}' not found in {ROOT} / {ROOT}/agents")


fs = None   # loaded in main() via --agent (load_agent)


def evaluate_symbol(symbol: str, tf: str, risk: float, account: float, lev: float):
    """Check the last CLOSED candle for an entry signal. -> dict | None."""
    df = fs.fetch_recent(symbol, tf)
    if df is None or len(df) < 60:
        return None
    long_e, short_e, slst, tpst, _ewma = fs.signals(df, fs.P)
    is_long = bool(long_e.iloc[-1])
    is_short = bool(short_e.iloc[-1])
    if not (is_long or is_short):
        return None

    px = float(df["close"].iloc[-1])
    candle_time = int(df.index[-1].timestamp())
    sfrac = float(slst.iloc[-1]) if slst.iloc[-1] == slst.iloc[-1] else 0.0
    tfrac = float(tpst.iloc[-1]) if tpst.iloc[-1] == tpst.iloc[-1] else 0.0
    if sfrac <= 0:
        return None
    side = "long" if is_long else "short"
    stop = px * (1 - sfrac) if side == "long" else px * (1 + sfrac)
    target = px * (1 + tfrac) if side == "long" else px * (1 - tfrac)
    size_usd = min(risk / max(sfrac, 1e-4), lev) * account

    p = getattr(fs, "P", {}) or {}
    score = int(p.get("min_score", 0)) if isinstance(p, dict) else 0
    strat = getattr(fs, "STRATEGY_NAME", getattr(fs, "__name__", "agent")).replace("_agent_", "")
    return {
        "symbol": symbol, "side": side, "entry": round(px, 6),
        "sl": round(stop, 6), "tp": round(target, 6), "size_usd": round(size_usd, 2),
        "tf": tf, "strategy": strat, "score": score,
        "reason": "entry_signal", "candle_time": candle_time,
    }


def post_signal(url: str, key: str, sig: dict) -> None:
    try:
        r = requests.post(f"{url}/api/v1/signals", json=sig,
                          headers={"X-API-Key": key}, timeout=15)
        if r.ok:
            print(f"  → POST {sig['symbol']} {sig['side'].upper()} entry={sig['entry']} "
                  f"SL={sig['sl']} TP={sig['tp']} size={sig['size_usd']}$  [{r.json()['status']}]")
        else:
            print(f"  ✗ {sig['symbol']} abgelehnt: {r.status_code} {r.text[:80]}")
    except Exception as e:
        print(f"  ✗ {sig['symbol']} POST error: {str(e)[:80]}")


def run_pass(args, seen: set) -> int:
    posted = 0
    print(f"[{time.strftime('%H:%M:%S')}] Eval {len(args.symbols)} Symbole @ {args.tf} …")
    for sym in args.symbols:
        try:
            sig = evaluate_symbol(sym, args.tf, args.risk, args.account, args.lev)
        except Exception as e:
            print(f"  ! {sym} error: {str(e)[:60]}")
            continue
        if not sig:
            continue
        key = (sym, args.tf, sig["candle_time"])
        if key in seen:
            continue           # this candle was already reported
        seen.add(key)
        post_signal(args.url, args.api_key, sig)
        posted += 1
    print(f"  done — {posted} new signal(s).")
    return posted


def seconds_to_next_close(tf: str) -> float:
    sec = TF_SEC[tf]
    now = time.time()
    return sec - (now % sec) + 3      # +3 s buffer until Binance finalises the candle


def main() -> None:
    global fs
    ap = argparse.ArgumentParser(description="Lab Agent-Client (austauschbarer Agent)")
    ap.add_argument("--url", default="http://127.0.0.1:8200")
    ap.add_argument("--api-key", default="dev-key")
    ap.add_argument("--agent", default="forward_standalone",
                    help="agent file name without .py (in AGENT_ROOT or AGENT_ROOT/agents)")
    ap.add_argument("--tf", default="4h", choices=list(TF_SEC))
    ap.add_argument("--symbols", nargs="*", default=None)
    ap.add_argument("--risk", type=float, default=None)
    ap.add_argument("--account", type=float, default=None)
    ap.add_argument("--lev", type=float, default=None)
    ap.add_argument("--once", action="store_true", help="evaluate once, no loop")
    args = ap.parse_args()

    fs = load_agent(args.agent)
    # take defaults from the agent unless set on the CLI
    if args.symbols is None:
        args.symbols = getattr(fs, "WATCHLIST", ["BTCUSDT", "ETHUSDT", "SOLUSDT"])
    if args.risk is None:
        args.risk = getattr(fs, "RISK", 0.0025)
    if args.account is None:
        args.account = getattr(fs, "ACCOUNT", 5000.0)
    if args.lev is None:
        args.lev = getattr(fs, "LEV", 1.0)

    print(f"Agent client · {args.agent} · TF={args.tf} · {len(args.symbols)} symbols · target {args.url}")
    seen: set = set()
    run_pass(args, seen)          # Catch-up sofort
    if args.once:
        return
    while True:
        wait = seconds_to_next_close(args.tf)
        print(f"  sleeping {wait/60:.1f} min until the next {args.tf} close …")
        time.sleep(wait)
        run_pass(args, seen)


if __name__ == "__main__":
    main()
