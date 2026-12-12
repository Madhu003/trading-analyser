"""
Real-time Upstox data, pushed to the app.

    Upstox ── WebSocket ──► this server (one connection each, shared by every open app) ── SSE ──► phones / browsers

  - Market data feed V3  wss://api.upstox.com/v3/feed/market-data-feed   (protobuf, "ltpc" mode: last price + prev close)
  - Portfolio stream     wss://api.upstox.com/v2/feed/portfolio-stream-feed (JSON: order / position / GTT updates)

Our own small client (websocket-client) instead of the SDK's streamers: the SDK turns TLS certificate checks off and its
threads are not daemons. We reuse the SDK's protobuf schema only. TLS is verified, keepalive pings every 20 s,
exponential backoff on drops, a 401 waits for a new Upstox login, and a new login reconnects with the new token.

Nothing here is cached for later: prices live in memory only while someone is watching; sockets close when nobody is.
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

from screener.constants import LOGGER_NAME

log = logging.getLogger(LOGGER_NAME)

MARKET_URL = "wss://api.upstox.com/v3/feed/market-data-feed"
PORTFOLIO_URL = "wss://api.upstox.com/v2/feed/portfolio-stream-feed?update_types=order%2Cposition%2Cgtt_order"
IDLE_CLOSE_S = 60          # close the Upstox sockets this long after the last app disconnects
MAX_KEYS = 1000            # per app connection (Upstox allows far more per socket in ltpc mode)


def current_token() -> str:
    """The Upstox access token the rest of the app uses (Connect Upstox login, else .env)."""
    from screener.settings import Settings

    try:
        return Settings.load({}).upstox_access_token or ""
    except Exception:
        return ""


# ─────────────────────────────────────────────────────────────── one Upstox socket, kept alive
class UpstoxSocket:
    """A WebSocket to Upstox in a daemon thread, reconnecting with backoff while `wanted()` is true."""

    def __init__(self, name: str, url: str, on_message: Callable[[Any], None],
                 on_open: Callable[["UpstoxSocket"], None] | None = None,
                 token: Callable[[], str] = current_token, wanted: Callable[[], bool] = lambda: True):
        self.name, self.url = name, url
        self._on_message, self._on_open = on_message, on_open
        self._token, self._wanted = token, wanted
        self.ws = None
        self.state = "idle"                 # idle | connecting | open | no_token | unauthorized | retrying
        self.error: str | None = None
        self._used_token = ""
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    # public ------------------------------------------------------------------
    def ensure_running(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name=f"upstox-{self.name}", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._close()

    def send(self, payload: dict) -> bool:
        ws = self.ws
        if not ws or not ws.sock or not ws.sock.connected:
            return False
        try:
            import websocket

            ws.send(json.dumps(payload).encode(), opcode=websocket.ABNF.OPCODE_BINARY)
            return True
        except Exception as exc:
            log.info("[LIVE] %s send failed: %s", self.name, exc)
            return False

    def token_changed(self) -> bool:
        return bool(self._used_token) and current_token() != self._used_token

    def reconnect(self) -> None:
        """Drop the connection; the loop opens a new one (e.g. after a new Upstox login)."""
        self._close()

    # internals ---------------------------------------------------------------
    def _close(self) -> None:
        ws = self.ws
        if ws:
            try:
                ws.close()
            except Exception:
                pass

    def _run(self) -> None:
        import websocket

        attempt = 0
        while not self._stop.is_set() and self._wanted():
            token = self._token()
            if not token:
                self.state, self.error = "no_token", "Upstox not connected"
                self._stop.wait(20)
                continue
            if self.state == "unauthorized" and token == self._used_token:
                self._stop.wait(20)            # Upstox refused this token: wait for a new login
                continue
            self._used_token = token
            self.state, unauthorized = "connecting", False

            def on_open(ws):
                nonlocal attempt
                attempt = 0
                self.state, self.error = "open", None
                log.info("[LIVE] %s connected", self.name)
                if self._on_open:
                    self._on_open(self)

            def on_message(ws, msg):
                try:
                    self._on_message(msg)
                except Exception:
                    log.exception("[LIVE] %s message handling failed", self.name)

            def on_error(ws, err):
                nonlocal unauthorized
                self.error = f"{err}"[:200]
                if "401" in str(err) or "403" in str(err):
                    unauthorized = True

            self.ws = websocket.WebSocketApp(self.url, header={"Authorization": f"Bearer {token}", "Accept": "*/*"},
                                             on_open=on_open, on_message=on_message, on_error=on_error)
            try:
                # TLS verified against certifi's CA bundle (the SDK turns verification off); keepalive pings so a
                # dead link is noticed within ~30 s
                import certifi
                import ssl

                self.ws.run_forever(ping_interval=20, ping_timeout=10,
                                    sslopt={"cert_reqs": ssl.CERT_REQUIRED, "ca_certs": certifi.where(), "check_hostname": True})
            except Exception as exc:
                self.error = f"{exc}"[:200]
            self.ws = None
            if self._stop.is_set() or not self._wanted():
                break
            if unauthorized:
                self.state = "unauthorized"
                log.warning("[LIVE] %s: Upstox refused the token — waiting for a new login", self.name)
                continue
            attempt += 1
            wait = min(60.0, 2 ** min(attempt, 6)) + random.uniform(0, 1)
            self.state = "retrying"
            log.info("[LIVE] %s closed (%s) — reconnecting in %.0fs", self.name, self.error or "no error", wait)
            self._stop.wait(wait)
        self.state = "idle"


# ─────────────────────────────────────────────────────────────── decoding
def decode_market(buf: bytes) -> dict[str, dict]:
    """Protobuf FeedResponse → {instrument_key: {ltp, cp, ltt}} (ltpc mode, also reads full-mode ltpc)."""
    from google.protobuf import json_format
    from upstox_client.feeder.proto import MarketDataFeedV3_pb2 as pb

    msg = json_format.MessageToDict(pb.FeedResponse.FromString(buf))
    out = {}
    for key, feed in (msg.get("feeds") or {}).items():
        ltpc = feed.get("ltpc") or ((feed.get("fullFeed") or {}).get("marketFF") or {}).get("ltpc") \
            or ((feed.get("fullFeed") or {}).get("indexFF") or {}).get("ltpc") \
            or ((feed.get("firstLevelWithGreeks") or {}).get("ltpc"))
        if not ltpc or ltpc.get("ltp") is None:
            continue
        out[key] = {"key": key, "ltp": float(ltpc["ltp"]), "cp": float(ltpc["cp"]) if ltpc.get("cp") is not None else None,
                    "ltt": int(ltpc["ltt"]) if ltpc.get("ltt") else None}
    return out


ORDER_FIELDS = ("update_type", "order_id", "status", "status_message", "trading_symbol", "instrument_token",
                "transaction_type", "order_type", "product", "quantity", "filled_quantity", "pending_quantity",
                "average_price", "price", "trigger_price", "tag", "exchange_timestamp", "gtt_order_id", "type",
                "realised", "unrealised", "last_price", "pnl")


def decode_portfolio(raw: str | bytes) -> dict | None:
    """JSON portfolio update → a compact dict (never the access token or anything else we don't need)."""
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    out = {k: data[k] for k in ORDER_FIELDS if k in data}
    return out or None


# ─────────────────────────────────────────────────────────────── app connections + fan-out
@dataclass
class Client:
    keys: set[str]
    loop: asyncio.AbstractEventLoop
    wake: asyncio.Event = field(default_factory=asyncio.Event)
    quotes: dict[str, dict] = field(default_factory=dict)     # latest per key, coalesced between flushes
    events: list[tuple[str, dict]] = field(default_factory=list)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])

    def push_quote(self, q: dict) -> None:
        self.quotes[q["key"]] = q
        self.wake.set()

    def push_event(self, name: str, data: dict) -> None:
        self.events.append((name, data))
        self.wake.set()


