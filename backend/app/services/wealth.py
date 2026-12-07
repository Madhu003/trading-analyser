"""
Family wealth dashboard: what each person (Madhu, Meena …) holds in equity, debt and mutual funds, and the totals.

Entries are typed in by hand (bank accounts, corporate bonds, FDs …). For the person who owns this app's Upstox
account (Madhu by default) equity, mutual funds and sovereign gold bonds also come live from Upstox, so those never
need updating; everyone else's are typed in.
"""
from __future__ import annotations

import json
from typing import Any

from screener.repositories import Repositories
from screener.settings import Settings

from ..errors import AppError, NotFound, Unprocessable
from .broker import BrokerService

CATEGORIES = {
    "equity": "Equity",
    "mf": "Mutual funds",
    "gold": "Gold bonds",
    "bonds": "Corporate bonds",
    "bank": "Bank accounts",
    "debt": "FD / PPF / other",
}
# types Upstox fills in for its owner
UPSTOX_CATEGORIES = ("equity", "mf", "gold")


def is_gold(h: dict) -> bool:
    """Sovereign gold bonds (SGB…) and gold ETFs count as gold, everything else in the demat as equity."""
    sym = str(h.get("symbol") or "").upper()
    name = str(h.get("name") or "").upper()
    return sym.startswith("SGB") or "SOVEREIGN GOLD" in name or ("GOLD" in sym and ("ETF" in name or "BEES" in sym))
DEFAULT_PEOPLE = ["Madhu", "Meena"]
SETTINGS_KEY = "wealth_settings"
MAX_PEOPLE = 8


def _money(v: Any, name: str, required: bool = False) -> float | None:
    if v in (None, ""):
        if required:
            raise Unprocessable(f"{name} is required")
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise Unprocessable(f"{name} must be a number")
    if x < 0 or x != x or x > 1e12:
        raise Unprocessable(f"{name} must be 0 or more")
    return round(x, 2)


def _blank_totals() -> dict:
    return {**{c: 0.0 for c in CATEGORIES}, "total": 0.0, "invested": 0.0}


