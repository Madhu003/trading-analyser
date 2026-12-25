"""
Crypto futures on Mudrex (9/21 EMA + 200 EMA, 24/7): connect the account, backtest, and start / stop the bot.

The bot only starts after a preview + one-time confirmation (like the stock autopilot). The app's PAPER mode
forces a dry run. The bot runs in a background thread of this process (CRYPTO_BOT=off disables it).
"""
from __future__ import annotations

import logging
import os
import re
import socket
import time
from threading import Lock
from typing import Any

import pandas as pd

from crypto.backtester import KlineError, closed_only, fetch_klines, http_status
from crypto.backtester import run as run_backtest
from crypto.bot import BOT_IDS, CryptoBot, LiveExchange, StateStore, _iso, heartbeat, utc_now
from crypto.config import (MAX_LEVERAGE, MAX_MARGIN_INR, MAX_SYMBOLS, SUB_HOUR_BACKTEST_COINS,
                           SUB_HOUR_BACKTEST_DAYS, CryptoConfig, SecretStore, api_secret, mask)
from screener.constants import LOGGER_NAME, ORDER_MODE_PAPER
from screener.orders import ConfirmationTokens, OrderError
from screener.paper import TradingMode
from screener.repositories import Repositories

from ..config import AppConfig
from ..errors import Unprocessable

log = logging.getLogger(LOGGER_NAME)

KIND_CRYPTO = "crypto_start"
SECRET_RE = re.compile(r"^[A-Za-z0-9_\-.=+/]{16,256}$")
_backtest_cache: dict[tuple, tuple[float, dict]] = {}
_coin_cache: dict[str, tuple[int, str | bool]] = {}
COIN_RENAMES = {"MATIC": "POL", "FTM": "S", "MKR": "SKY", "EOS": "A"}   # old ticker → Mudrex's current one
ACCOUNT_TTL = 20            # seconds a Mudrex balance / positions read is reused (pages poll; Mudrex rate-limits)
_account_cache: dict[str, tuple[float, dict]] = {}


def _account_error(exc: Exception) -> str:
    status = http_status(exc)
    if status in (401, 403):
        return "Mudrex refused the API secret (expired, revoked or missing futures permission) — connect again"
    return f"{exc.__class__.__name__}: {exc}"[:200]


