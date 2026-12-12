"""Real-time Upstox prices and order / position / GTT updates, streamed to the app (Server-Sent Events)."""
from __future__ import annotations

import asyncio
import json
import re

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from screener.repositories import Repositories

from ..dependencies import get_repositories
from ..services.live import LiveHub

router = APIRouter(prefix="/api", tags=["live"])

KEY_RE = re.compile(r"^[A-Z_]{2,12}\|[A-Za-z0-9 &._\-]{1,40}$")
SYMBOL_RE = re.compile(r"^[A-Z0-9&\-]{1,30}$")
FLUSH_S = 0.4          # at most ~2-3 price batches a second per app (coalesced: always the latest price)
PING_S = 15            # keeps proxies and phones from closing an idle stream


def _sse(event: str, data) -> str:
    return f"event: {event}\ndata: {json.dumps(data, separators=(',', ':'), default=str)}\n\n"


def resolve(keys: str, symbols: str, repos: Repositories) -> tuple[set[str], dict[str, str]]:
    """Instrument keys to watch, + key -> symbol for the NSE stock symbols asked for by name."""
    keyset = {k.strip() for k in keys.split(",") if KEY_RE.match(k.strip())}
    names = {s.strip().upper() for s in symbols.split(",") if SYMBOL_RE.match(s.strip().upper())}
    by_key: dict[str, str] = {}
    if names:
        from screener.settings import Settings
        from screener.universe import Universe

        try:
            for st in Universe(Settings.load({}), repos).stocks():
                if st.symbol in names and st.upstox_key:
                    by_key[st.upstox_key] = st.symbol
        except Exception:
            pass
    return keyset | set(by_key), by_key


@router.get("/live", summary="Live prices + order updates from the Upstox WebSockets, as Server-Sent Events. "
                              "?keys=NSE_EQ|INE…,…&symbols=TCS,INFY")
async def live(request: Request, keys: str = "", symbols: str = "", repos: Repositories = Depends(get_repositories)):
    keyset, by_key = resolve(keys, symbols, repos)
    hub = LiveHub.get()
    client = hub.connect(keyset, asyncio.get_running_loop())

    async def stream():
        try:
            yield _sse("hello", {"symbols": by_key, "status": hub.status()})
            status = hub.status()
            while True:
                if await request.is_disconnected():
                    break
                try:
                    await asyncio.wait_for(client.wake.wait(), PING_S)
                except (asyncio.TimeoutError, TimeoutError):
                    yield ": ping\n\n"
                client.wake.clear()
                quotes, client.quotes = client.quotes, {}
                events, client.events = client.events, []
                if quotes:
                    yield _sse("quotes", quotes)
                for name, data in events:
                    yield _sse(name, data)
                now = hub.status()
                if now != status:
                    status = now
                    yield _sse("status", now)
                await asyncio.sleep(FLUSH_S)
        finally:
            hub.disconnect(client)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no", "Connection": "keep-alive"})
