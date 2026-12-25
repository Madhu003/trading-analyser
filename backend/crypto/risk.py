"""
Crypto risk guardrails — pure functions (no network, no clock), so every rule is unit-tested.

  missing_stop        an open position with no exchange-side stop-loss
  stop_to_restore     the stop the bot recorded for that position (None = the bot didn't open it: alert only)
  open_pnl_inr        unrealised P&L of the open positions in INR
  day_loss_breached   the day's realised + unrealised loss against the limit (daily circuit breaker)
  liquidity_ok        thin candle volume → no market order
  cooldown_active     N candles of pause after K consecutive losing closes on a symbol
  break_even_stop     stop moved to entry + fees once the trade is 1.5R in profit

Mudrex's API has no order book, so a live bid-ask spread can't be read; the liquidity guard uses candle volume.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable


def _f(x: Any, d: float = 0.0) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return d


# ─────────────────────────────────────────────────────────────── stops
def stop_price(pos: dict) -> float | None:
    sl = pos.get("stoploss")
    price = _f(sl.get("price") if isinstance(sl, dict) else sl)
    return price if price > 0 else None


def missing_stop(pos: dict) -> bool:
    """True when the position has no stop-loss price on the exchange."""
    return stop_price(pos) is None


def stop_to_restore(pos: dict, recorded: dict | None) -> float | None:
    """The recorded stop for this position, if it is the one the bot opened (same coin and side) and still makes
    sense against the entry (below it for a LONG, above it for a SHORT). Otherwise None → alert only."""
    if not recorded:
        return None
    side = str(pos.get("order_type", "")).upper()
    if str(recorded.get("side", "")).upper() != side:
        return None
    price, entry = _f(recorded.get("price")), _f(pos.get("entry_price"))
    if price <= 0 or entry <= 0:
        return None
    if (side == "LONG" and price >= entry) or (side == "SHORT" and price <= entry):
        return None
    return price


# ─────────────────────────────────────────────────────────────── daily circuit breaker
def open_pnl_inr(positions: Iterable[dict], prices: dict[str, float], fx: float = 1.0) -> float:
    """Unrealised P&L in INR: (price − entry) × quantity (× −1 for a short) × the USDT→INR rate."""
    total = 0.0
    for p in positions:
        px = prices.get(str(p.get("symbol", "")).upper())
        if px is None:
            continue
        sign = 1 if str(p.get("order_type", "LONG")).upper() == "LONG" else -1
        total += sign * (px - _f(p.get("entry_price"))) * _f(p.get("quantity")) * fx
    return total


def day_loss_breached(start_equity: float, realised: float, unrealised: float, max_loss_pct: float) -> bool:
    """The day's loss (realised + unrealised) is at or beyond max_loss_pct of the day's starting equity."""
    if max_loss_pct <= 0 or start_equity <= 0:
        return False
    return (realised + unrealised) <= -start_equity * max_loss_pct / 100


def realised_today(closed: Iterable[dict], day: str) -> float:
    """Sum of the P&L of the rows closed on this UTC date ('YYYY-MM-DD'); rows with no close time are ignored."""
    return sum(_f(r.get("pnl")) for r in closed if str(r.get("closed_at") or "")[:10] == day)


# ─────────────────────────────────────────────────────────────── entry guards
def liquidity_ok(volumes: list[float], min_ratio: float) -> tuple[bool, str]:
    """The latest candle's volume must be at least min_ratio × the median of the candles before it."""
    if min_ratio <= 0 or len(volumes) < 10:
        return True, ""
    last, prev = volumes[-1], sorted(volumes[-51:-1])
    median = prev[len(prev) // 2]
    if median > 0 and last < median * min_ratio:
        return False, f"volume {last:,.0f} is only {last / median * 100:.0f}% of the usual {median:,.0f}"
    return True, ""


def _ts(v: Any) -> float | None:
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()


def cooldown_active(closed: Iterable[dict], symbol: str, now: float, bar_seconds: int, losses: int, candles: int) -> str:
    """'' when free to trade; otherwise why the symbol is paused: `losses` losing closes in a row (newest first),
    the newest one less than `candles` candles ago. Rows with no close time never start a pause."""
    if losses <= 0 or candles <= 0:
        return ""
    rows = [r for r in closed if str(r.get("symbol", "")).upper() == symbol.upper()]
    rows.sort(key=lambda r: _ts(r.get("closed_at")) or 0, reverse=True)
    run = 0
    for r in rows:
        if _f(r.get("pnl")) < 0:
            run += 1
        else:
            break
    if run < losses:
        return ""
    last = _ts(rows[0].get("closed_at"))
    if last is None:
        return ""
    waited = (now - last) / bar_seconds
    if waited >= candles:
        return ""
    return f"{run} losing trades in a row — paused for {candles} candles ({candles - waited:.1f} left)"


# ─────────────────────────────────────────────────────────────── break-even lock
def trailing_stop(side: str, best: float, gap: float, cur: float | None, pstep: float, min_move_pct: float = 0.1) -> float | None:
    """Trailing stop: `gap` below the best price since entry (a LONG) / above it (a SHORT). Returns the new stop only if it
    is tighter than the current one by at least min_move_pct % (so the exchange isn't asked to move it every few cents)."""
    import math

    side = str(side).upper()
    if gap <= 0 or best <= 0 or cur is None:
        return None
    step = max(pstep, best * min_move_pct / 100)
    if side == "LONG":
        new = math.floor((best - gap) / pstep) * pstep if pstep > 0 else best - gap
        return new if new >= cur + step else None
    if side == "SHORT":
        new = math.ceil((best + gap) / pstep) * pstep if pstep > 0 else best + gap
        return new if new <= cur - step else None
    return None


def break_even_stop(pos: dict, price: float, stop_at_open: float, trigger_r: float, fee_pct: float, pstep: float) -> float | None:
    """Once the price is `trigger_r` × the initial risk in profit, the stop moves to entry + fees (a LONG) /
    entry − fees (a SHORT). Returns the new stop only if it is tighter than the current one, else None."""
    side = str(pos.get("order_type", "")).upper()
    entry, cur = _f(pos.get("entry_price")), stop_price(pos)
    risk = abs(entry - stop_at_open)
    if trigger_r <= 0 or entry <= 0 or risk <= 0 or cur is None:
        return None
    fee = entry * fee_pct / 100
    import math

    if side == "LONG":
        if price < entry + trigger_r * risk:
            return None
        new = math.ceil((entry + fee) / pstep) * pstep if pstep > 0 else entry + fee
        return new if new > cur else None
    if side == "SHORT":
        if price > entry - trigger_r * risk:
            return None
        new = math.floor((entry - fee) / pstep) * pstep if pstep > 0 else entry - fee
        return new if new < cur else None
    return None
