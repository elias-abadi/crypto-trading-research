"""In-memory paper broker.

PnL-based model (no real cash/margin enforcement; prop rules are
applied in the backtest). Always paper, never real money.

    equity = start_balance + realized_pnl + unrealized_pnl

- Fills at the live price from MarketState, with slippage + fee (the backtest costs).
- Positions are marked on every price tick; SL/TP close automatically.
- Agent signals go through the same `place_order` logic.
"""
from __future__ import annotations

import time as _time
from dataclasses import dataclass, field, asdict

from .market import market

FEE_RATE = 0.001      # 0.1 % per side (as in the backtest engine)
SLIPPAGE = 0.0005     # 0,05 %


@dataclass
class Position:
    symbol: str
    side: str          # "long" | "short"
    qty: float         # Einheiten (z. B. BTC)
    entry_px: float
    size_usd: float
    sl: float | None = None
    tp: float | None = None
    opened_at: int = field(default_factory=lambda: int(_time.time()))
    source: str = "manual"   # "manual" | "agent"

    def unrealized(self, price: float) -> float:
        d = price - self.entry_px
        return self.qty * d * (1 if self.side == "long" else -1)


@dataclass
class Trade:
    symbol: str
    side: str
    qty: float
    entry_px: float
    exit_px: float
    pnl: float
    opened_at: int
    closed_at: int
    reason: str        # "manual" | "sl" | "tp"
    source: str = "manual"


class PaperBroker:
    def __init__(self, start_balance: float = 5000.0) -> None:
        self.start_balance = start_balance
        self.realized_pnl = 0.0
        self.fees_paid = 0.0
        self.positions: dict[str, Position] = {}   # one net position per symbol
        self.trades: list[Trade] = []
        self.equity_curve: list[dict] = []
        self._last_snap = 0.0

    # ---------- Kennzahlen ----------
    def unrealized(self) -> float:
        total = 0.0
        for pos in self.positions.values():
            px = market.get_price(pos.symbol)
            if px is not None:
                total += pos.unrealized(px)
        return total

    def equity(self) -> float:
        return self.start_balance + self.realized_pnl + self.unrealized()

    def snapshot(self) -> dict:
        positions = []
        for pos in self.positions.values():
            px = market.get_price(pos.symbol) or pos.entry_px
            positions.append({
                **asdict(pos),
                "price": px,
                "unrealized": round(pos.unrealized(px), 2),
                "unrealized_pct": round(pos.unrealized(px) / pos.size_usd * 100, 3) if pos.size_usd else 0.0,
            })
        eq = self.equity()
        return {
            "start_balance": self.start_balance,
            "equity": round(eq, 2),
            "realized_pnl": round(self.realized_pnl, 2),
            "unrealized_pnl": round(self.unrealized(), 2),
            "return_pct": round((eq / self.start_balance - 1) * 100, 3),
            "fees_paid": round(self.fees_paid, 2),
            "open_positions": len(self.positions),
            "closed_trades": len(self.trades),
            "positions": positions,
        }

    # ---------- Orders ----------
    def place_order(
        self,
        symbol: str,
        side: str,
        size_usd: float,
        sl: float | None = None,
        tp: float | None = None,
        source: str = "manual",
    ) -> dict:
        symbol = symbol.upper()
        side = side.lower()
        if side not in ("long", "short"):
            raise ValueError("side must be 'long' or 'short'")
        price = market.get_price(symbol)
        if price is None:
            raise ValueError(f"no live price for {symbol}")
        if size_usd <= 0:
            raise ValueError("size_usd must be > 0")

        # if an opposite position is open: close it first (net flat/one direction)
        existing = self.positions.get(symbol)
        if existing and existing.side != side:
            self.close_position(symbol, reason="manual")
            existing = None

        fill = price * (1 + SLIPPAGE) if side == "long" else price * (1 - SLIPPAGE)
        qty = size_usd / fill
        fee = size_usd * FEE_RATE
        self.fees_paid += fee
        self.realized_pnl -= fee   # Entry-Fee sofort verbucht

        if existing:  # same direction -> add to the position (average the price)
            new_qty = existing.qty + qty
            existing.entry_px = (existing.entry_px * existing.qty + fill * qty) / new_qty
            existing.qty = new_qty
            existing.size_usd += size_usd
            if sl is not None:
                existing.sl = sl
            if tp is not None:
                existing.tp = tp
            pos = existing
        else:
            pos = Position(symbol=symbol, side=side, qty=qty, entry_px=fill,
                           size_usd=size_usd, sl=sl, tp=tp, source=source)
            self.positions[symbol] = pos

        return {"filled": True, "symbol": symbol, "side": side, "fill_px": round(fill, 6),
                "qty": round(qty, 8), "fee": round(fee, 4), "position": asdict(pos)}

    def close_position(self, symbol: str, reason: str = "manual") -> dict | None:
        symbol = symbol.upper()
        pos = self.positions.pop(symbol, None)
        if pos is None:
            return None
        price = market.get_price(symbol) or pos.entry_px
        exit_fill = price * (1 - SLIPPAGE) if pos.side == "long" else price * (1 + SLIPPAGE)
        pnl = pos.unrealized(exit_fill)
        exit_size = pos.qty * exit_fill
        fee = exit_size * FEE_RATE
        self.fees_paid += fee
        self.realized_pnl += pnl - fee
        trade = Trade(symbol=symbol, side=pos.side, qty=pos.qty, entry_px=pos.entry_px,
                      exit_px=exit_fill, pnl=round(pnl - fee, 2), opened_at=pos.opened_at,
                      closed_at=int(_time.time()), reason=reason, source=pos.source)
        self.trades.append(trade)
        return asdict(trade)

    # ---------- price tick ----------
    def on_price(self, symbol: str, price: float, ts: int) -> list[dict]:
        """SL/TP pruefen + Equity-Kurve throttled fortschreiben. Gibt Auto-Closes zurueck."""
        closed = []
        pos = self.positions.get(symbol.upper())
        if pos is not None:
            hit = None
            if pos.side == "long":
                if pos.sl is not None and price <= pos.sl:
                    hit = "sl"
                elif pos.tp is not None and price >= pos.tp:
                    hit = "tp"
            else:
                if pos.sl is not None and price >= pos.sl:
                    hit = "sl"
                elif pos.tp is not None and price <= pos.tp:
                    hit = "tp"
            if hit:
                t = self.close_position(symbol, reason=hit)
                if t:
                    closed.append(t)

        now = _time.time()
        if now - self._last_snap >= 5:   # at most one equity point every 5 s
            self._last_snap = now
            self.equity_curve.append({"time": ts, "equity": round(self.equity(), 2)})
            if len(self.equity_curve) > 5000:
                self.equity_curve = self.equity_curve[-5000:]
        return closed

    def reset(self, start_balance: float | None = None) -> None:
        self.__init__(start_balance if start_balance is not None else self.start_balance)


broker = PaperBroker()
