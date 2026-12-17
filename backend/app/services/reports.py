"""Reports from the app's OWN records: every position the app opened, on any system, as one generic asset record.

Not from Upstox or Mudrex account data. Each record says which system made it, what kind of asset it is, whether it was
placed by hand or by an automation, and whether it was real money or paper.
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime
from typing import Any

from crypto.bot import StateStore
from crypto.config import CryptoConfig
from screener.constants import IST, ToolStatus
from screener.repositories import Repositories
from screener.weekly_pilot import PLAN_KEY
from us.engine import UsStateStore
from us.strategies import US_SYSTEMS

from ..errors import Unprocessable

SYSTEMS = {"52w": "52-week breakout", "ema": "9/21 EMA", "orb": "Opening range breakout", "crypto": "Crypto 9/21 EMA",
           **{i: f"US: {m['label']}" for i, m in US_SYSTEMS.items()}}
ASSETS = {"equity": "Equity shares", "equity_option": "Equity option", "equity_future": "Equity future", "crypto_future": "Crypto futures",
          "us_equity": "US equities (USD)"}
LEDGER_KINDS = {"buy": "Buy", "sell": "Sell", "open": "Opened", "close": "Closed", "charge": "Charges", "income": "Income",
                "deposit": "Money added", "withdrawal": "Money taken out"}
_INACTIVE = ("CANCELLED", "FAILED")


def _ts(v: Any) -> datetime | None:
    """A stored timestamp as an aware datetime. A zone-less stamp was written in IST."""
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=IST)


def _iso(v: Any) -> str | None:
    d = _ts(v)
    return d.astimezone(IST).isoformat(timespec="seconds") if d else None


def _day(v: Any) -> str:
    return (_iso(v) or "")[:10]


def _f(v: Any) -> float | None:
    try:
        return None if v in (None, "") else float(v)
    except (TypeError, ValueError):
        return None


def _row(**kw) -> dict:
    base = {"name": None, "note": None, "reason": None, "charges": None, "exit_price": None, "closed_at": None, "pnl": None,
            "leverage": None, "detail": None}
    base.update(kw)
    base["opened_at"], base["closed_at"] = _iso(base["opened_at"]), _iso(base["closed_at"])   # always IST
    base["system_name"] = SYSTEMS.get(base["system"], base["system"])
    base["asset_name"] = ASSETS.get(base["asset"], base["asset"])
    base["opened_day"] = _day(base["opened_at"])
    base["closed_day"] = _day(base["closed_at"])
    return base


class ReportsService:
    def __init__(self, repos: Repositories):
        self.repos = repos

    # ---------------------------------------------------------------- records
    def _plan_ids(self) -> set:
        raw, _ = self.repos.kv.get(PLAN_KEY)
        try:
            return set((json.loads(raw) if raw else {}).get("position_ids") or [])
        except ValueError:
            return set()

    def _stocks(self, mode: str) -> list[dict]:
        auto = self._plan_ids()
        out = []
        for p in self.repos.tool_positions.all(mode):
            if p["status"] in _INACTIVE or p["status"] == ToolStatus.PENDING:
                continue
            closed = p["status"] == ToolStatus.CLOSED
            entry = _f(p.get("fill_price")) or _f(p.get("plan_price"))
            qty = int(p.get("qty") or 0)
            out.append(_row(
                id=f"p-{p['id']}", system=p.get("strategy") or "52w", asset="equity", source="Auto" if p["id"] in auto else "Manual",
                mode=mode, symbol=p["symbol"], side="LONG", qty=qty, entry_price=entry, exit_price=_f(p.get("exit_price")),
                invested=round((entry or 0) * qty, 2), opened_at=p.get("opened_at") or p.get("created_at"),
                closed_at=p.get("closed_at") if closed else None, status="closed" if closed else "open",
                pnl=_f(p.get("pnl")) if closed else None, reason=p.get("exit_reason"), note=p.get("note"),
                detail={"Stop-loss": p.get("stop_loss"), "Target": p.get("target"), "GTT id": p.get("gtt_id"), "Delivery": "held overnight"}))
        return out

    def _options(self, mode: str) -> list[dict]:
        out = []
        for p in self.repos.options.all(mode):
            if p["status"] in _INACTIVE or p["status"] == "PENDING":
                continue
            closed = p["status"] == "CLOSED"
            equity = (p.get("segment") or "option") == "equity"
            charges = _f(p.get("charges")) or 0.0
            entry, qty = _f(p.get("entry_price")) or _f(p.get("limit_price")), int(p.get("qty") or 0)
            gross = _f(p.get("pnl"))
            out.append(_row(
                id=f"o-{p['id']}", system=p.get("strategy") or "ema", asset="equity" if equity else "equity_option",
                source="Auto" if p.get("plan_id") else "Manual", mode=mode, symbol=p["trading_symbol"], side="LONG", qty=qty,
                entry_price=entry, exit_price=_f(p.get("exit_price")), invested=round((entry or 0) * qty, 2),
                opened_at=p.get("opened_at") or p.get("created_at"), closed_at=p.get("closed_at") if closed else None,
                status="closed" if closed else "open", charges=charges if closed else None,
                pnl=round(gross - charges, 2) if closed and gross is not None else None, note=p.get("note"),
                detail={"Underlying": p.get("underlying"), "Option": p.get("option_type"), "Strike": p.get("strike"), "Expiry": p.get("expiry"),
                        "Lot size": p.get("lot_size"), "Lots": p.get("lots"), "Product": p.get("product"), "Signal": p.get("signal"),
                        "Autopilot plan": p.get("plan_id"), "Gross P&L": gross}))
        return out

    def _crypto(self, mode: str) -> list[dict]:
        """Paper crypto (bot = Auto, by hand = Manual) lives in the app's own state. Real crypto orders are Mudrex's, not kept here."""
        if mode != "paper":
            return []
        st = StateStore(self.repos).load()
        fx = CryptoConfig(trade_currency="INR").usdt_inr
        out = []
        for book, source in ((st.get("paper") or {}, "Auto"), (st.get("manual_paper") or {}, "Manual")):
            for status, rows in (("open", list((book.get("positions") or {}).values())), ("closed", book.get("closed") or [])):
                for p in rows:
                    src = "Manual" if p.get("manual") else source
                    k = fx if p.get("trade_currency") == "INR" else 1.0
                    entry, qty = _f(p.get("entry_price")) or 0.0, _f(p.get("quantity")) or 0.0
                    lev = _f(p.get("leverage")) or 1.0
                    closed = status == "closed"
                    fee = _f(p.get("entry_fee")) or 0
                    out.append(_row(
                        id=f"c-{p.get('position_id') or p.get('id')}", system="crypto", asset="crypto_future", source=src, mode="paper",
                        symbol=p.get("symbol"), side=str(p.get("order_type") or "LONG").upper(), qty=qty, entry_price=entry,
                        exit_price=_f(p.get("exit_price")), invested=round(entry * qty * k / lev, 2), leverage=p.get("leverage"),
                        opened_at=p.get("created_at"), closed_at=p.get("closed_at") if closed else None, status=status,
                        pnl=_f(p.get("pnl")) if closed else None, reason=p.get("reason"), charges=fee if closed else None,
                        detail={"Stop-loss": (p.get("stoploss") or {}).get("price"), "Margin used": "invested = price × qty ÷ leverage",
                                "Currency": p.get("trade_currency")}))
        return out

    def _us(self, mode: str) -> list[dict]:
        """US systems (amounts in USD): open positions and closed trades of this mode, from each system's own state."""
        out = []
        for sid in US_SYSTEMS:
            st = UsStateStore(self.repos, sid).load()
            for sym, p in st["positions"].items():
                if p.get("mode", st.get("mode")) != mode:
                    continue
                out.append(_row(id=f"u-{sid}-{sym}", system=sid, asset="us_equity", source="Auto", mode=mode, symbol=sym, side="LONG",
                                qty=p["qty"], entry_price=p["entry"], invested=round(p["qty"] * p["entry"], 2), opened_at=p.get("opened_at"),
                                closed_at=None, status="open", reason=p.get("reason"), detail={"Currency": "USD", "Stop": p.get("stop"), "Target": p.get("target")}))
            for i, t in enumerate(st["closed"]):
                if t.get("mode") != mode:
                    continue
                out.append(_row(id=f"u-{sid}-{t['symbol']}-{t.get('closed_at')}-{i}", system=sid, asset="us_equity", source="Auto", mode=mode,
                                symbol=t["symbol"], side="LONG", qty=t["qty"], entry_price=t["entry"], exit_price=t["exit"],
                                invested=round(t["qty"] * t["entry"], 2), opened_at=t.get("opened_at"), closed_at=t.get("closed_at"),
                                status="closed", pnl=t["pnl"], charges=t.get("fees"), reason=t.get("reason"), detail={"Currency": "USD"}))
        return out

    def records(self, mode: str) -> list[dict]:
        rows = self._stocks(mode) + self._options(mode) + self._crypto(mode) + self._us(mode)
        return sorted(rows, key=lambda r: r["closed_at"] or r["opened_at"] or "", reverse=True)

    # ---------------------------------------------------------------- ledger
    def _ledger(self, rows: list[dict], mode: str) -> list[dict]:
        out: list[dict] = []

        def add(r: dict, kind: str, when: str | None, price: float | None, amount: float | None, text: str = "") -> None:
            out.append({"id": f"{r['id']}-{kind}", "kind": kind, "kind_name": LEDGER_KINDS[kind], "time": _iso(when), "day": _day(when),
                        "system": r["system"], "system_name": r["system_name"], "asset": r["asset"], "asset_name": r["asset_name"],
                        "source": r["source"], "mode": r["mode"], "symbol": r["symbol"], "side": r["side"], "qty": r["qty"],
                        "price": price, "amount": None if amount is None else round(amount, 2), "note": text})

        for r in rows:
            crypto = r["asset"] == "crypto_future"
            if crypto:       # a futures position moves margin, not the full value: its cash effect is the P&L when it closes
                add(r, "open", r["opened_at"], r["entry_price"], None, f"margin used ₹{r['invested']:,.2f}")
                if r["status"] == "closed":
                    add(r, "close", r["closed_at"], r["exit_price"], r["pnl"], r["reason"] or "")
                continue
            add(r, "buy", r["opened_at"], r["entry_price"], -(r["invested"] or 0))
            if r["status"] == "closed":
                value = (r["exit_price"] or 0) * (r["qty"] or 0)
                add(r, "sell", r["closed_at"], r["exit_price"], value, r["reason"] or "")
                if r["charges"]:
                    add(r, "charge", r["closed_at"], None, -r["charges"], "estimated brokerage and taxes")
        if mode == "live":      # money you recorded by hand in Books
            for j in self.repos.journal.all():
                if j["kind"] == "trade":
                    continue
                out.append({"id": f"j-{j['id']}", "kind": j["kind"], "kind_name": LEDGER_KINDS.get(j["kind"], j["kind"]), "time": j["date"], "day": j["date"],
                            "system": j.get("strategy") or "", "system_name": SYSTEMS.get(j.get("strategy") or "", "—"), "asset": "", "asset_name": "—",
                            "source": "Manual", "mode": "live", "symbol": j.get("symbol"), "side": None, "qty": None, "price": None,
                            "amount": j["amount"], "note": j.get("note") or ""})
        return sorted(out, key=lambda e: (e["time"] or "", e["id"]), reverse=True)

    # ---------------------------------------------------------------- summary
    @staticmethod
    def summarise(rows: list[dict]) -> dict:
        closed = [r for r in rows if r["status"] == "closed" and r["pnl"] is not None]
        wins = [r for r in closed if r["pnl"] > 0]
        gross_win = sum(r["pnl"] for r in wins)
        gross_loss = -sum(r["pnl"] for r in closed if r["pnl"] <= 0)

        def group(key: str, label=lambda r, k: k) -> list[dict]:
            g: dict[str, dict] = defaultdict(lambda: {"pnl": 0.0, "trades": 0, "wins": 0})
            for r in closed:
                k = r[key] if key != "month" else r["closed_day"][:7]
                g[k]["pnl"] += r["pnl"]
                g[k]["trades"] += 1
                g[k]["wins"] += 1 if r["pnl"] > 0 else 0
            return [{"key": k, "label": label({}, k), "pnl": round(v["pnl"], 2), "trades": v["trades"], "wins": v["wins"]} for k, v in sorted(g.items())]

        return {
            "realised_pnl": round(sum(r["pnl"] for r in closed), 2), "trades": len(closed), "wins": len(wins),
            "win_rate_pct": round(len(wins) / len(closed) * 100, 1) if closed else None,
            "profit_factor": round(gross_win / gross_loss, 2) if gross_loss > 0 else None,
            "charges": round(sum(r["charges"] or 0 for r in closed), 2),
            "open": len([r for r in rows if r["status"] == "open"]),
            "open_invested": round(sum(r["invested"] or 0 for r in rows if r["status"] == "open"), 2),
            "by_system": group("system", lambda _, k: SYSTEMS.get(k, k)),
            "by_asset": group("asset_name"),
            "by_source": group("source"),
            "by_month": group("month"),
        }

    # ---------------------------------------------------------------- public
    def reports(self, start: str | None = None, end: str | None = None, mode: str = "live") -> dict:
        if mode not in ("live", "paper"):
            raise Unprocessable("mode must be live or paper")
        every = self.records(mode)

        def inside(day: str) -> bool:
            return bool(day) and (not start or day >= start) and (not end or day <= end)

        # the period applies to when a trade closed (open positions are always shown: they are open now)
        rows = [r for r in every if r["status"] == "open" or inside(r["closed_day"])]
        ledger = [e for e in self._ledger(every, mode) if inside(e["day"])]
        return {"mode": mode, "rows": rows, "ledger": ledger, "summary": self.summarise(rows),
                "systems": SYSTEMS, "assets": ASSETS,
                "note": "Built only from transactions made in this app. Real-money crypto orders are placed on Mudrex and are not recorded here."
                        if mode == "live" else "Built only from transactions made in this app."}
