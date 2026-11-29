"""
Thin wrapper around the official Upstox SDK (upstox-python-sdk).

Login, profile, daily candles and LTP. Orders live in orders.py, account views in broker.py.

Login flow (Upstox access tokens expire daily ~3:30 AM IST):
  1. login_url()  -> open in browser, sign in
  2. Upstox redirects to UPSTOX_REDIRECT_URI?code=XXXX
  3. exchange_code(code) -> access token (saved in the database via TokenStore)
"""
from __future__ import annotations

import logging
import time
from datetime import date, timedelta
from urllib.parse import urlencode

import pandas as pd

from .settings import Settings, TokenStore

log = logging.getLogger("screener")

API_VERSION = "2.0"


class UpstoxClient:
    """Authenticated access to the Upstox SDK for one Settings (token, keys)."""

    LOGIN_DIALOG = "https://api.upstox.com/v2/login/authorization/dialog"
    MAX_DAYS_PER_CALL = 3000      # v3 'days' unit allows up to ~10 years per call
    LTP_BATCH = 400               # Upstox accepts up to 500 keys per quote call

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
            grant_type="authorization_code",
        )
        token = resp.access_token
        TokenStore(self.s.db_file).save(token)
        self.s.upstox_access_token = token
        return token

    def connect(self):
        """(sdk module, authenticated ApiClient). Raises RuntimeError when not logged in."""
        if not self.s.upstox_access_token:
            raise RuntimeError("No Upstox access token. Run `python main.py login` or use Connect Upstox in the UI.")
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
                instrument_key, "days", 1, chunk_end.isoformat(), chunk_start.isoformat()
            )
            candles = (resp.data.candles if resp and resp.data else None) or []
            if candles:
                frames.append(pd.DataFrame(candles, columns=["Date", "Open", "High", "Low", "Close", "Volume", "OI"]))
            chunk_end = chunk_start - timedelta(days=1)
            time.sleep(0.05)  # stay well inside rate limits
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

    def market_status(self, exchange: str = "NSE") -> str:
        sdk, api = self.connect()
        return sdk.MarketHolidaysAndTimingsApi(api).get_market_status(exchange).data.status