class CryptoService:
    def __init__(self, repos: Repositories, bot: str | None = None):
        self.repos = repos
        self.bot = bot if bot in BOT_IDS else "ema"
        self.store = StateStore(repos, self.bot)

    # ---------------------------------------------------------------- connection
    def _connection(self) -> dict[str, Any]:
        secret, source = api_secret(self.repos)
        return {"connected": bool(secret), "source": source or None, "hint": mask(secret) if secret else None,
                "saved_at": SecretStore(self.repos).saved_at() if source == "app" else None}

    def account(self, fresh: bool = False) -> dict[str, Any] | None:
        """Balance + open positions of the connected Mudrex account (INR futures), cached briefly. None = not connected."""
        secret, _ = api_secret(self.repos)
        if not secret:
            return None
        key = mask(secret)
        hit = _account_cache.get(key)
        if hit and not fresh and time.time() - hit[0] < ACCOUNT_TTL:
            return hit[1]
        try:
            ex = LiveExchange(secret, "INR")         # the constructor pings Mudrex (checks the secret)
            out: dict[str, Any] = {"ok": True, "currency": "INR", "balance": ex.balance(), "positions": ex.positions()}
            try:   # deposits land in the SPOT wallet; the bot trades from FUTURES
                spot = ex.spot()
                out["spot"] = {"total": float(spot.get("total") or 0), "withdrawable": float(spot.get("withdrawable") or 0)}
            except Exception as exc:
                out["spot"] = {"error": _account_error(exc)}
        except Exception as exc:
            out = {"ok": False, "error": _account_error(exc)}
        out["checked_at"] = utc_now().isoformat(timespec="seconds")
        _account_cache.clear()
        _account_cache[key] = (time.time(), out)
        return out

    def check_coins(self, text: str) -> dict[str, Any]:
        """
        A pasted list ("BTC, ETH, SOL …") → the coins Mudrex trades as USDT perpetuals (checked live on its public
        candles), and the ones skipped with the reason. Results are remembered for 6 hours.
        """
        from concurrent.futures import ThreadPoolExecutor

        from crypto.config import STABLECOINS

        seen: list[str] = []
        for tok in re.split(r"[\s,;]+", str(text or "").upper()):
            base = re.sub(r"[^A-Z0-9]", "", tok)
            base = base[:-4] if base.endswith("USDT") and len(base) > 4 else base
            if base and base not in seen:
                seen.append(base)
        if len(seen) > 300:
            raise Unprocessable("Paste at most 300 coins")
        skipped = [{"coin": b, "reason": "stablecoin — its price doesn't trend"} for b in seen if b in STABLECOINS]
        todo = [b for b in seen if b not in STABLECOINS]
        now = int(time.time())

        def one(base: str):
            """→ (coin, Mudrex symbol | False = not traded | None = couldn't check)."""
            hit = _coin_cache.get(base)
            if hit and now - hit[0] < 6 * 3600:
                return base, hit[1]
            # renamed coins, and tiny-price coins Mudrex lists per 1,000 (same chart, price × 1000)
            for cand in dict.fromkeys([COIN_RENAMES.get(base, base), base, f"1000{base}"]):
                try:
                    if len(fetch_klines(f"{cand}USDT", "1h", 3600, now - 4 * 3600, now)) > 0:
                        _coin_cache[base] = (now, f"{cand}USDT")
                        return base, f"{cand}USDT"
                except KlineError:
                    continue
                except Exception:
                    return base, None                      # network trouble: not remembered
            _coin_cache[base] = (now, False)
            return base, False
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(one, todo))
        valid = list(dict.fromkeys(sym for _, sym in results if sym))
        renamed = [{"coin": b, "as": sym} for b, sym in results if sym and sym != f"{b}USDT"]
        skipped += [{"coin": b, "reason": "not traded on Mudrex futures" if sym is False else "couldn't check — try again"}
                    for b, sym in results if not sym]
        return {"valid": valid, "renamed": renamed, "skipped": skipped, "max": MAX_SYMBOLS}

    def connection(self, check: bool = False) -> dict[str, Any]:
        """For the header / Settings: connected?, masked secret, and (check=true) whether Mudrex accepts it + balance."""
        out = self._connection()
        if check and out["connected"]:
            acct = self.account(fresh=True)
            out.update(ok=acct.get("ok"), error=acct.get("error"), balance=acct.get("balance"), spot=acct.get("spot"),
                       open_positions=len(acct.get("positions") or []), checked_at=acct.get("checked_at"))
        states = [StateStore(self.repos, b).load() for b in BOT_IDS]
        running = [x for x in states if x.get("running")]
        out["bot"] = {"running": bool(running), "mode": "live" if any(x.get("mode") == "live" for x in running) else (running[0].get("mode") if running else None)}
        # the latest order / stop-loss / error events of every bot, for in-app alerts (cheap: no Mudrex call)
        evs = [e for x in states for e in (x.get("events") or []) if e.get("level") in ("trade", "error")]
        out["alerts"] = sorted(evs, key=lambda e: e.get("time") or "", reverse=True)[:10]
        return out

    def connect(self, secret: str) -> dict[str, Any]:
        """Check the secret against Mudrex (read-only: the futures balance), then keep it encrypted."""
        secret = (secret or "").strip()
        if not SECRET_RE.match(secret):
            raise Unprocessable("That doesn't look like a Mudrex API secret — copy it again from Mudrex → API keys")
        if os.getenv("MUDREX_API_SECRET"):
            raise Unprocessable("The server uses MUDREX_API_SECRET from .env — change it there")
        try:
            from mudrex import MudrexAPIError, TradeClient

            # the constructor pings Mudrex with the secret; the funds read proves futures access
            TradeClient(api_secret=secret, trade_currency="INR", timeout=15, max_retries=1).get_available_funds()
        except MudrexAPIError as exc:
            raise Unprocessable(f"Mudrex refused the secret: {exc.message}" if http_status(exc) in (401, 403)
                                else f"Mudrex error: {exc}")
        except Exception as exc:
            raise Unprocessable(f"Couldn't reach Mudrex: {exc.__class__.__name__}")
        SecretStore(self.repos).save(secret)
        _account_cache.clear()
        log.warning("[CRYPTO] Mudrex account connected (%s)", mask(secret))
        return self.connection(check=True)

    def transfer(self, amount: Any, direction: str) -> dict[str, Any]:
        """Move INR Spot → Futures (so the bot can trade it) or back. Only when you confirm it in the app."""
        secret, _ = api_secret(self.repos)
        if not secret:
            raise Unprocessable("Connect Mudrex first")
        if direction not in ("to_futures", "to_spot"):
            raise Unprocessable("direction must be to_futures or to_spot")
        try:
            value = round(float(amount), 2)
        except (TypeError, ValueError):
            raise Unprocessable("Enter an amount in ₹")
        if not 1 <= value <= 10_000_000:
            raise Unprocessable("Amount must be at least ₹1")
        to_futures = direction == "to_futures"
        try:
            ex = LiveExchange(secret, "INR")
            available = float(ex.spot().get("withdrawable") or 0) if to_futures else ex.balance()
        except Exception as exc:
            raise Unprocessable(_account_error(exc))
        if value > available + 1e-6:
            raise Unprocessable(f"Only ₹{available:,.2f} can be moved from {'Spot' if to_futures else 'Futures'}")
        try:
            res = ex.transfer_inr(f"{value:.2f}", to_futures)
        except Exception as exc:
            raise Unprocessable(f"Mudrex refused the transfer: {_account_error(exc)}")
        _account_cache.clear()
        st_note = f"Moved ₹{value:,.2f} {'Spot → Futures' if to_futures else 'Futures → Spot'}"
        self.store.update(lambda st: CryptoBot(self.store).event(st, st_note, "trade", None, {"transfer_id": res.get("id")}))
        out = self.connection(check=True)
        out["transfer"] = {"id": res.get("id"), "amount": value, "direction": direction}
        return out

    def disconnect(self) -> dict[str, Any]:
        for b in BOT_IDS:
            st = StateStore(self.repos, b).load()
            if st.get("running") and not (st.get("config") or {}).get("dry_run", True):
                raise Unprocessable("Stop the live bots before disconnecting Mudrex")
        SecretStore(self.repos).clear()
        _account_cache.clear()
        log.warning("[CRYPTO] Mudrex disconnected")
        return self.connection()

    # ---------------------------------------------------------------- the bots (one per strategy, side by side)
    def bots(self) -> list[dict[str, Any]]:
        from crypto.strategies import STRATEGIES

        out = []
        for b in BOT_IDS:
            st = StateStore(self.repos, b).load()
            cfg = st.get("config") or {}
            out.append({"id": b, "label": STRATEGIES[b]["label"], "running": bool(st.get("running")), "mode": st.get("mode"),
                        "symbols": cfg.get("symbols") or [], "timeframe": cfg.get("timeframe"), "started_at": st.get("started_at")})
        return out

    # ---------------------------------------------------------------- status
    def status(self, account: bool = True) -> dict[str, Any]:
        st = self.store.load()
        conn = self._connection()
        cfg = CryptoConfig.from_dict(st.get("config")) if st.get("config") else CryptoConfig.from_dict({"strategy": self.bot})
        out: dict[str, Any] = {
            "connection": conn, "app_mode": TradingMode.get(self.repos),
            "defaults": CryptoConfig().public(), "config": cfg.public(), "selected": self.bot, "bots": self.bots(),
            "bot": {k: st.get(k) for k in ("running", "mode", "started_at", "stopped_at", "last_tick", "next_tick")},
            "signals": st.get("signals") or {}, "events": (st.get("events") or [])[:100],
            "paper": st.get("paper") or None, "account": None,
            "runner": {"alive": time.time() - float((st.get("runner") or {}).get("beat", 0)) < 120},
        }
        if account and conn["connected"]:
            out["account"] = self.account()
        return out

    # ---------------------------------------------------------------- backtest
    def backtest(self, raw: dict[str, Any]) -> dict[str, Any]:
        try:
            cfg = CryptoConfig.from_dict(raw)
            days = int(raw.get("days") or 365)
        except (ValueError, TypeError) as exc:
            raise Unprocessable(str(exc))
        notes = []
        if cfg.bar_seconds < 3600:
            # built from 1-minute candles (1,440 a day per coin): keep minute backtests short and few
            if len(cfg.symbols) > SUB_HOUR_BACKTEST_COINS:
                raise Unprocessable(f"On {cfg.timeframe} candles, backtest at most {SUB_HOUR_BACKTEST_COINS} coins at a time "
                                    f"(they're built from 1-minute candles) — or pick 1h or longer for many coins")
            if days > SUB_HOUR_BACKTEST_DAYS:
                notes.append(f"{cfg.timeframe} backtests cover the last {SUB_HOUR_BACKTEST_DAYS} days (built from 1-minute candles)")
                days = SUB_HOUR_BACKTEST_DAYS
        elif not 30 <= days <= 1095:
            raise Unprocessable("days must be 30 to 1095")
        end = int(time.time()) // cfg.bar_seconds * cfg.bar_seconds   # whole candles → cacheable
        key = (tuple(cfg.symbols), cfg.timeframe, cfg.leverage, cfg.risk_per_trade_pct, cfg.style, days, end,
               tuple(tuple(v) if isinstance(v, list) else v for v in (getattr(cfg, k) for k in cfg.EDITABLE)))
        hit = _backtest_cache.get(key)
        if hit and time.time() - hit[0] < 600:
            return hit[1]
        try:
            res = run_backtest(cfg, days, end)
        except KlineError as exc:
            raise Unprocessable(str(exc))
        except Exception as exc:
            raise Unprocessable(f"Mudrex candles unavailable: {exc.__class__.__name__}: {exc}")
        out = {"config": cfg.public(), "days": days, "symbols": {}, "notes": notes}
        for sym, r in res.items():
            curve = pd.Series(r["curve"], index=pd.DatetimeIndex(r["times"]))
            daily = curve.resample("1D").last().dropna()
            out["symbols"][sym] = {
                "metrics": r["metrics"], "from": r["from"], "to": r["to"], "bars": r["bars"],
                "trades": r["trades"][-300:][::-1],
                "curve": [{"time": t.strftime("%Y-%m-%d"), "value": round(float(v) / 100, 2)} for t, v in daily.items()],
            }
        _backtest_cache.clear()
        _backtest_cache[key] = (time.time(), out)
        return out

    # ---------------------------------------------------------------- start / stop
    def preview(self, raw: dict[str, Any]) -> dict[str, Any]:
        """Check a bot setup and issue a one-time confirm token. Nothing starts here."""
        paper_app = TradingMode.get(self.repos) == ORDER_MODE_PAPER
        try:
            cfg = CryptoConfig.from_dict({**raw, **({"dry_run": True} if paper_app else {})})
        except (ValueError, TypeError) as exc:
            raise Unprocessable(str(exc))
        checks: list[dict] = []

        def check(name: str, ok: bool, blocking: bool, detail: str) -> None:
            checks.append({"check": name, "ok": ok, "blocking": blocking, "detail": detail})

        st = StateStore(self.repos, cfg.strategy).load()
        check("Not already running", not st.get("running"), True,
              f"the {cfg.strategy} bot is stopped" if not st.get("running") else f"the {cfg.strategy} bot is already running — stop it first, or start a different strategy")
        if not cfg.dry_run:     # two real bots on one coin would fight over one Mudrex position; dry runs have their own virtual accounts
            clash = []
            for other in BOT_IDS:
                if other == cfg.strategy:
                    continue
                o = StateStore(self.repos, other).load()
                oc = o.get("config") or {}
                if o.get("running") and o.get("mode") == "live":
                    clash += [f"{c} ({other})" for c in oc.get("symbols") or [] if c in cfg.symbols]
            check("Coins not used by another live bot", not clash, True,
                  "none of these coins is traded by another live bot" if not clash else "already traded live by: " + ", ".join(clash) + " — pick other coins or stop that bot")
        conn = self._connection()
        if paper_app and not raw.get("dry_run", True) in (True, "true"):
            check("Dry run", True, False, "the app is in PAPER mode, so the bot runs as a dry run")
        check("Mudrex connected", conn["connected"], not cfg.dry_run,
              f"API secret {conn['hint']} ({conn['source']})" if conn["connected"]
              else "not connected — a dry run still works with ₹10,000 of virtual money")
        now = time.time()

        def candles(sym: str):
            try:
                return sym, closed_only(fetch_klines(sym, cfg.aggregation, cfg.bar_seconds,
                                                     int(now) - cfg.bar_seconds * (cfg.ema_trend + 10), int(now)), cfg.bar_seconds, now), None
            except Exception as exc:
                return sym, None, exc
        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(max_workers=6) as pool:
            for sym, df, exc in pool.map(candles, cfg.symbols):
                if exc is not None:
                    check(f"{sym} candles", False, True, f"{exc}")
                else:
                    check(f"{sym} candles", len(df) >= cfg.ema_trend + 2, True,
                          f"{len(df)} closed {cfg.timeframe} candles, last close {df['close'].iloc[-1]:,} USDT" if len(df)
                          else "no candles")
        balance = None
        if conn["connected"]:
            try:
                ex = LiveExchange(api_secret(self.repos)[0], cfg.trade_currency)
                balance = ex.balance()
                spot_note = ""
                if balance <= 0:
                    try:
                        spot_free = float(ex.spot().get("withdrawable") or 0)
                        spot_note = f" — ₹{spot_free:,.2f} is in your Spot wallet: move it to Futures first" if spot_free > 0 else " — deposit INR in Mudrex, then move it to Futures"
                    except Exception:
                        pass
                check("Futures balance", balance > 0, not cfg.dry_run, f"₹{balance:,.2f} available ({cfg.trade_currency} futures wallet){spot_note}")
                for sym in cfg.symbols:
                    a = ex.asset(sym)
                    mx = int(float(a.get("max_leverage") or cfg.leverage))
                    check(f"{sym} leverage", cfg.leverage <= mx, True,
                          f"{cfg.leverage}x isolated (asset allows up to {mx}x; app cap {MAX_LEVERAGE}x)")
            except Exception as exc:
                check("Mudrex account", False, not cfg.dry_run, f"couldn't read it: {_account_error(exc)}")
        blocked = [c["check"] for c in checks if c["blocking"] and not c["ok"]]
        money = ("DRY RUN — nothing is sent to Mudrex; trades are simulated" if cfg.dry_run else
                 "REAL money — orders go to your Mudrex futures account by themselves, 24/7, without asking again")
        steps = [
            f"{money}",
            (f"COIN-STYLE (spot-like): every {cfg.timeframe} candle close (+2 s), for {', '.join(cfg.symbols)}: BUY when EMA "
             f"{cfg.ema_fast} crosses above EMA {cfg.ema_slow} and the close is above EMA {cfg.ema_trend}; SELL back to cash on the "
             f"bearish crossover. Never short, 1x only (no borrowed money). Runs on Mudrex futures (its API has no spot orders), "
             f"so small funding fees apply")
            if cfg.spot else
            (f"Every {cfg.timeframe} candle close (+2 s), for {', '.join(cfg.symbols)}: LONG when EMA {cfg.ema_fast} crosses above "
             f"EMA {cfg.ema_slow} and the close is above EMA {cfg.ema_trend}; SHORT on the opposite"),
            f"Each order carries an exchange stop-loss {cfg.atr_stop_mult:g} × ATR({cfg.atr_period}) away"
            + (f", kept between {cfg.stop_min_pct:g}% and {cfg.stop_max_pct:g}% of the price" if cfg.stop_min_pct else "")
            + "; the opposite crossover closes it",
            f"Costs: {cfg.fee_round_trip_pct:g}% taker fees per round trip + funding every 8 h while a position is open "
            f"(~{cfg.funding_rate_8h_pct:g}%) — fewer, longer {cfg.timeframe} trades keep fee drag low; no daily square-off (24/7)",
            f"Risk {cfg.risk_per_trade_pct:g}% of the balance per trade, at most ₹{cfg.max_margin_inr:,.0f} margin per trade, "
            f"{cfg.leverage}x ISOLATED, margin in {cfg.trade_currency}",
            "It never opens a second position in the same symbol; it only touches the symbols above",
            "You can stop it any time, or stop and close every position it holds",
        ]
        pv = {"kind": KIND_CRYPTO, "action": "CRYPTO_START", "symbol": "CRYPTO", "plan": cfg.to_dict(),
              "mode": "dry_run" if cfg.dry_run else "live", "checks": checks, "blocked_by": blocked, "steps": steps,
              "balance": balance}
        if not blocked:
            pv.update(confirm_token=ConfirmationTokens.issue(pv), expires_in=ConfirmationTokens.TTL)
        return pv

    def start(self, token: str) -> dict[str, Any]:
        try:
            pv = ConfirmationTokens.redeem(token, KIND_CRYPTO)
        except OrderError as exc:
            raise Unprocessable(str(exc))
        cfg = CryptoConfig.from_dict(pv["plan"])
        if not cfg.dry_run and TradingMode.get(self.repos) == ORDER_MODE_PAPER:
            raise Unprocessable("The app switched to PAPER mode after this preview — check again")
        store = StateStore(self.repos, cfg.strategy)
        bot = CryptoBot(store)
        now = time.time()
        first = _iso(bot.last_closed_open(now, cfg.bar_seconds))

        def run(st: dict) -> None:
            if st.get("running"):
                raise Unprocessable(f"The {cfg.strategy} bot is already running")
            if cfg.dry_run and not st.get("paper", {}).get("positions"):
                st["paper"] = {}       # a fresh virtual account for a new dry run
            st.update(running=True, mode="dry_run" if cfg.dry_run else "live", config=cfg.to_dict(),
                      started_at=utc_now().isoformat(timespec="seconds"), stopped_at=None,
                      # act from the NEXT candle close — never on a crossover that is up to an hour old
                      last_candle={s: first for s in cfg.symbols}, next_tick=_iso(bot.next_wake(now, cfg.bar_seconds)))
            bot.event(st, f"Bot started ({'DRY RUN' if cfg.dry_run else 'LIVE — real money'}): {', '.join(cfg.symbols)}, "
                          f"{cfg.timeframe}, {cfg.leverage}x isolated, risk {cfg.risk_per_trade_pct:g}%/trade", "warn")

        store.update(run)
        log.warning("[CRYPTO] %s bot started in %s mode", cfg.strategy, "DRY RUN" if cfg.dry_run else "LIVE")
        self.bot, self.store = cfg.strategy, store
        return self.status()

    def stop(self, close_all: bool, bot: str | None = None) -> dict[str, Any]:
        if bot in BOT_IDS:
            self.bot, self.store = bot, StateStore(self.repos, bot)
        try:
            CryptoBot(self.store).stop(close_all)
        except Exception as exc:
            raise Unprocessable(f"Stop failed: {exc}")
        return self.status()