class WealthService:
    def __init__(self, settings: Settings, repos: Repositories):
        self.s = settings
        self.repos = repos

    # ---------------------------------------------------------------- settings
    def settings(self) -> dict:
        raw, _ = self.repos.kv.get(SETTINGS_KEY)
        try:
            cfg = json.loads(raw) if raw else {}
        except ValueError:
            cfg = {}
        people = [p for p in cfg.get("people") or [] if isinstance(p, str) and p.strip()] or list(DEFAULT_PEOPLE)
        owner = cfg.get("upstox_owner", people[0])
        return {"people": people, "upstox_owner": owner if owner in people else None}

    def save_settings(self, raw: dict[str, Any]) -> dict:
        cur = self.settings()
        people = cur["people"]
        if "people" in raw:
            people, seen = [], set()
            for p in raw.get("people") or []:
                name = " ".join(str(p or "").split())[:40]
                if name and name.lower() not in seen:
                    people.append(name); seen.add(name.lower())
            if not people:
                raise Unprocessable("Add at least one person")
            if len(people) > MAX_PEOPLE:
                raise Unprocessable(f"At most {MAX_PEOPLE} people")
            for old in cur["people"]:
                if old not in people and (n := self.repos.wealth.count_for(old)):
                    raise Unprocessable(f"{old} still has {n} entr{'y' if n == 1 else 'ies'} — delete or move them first")
        owner = raw.get("upstox_owner", cur["upstox_owner"]) or None
        if owner is not None and owner not in people:
            raise Unprocessable("The Upstox account must belong to one of the people")
        self.repos.kv.set(SETTINGS_KEY, json.dumps({"people": people, "upstox_owner": owner}))
        return self.dashboard(live=False)

    # ---------------------------------------------------------------- entries
    def _clean(self, raw: dict[str, Any]) -> dict:
        people = self.settings()["people"]
        owner = str(raw.get("owner") or "")
        if owner not in people:
            raise Unprocessable(f"Owner must be one of {', '.join(people)}")
        category = str(raw.get("category") or "")
        if category not in CATEGORIES:
            raise Unprocessable(f"Type must be one of {', '.join(CATEGORIES)}")
        name = " ".join(str(raw.get("name") or "").split())[:120]
        if not name:
            raise Unprocessable("Name is required (e.g. HDFC savings, SBI FD, a bond's name)")
        return {"owner": owner, "category": category, "name": name,
                "value": _money(raw.get("value"), "Current value", True),
                "invested": _money(raw.get("invested"), "Invested"),
                "note": (str(raw.get("note") or "").strip()[:500] or None)}

    def add(self, raw: dict[str, Any]) -> dict:
        self.repos.wealth.add(self._clean(raw))
        return self.dashboard(live=False)

    def update(self, item_id: int, raw: dict[str, Any]) -> dict:
        if not self.repos.wealth.update(item_id, self._clean(raw)):
            raise NotFound("Entry not found")
        return self.dashboard(live=False)

    def delete(self, item_id: int) -> dict:
        if not self.repos.wealth.delete(item_id):
            raise NotFound("Entry not found")
        return self.dashboard(live=False)

    # ---------------------------------------------------------------- dashboard
    def _part(self, fn) -> tuple[list[dict], str | None]:
        try:
            return fn(), None
        except AppError as exc:
            return [], exc.detail
        except Exception as exc:  # never let the dashboard fail because of Upstox
            return [], f"{exc.__class__.__name__}: {exc}"[:200]

    def _upstox(self) -> dict:
        """Live Upstox holdings by type: demat shares (equity), sovereign gold bonds / gold ETFs (gold), mutual funds."""
        broker = BrokerService(self.s)
        demat, demat_err = self._part(broker.holdings)
        funds, mf_err = self._part(broker.mf_holdings) if not demat_err else ([], demat_err)
        rows = {"equity": [], "gold": [], "mf": []}
        for h in demat:
            rows["gold" if is_gold(h) else "equity"].append(
                {"name": h.get("symbol"), "detail": h.get("name"), "qty": h.get("qty"),
                 "value": round(h.get("value") or 0, 2), "invested": round(h.get("invested") or 0, 2)})
        for f in funds:
            rows["mf"].append({"name": f["name"], "detail": f"folio {f['folio']}" if f.get("folio") else None, "qty": f["qty"],
                               "value": f["value"], "invested": f["invested"]})
        parts = {}
        for cat, items in rows.items():
            err = mf_err if cat == "mf" else demat_err
            parts[cat] = {"ok": err is None, "error": err, "count": len(items), "items": items,
                          "value": round(sum(x["value"] for x in items), 2), "invested": round(sum(x["invested"] for x in items), 2)}
        ok = [p for p in parts.values() if p["ok"]]
        return {"ok": bool(ok), "error": demat_err or mf_err, "parts": parts,
                "value": round(sum(p["value"] for p in ok), 2), "invested": round(sum(p["invested"] for p in ok), 2),
                "count": sum(p["count"] for p in ok)}

    def dashboard(self, live: bool = True) -> dict:
        cfg = self.settings()
        items = self.repos.wealth.all()
        upstox = self._upstox() if live and cfg["upstox_owner"] else None
        return {**cfg, "categories": CATEGORIES, "upstox_categories": list(UPSTOX_CATEGORIES), "items": items, "upstox": upstox,
                **self.totals(cfg["people"], items, cfg["upstox_owner"], upstox)}

    @staticmethod
    def totals(people: list[str], items: list[dict], upstox_owner: str | None, upstox: dict | None) -> dict:
        """Per person × type, per person, per type and overall. Value = today's worth; invested where known."""
        by_person = {p: _blank_totals() for p in people}
        for it in items:
            t = by_person.get(it["owner"])
            if t is None:
                continue
            t[it["category"]] += it["value"] or 0
            t["invested"] += it["invested"] if it.get("invested") is not None else (it["value"] or 0)
        if upstox and upstox_owner in by_person:
            for cat, part in (upstox.get("parts") or {}).items():
                if part.get("ok"):
                    by_person[upstox_owner][cat] += part["value"]
                    by_person[upstox_owner]["invested"] += part["invested"]
        overall = _blank_totals()
        for t in by_person.values():
            t["total"] = sum(t[c] for c in CATEGORIES)
            for k in overall:
                overall[k] += t[k]
        r2 = lambda d: {k: round(v, 2) for k, v in d.items()}  # noqa: E731
        return {"by_person": {p: r2(t) for p, t in by_person.items()}, "overall": r2(overall)}
