"""
Thin wrapper around the official Upstox SDK (upstox-python-sdk).

Login, profile, daily candles and LTP. Orders live in orders.py, account views in broker.py.

Login flow (Upstox access tokens expire daily ~3:30 AM IST):
  1. login_url()  -> open in browser, sign in
  2. Upstox redirects to UPSTOX_REDIRECT_URI?code=XXXX
  3. exchange_code(code) -> access token (saved in the database via TokenStore)
  A token from the login wins; UPSTOX_ACCESS_TOKEN in .env is used only when there is none.
  logout() revokes it at Upstox and removes it from the database.
"""
from __future__ import annotations

import logging
import os
import time
from datetime import date, timedelta
from urllib.parse import urlencode

import pandas as pd

from .constants import LOGGER_NAME, Env, Upstox
from .settings import Settings, TokenStore

log = logging.getLogger(LOGGER_NAME)
API_VERSION = Upstox.API_VERSION


def force_ipv4() -> None:
    """
    Upstox only accepts orders from the static IPs registered on the app, and those are IPv4. api.upstox.com
    also has IPv6 addresses, and a dual-stack server (Lightsail) prefers IPv6 — so orders arrived from the
    server's IPv6 address and were refused (UDAPI1154). urllib3 (used by the Upstox SDK and requests) is told
    to resolve IPv4 only. Set UPSTOX_FORCE_IPV4=0 to turn this off.
    """
    if os.getenv(Env.UPSTOX_FORCE_IPV4, "1").strip().lower() in ("0", "false", "no", "off"):
        return
    import urllib3.util.connection as conn

    conn.HAS_IPV6 = False


force_ipv4()


class UpstoxClient:
    """Authenticated access to the Upstox SDK for one Settings (token, keys)."""

    LOGIN_DIALOG = Upstox.LOGIN_DIALOG_URL
    MAX_DAYS_PER_CALL = Upstox.MAX_DAYS_PER_CALL
    LTP_BATCH = Upstox.LTP_BATCH

    def __init__(self, settings: Settings):
        self.s = settings

    @staticmethod
    def sdk():
        try:
            import upstox_client

            return upstox_client
        except ImportError as exc:
            raise RuntimeError("upstox-python-sdk is not installed: pip install upstox-python-sdk") from exc

    # ------------------------------------------------------------------ auth
    def login_url(self, state: str = "") -> str:
        if not self.s.upstox_api_key:
            raise RuntimeError("Set UPSTOX_API_KEY in backend/.env first")
        q = {"response_type": "code", "client_id": self.s.upstox_api_key, "redirect_uri": self.s.upstox_redirect_uri}
        if state:
            q["state"] = state
        return f"{self.LOGIN_DIALOG}?{urlencode(q)}"

    def exchange_code(self, code: str) -> str:
        sdk = self.sdk()
        if not (self.s.upstox_api_key and self.s.upstox_api_secret):
            raise RuntimeError("Set UPSTOX_API_KEY and UPSTOX_API_SECRET in backend/.env")
        resp = sdk.LoginApi(sdk.ApiClient(sdk.Configuration())).token(
            API_VERSION,
            code=code,
            client_id=self.s.upstox_api_key,
            client_secret=self.s.upstox_api_secret,
            redirect_uri=self.s.upstox_redirect_uri,
            grant_type=Upstox.GRANT_TYPE,
        )
        token = resp.access_token
        TokenStore(self.s.db_schema).save(token)
        self.s.upstox_access_token = token
        return token

    def logout(self) -> None:
        """Revoke the token at Upstox (best effort) and forget it locally."""
        try:
            if self.s.upstox_access_token:
                sdk, client = self.connect()
                sdk.LoginApi(client).logout(API_VERSION)
        except Exception as exc:  # an already-expired token can't be revoked — still forget it
            log.info("Upstox logout call failed (%s); clearing the saved token anyway", exc.__class__.__name__)
        finally:
            TokenStore(self.s.db_schema).clear()
            self.s.upstox_access_token = ""

    def connect(self):
        """(sdk module, authenticated ApiClient). Raises RuntimeError when not logged in."""
        if not self.s.upstox_access_token:
            raise RuntimeError("Not connected to Upstox today — click Connect Upstox (top right) and log in. "
                               "The login expires every day at 3:30 AM IST.")
        sdk = self.sdk()
        cfg = sdk.Configuration()
        cfg.access_token = self.s.upstox_access_token
        return sdk, sdk.ApiClient(cfg)

    def profile(self) -> dict:
        sdk, api = self.connect()
        data = sdk.UserApi(api).get_profile(API_VERSION).data
        return {"user_name": data.user_name, "user_id": data.user_id, "email": data.email}

    # ------------------------------------------------------------------ data
    def daily_candles(self, instrument_key: str, start: str, end: str) -> pd.DataFrame:
        """Daily OHLCV between start and end (inclusive), oldest first."""
        sdk, api = self.connect()
        history = sdk.HistoryV3Api(api)
        frames = []
        chunk_end = date.fromisoformat(end)
        first = date.fromisoformat(start)
        while chunk_end >= first:
            chunk_start = max(first, chunk_end - timedelta(days=self.MAX_DAYS_PER_CALL))
            resp = history.get_historical_candle_data1(
                instrument_key, Upstox.HISTORY_UNIT, Upstox.HISTORY_INTERVAL, chunk_end.isoformat(), chunk_start.isoformat()
            )
            candles = (resp.data.candles if resp and resp.data else None) or []
            if candles:
                frames.append(pd.DataFrame(candles, columns=Upstox.CANDLE_COLUMNS))
            chunk_end = chunk_start - timedelta(days=1)
            time.sleep(Upstox.REQUEST_PAUSE_SECONDS)  # stay well inside rate limits
        if not frames:
            return pd.DataFrame()
        df = pd.concat(frames, ignore_index=True)
        df["Date"] = pd.to_datetime(df["Date"]).dt.tz_localize(None).dt.normalize()
        return df.drop(columns=["OI"]).drop_duplicates("Date").sort_values("Date").reset_index(drop=True)

    def ltp(self, instrument_keys: list[str]) -> dict[str, float]:
        """Last traded price keyed by instrument key (NSE_EQ|ISIN)."""
        sdk, api = self.connect()
        quotes = sdk.MarketQuoteV3Api(api)
        out: dict[str, float] = {}
        for i in range(0, len(instrument_keys), self.LTP_BATCH):
            batch = instrument_keys[i : i + self.LTP_BATCH]
            resp = quotes.get_ltp(instrument_key=",".join(batch))
            for _, q in (resp.data or {}).items():
                token = getattr(q, "instrument_token", None)
                price = getattr(q, "last_price", None)
                if token and price:
                    out[token] = float(price)
        return out

    def market_status(self, exchange: str = Upstox.EXCHANGE) -> str:
        sdk, api = self.connect()
        return sdk.MarketHolidaysAndTimingsApi(api).get_market_status(exchange).data.status