class CryptoManualService:
    """Crypto by hand: preview → confirm → place, in the app's trading mode (paper / live)."""

    def __init__(self, repos: Repositories):
        from crypto.manual import ManualCrypto

        self.m = ManualCrypto(repos, TradingMode.get(repos))

    def _run(self, fn, *args):
        try:
            return fn(*args)
        except (OrderError, ValueError, KlineError) as exc:
            raise Unprocessable(str(exc))
        except Exception as exc:
            raise Unprocessable(_account_error(exc))

    def positions(self) -> dict[str, Any]:
        return self._run(self.m.positions)

    def preview(self, raw: dict[str, Any]) -> dict[str, Any]:
        return self._run(self.m.preview_open, raw)

    def place(self, token: str) -> dict[str, Any]:
        out = self._run(self.m.place_open, token)
        _account_cache.clear()
        return out

    def preview_close(self, symbol: str) -> dict[str, Any]:
        return self._run(self.m.preview_close, symbol)

    def close(self, token: str) -> dict[str, Any]:
        out = self._run(self.m.place_close, token)
        _account_cache.clear()
        return out

    def reset_paper(self) -> dict[str, Any]:
        if not self.m.paper:
            raise Unprocessable("Switch the app to paper trading to reset the paper crypto account")
        return self.m.reset_paper()