class LiveHub:
    """One market socket + one portfolio socket for the whole server, opened while any app is connected."""

    _instance: "LiveHub | None" = None
    _ilock = threading.Lock()

    @classmethod
    def get(cls) -> "LiveHub":
        with cls._ilock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    def __init__(self):
        self.clients: dict[str, Client] = {}
        self.last: dict[str, dict] = {}              # latest quote per subscribed key (memory only)
        self.subscribed: set[str] = set()
        self._lock = threading.Lock()
        self._last_client_at = time.time()
        self.market = UpstoxSocket("market", MARKET_URL, self._on_market, self._resubscribe, wanted=self._wanted)
        self.portfolio = UpstoxSocket("portfolio", PORTFOLIO_URL, self._on_portfolio, wanted=self._wanted)
        threading.Thread(target=self._watch, name="upstox-live-watch", daemon=True).start()

    # connections ----------------------------------------------------------------
    def connect(self, keys: set[str], loop: asyncio.AbstractEventLoop) -> Client:
        c = Client(set(list(keys)[:MAX_KEYS]), loop)
        with self._lock:
            self.clients[c.id] = c
            self._last_client_at = time.time()
            snapshot = [self.last[k] for k in c.keys if k in self.last]
        for q in snapshot:
            c.push_quote(q)
        self.market.ensure_running()
        self.portfolio.ensure_running()
        self._sync_subscriptions()
        return c

    def disconnect(self, c: Client) -> None:
        with self._lock:
            self.clients.pop(c.id, None)
            self._last_client_at = time.time()
        self._sync_subscriptions()

    def status(self) -> dict:
        return {"market": self.market.state, "portfolio": self.portfolio.state,
                "error": self.market.error or self.portfolio.error, "watching": len(self.subscribed)}

    # subscriptions -----------------------------------------------------------------
    def _wanted(self) -> bool:
        return bool(self.clients) or time.time() - self._last_client_at < IDLE_CLOSE_S

    def _wanted_keys(self) -> set[str]:
        with self._lock:
            return set().union(*(c.keys for c in self.clients.values())) if self.clients else set()

    def _sync_subscriptions(self) -> None:
        want = self._wanted_keys()
        add, drop = sorted(want - self.subscribed), sorted(self.subscribed - want)
        if add and self.market.send({"guid": uuid.uuid4().hex, "method": "sub", "data": {"mode": "ltpc", "instrumentKeys": add}}):
            self.subscribed |= set(add)
        if drop and self.market.send({"guid": uuid.uuid4().hex, "method": "unsub", "data": {"instrumentKeys": drop}}):
            self.subscribed -= set(drop)
            for k in drop:
                self.last.pop(k, None)

    def _resubscribe(self, sock: UpstoxSocket) -> None:
        self.subscribed = set()          # a new socket has no subscriptions
        self._sync_subscriptions()

    # incoming ------------------------------------------------------------------------
    def _deliver(self, fn: Callable[[Client], None], only_key: str | None = None) -> None:
        with self._lock:
            targets = [c for c in self.clients.values() if only_key is None or only_key in c.keys]
        for c in targets:
            try:
                c.loop.call_soon_threadsafe(fn, c)
            except RuntimeError:          # that app's event loop is gone
                pass

    def _on_market(self, msg: Any) -> None:
        if not isinstance(msg, (bytes, bytearray)):
            return
        for key, q in decode_market(bytes(msg)).items():
            self.last[key] = q
            self._deliver(lambda c, q=q: c.push_quote(q), key)

    def _on_portfolio(self, msg: Any) -> None:
        upd = decode_portfolio(msg)
        if not upd:
            return
        kind = upd.get("update_type") or "order"
        log.info("[LIVE] %s update %s %s %s", kind, upd.get("trading_symbol"), upd.get("status"), upd.get("order_id"))
        self._deliver(lambda c, u=upd, k=kind: c.push_event(k, u))

    # housekeeping ----------------------------------------------------------------------
    def _watch(self) -> None:
        """New Upstox login → reconnect both sockets with the new token; also retries pending subscriptions."""
        while True:
            time.sleep(15)
            try:
                for sock in (self.market, self.portfolio):
                    if sock.state in ("open", "unauthorized") and sock.token_changed():
                        log.info("[LIVE] new Upstox token — reconnecting %s", sock.name)
                        sock.reconnect()
                    if self._wanted() and self.clients:
                        sock.ensure_running()
                if self.market.state == "open":
                    self._sync_subscriptions()
            except Exception:
                log.exception("[LIVE] watcher failed")