class CryptoScheduler:
    """Background thread: runs the bot 2 s after every candle close while it is started."""

    INTERVAL = 10
    _started = False
    _lock = Lock()

    @classmethod
    def enabled(cls) -> bool:
        return os.getenv("CRYPTO_BOT", "on").strip().lower() not in ("0", "off", "false", "no")

    @classmethod
    def start(cls, config: AppConfig) -> None:
        import threading

        if not cls.enabled():
            log.info("[CRYPTO] bot runner off in this process (CRYPTO_BOT=off)")
            return
        with cls._lock:
            if cls._started:
                return
            cls._started = True
        who = f"app:{socket.gethostname()}:{os.getpid()}"

        def notify(title: str, body: str) -> None:
            if not config.push_configured:
                return
            try:
                from .push import PushService

                PushService(Repositories.for_schema(None), config).send({"title": title, "body": body, "url": "/#/s/crypto/today"})
            except Exception as exc:
                log.info("[CRYPTO] push failed: %s", exc)

        def loop():
            log.info("[CRYPTO] bot runner on (checks every %ss)", cls.INTERVAL)
            while True:
                try:
                    repos = Repositories.for_schema(None)
                    main = StateStore(repos)
                    st = main.load()
                    if (st.get("manual_paper") or {}).get("positions") and TradingMode.get(repos) == ORDER_MODE_PAPER:
                        from crypto.manual import ManualCrypto

                        for sym in ManualCrypto(repos, ORDER_MODE_PAPER, main).check_paper_stops():
                            notify(f"Crypto (paper): stop-loss {sym}", "closed at the live price")
                    if ((st.get("manual_trails") or {}).get("live")):      # trailing stops of live positions opened by hand
                        from crypto.manual import ManualCrypto

                        try:
                            ManualCrypto(repos, "live", main).trail_stops()
                        except Exception as exc:
                            log.info("[CRYPTO] manual trailing stop: %s", exc)
                    from crypto.dca import Dca

                    Dca(repos).tick(notify)               # scheduled DCA buys (tracked, nothing is sent to Mudrex)
                    for bot_id in BOT_IDS:                # every strategy's bot runs on its own, side by side
                        try:
                            store = StateStore(repos, bot_id)
                            bst = store.load()
                            if bst.get("running") and heartbeat(store, who):
                                bot = CryptoBot(store, notify=lambda t, b, _id=bot_id: notify(t, b))
                                bot.guard()                    # missing stops, break-even, the daily loss limit
                                if bot.due(bst):
                                    bot.tick()
                        except Exception:
                            log.exception("[CRYPTO] %s bot tick failed", bot_id)
                except Exception:
                    log.exception("[CRYPTO] tick failed")
                time.sleep(cls.INTERVAL)

        threading.Thread(target=loop, name="crypto-bot", daemon=True).start()


__all__ = ["CryptoService", "CryptoScheduler", "MAX_MARGIN_INR"]
