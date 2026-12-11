"""
Settings: config.yaml  <-  .env / environment  <-  per-run overrides (CLI / API).

Every strategy knob is a field here, so the CLI, the API and the UI all share
one definition. Percentages are written as percent numbers (30 = 30%).
"""
from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field, fields
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from .constants import (
    DEFAULT_DB_SCHEMA, DEFAULT_UPSTOX_REDIRECT_URI, IST, TOKEN_EXPIRY_IST, TOKEN_KV_KEY, DataSource, Env, Paths,
    MarketFilter, SameBarRule, SignalPrice, SizingMode,
    TargetAction, Timeframe, TrailMode, values,
)
from .db import SCHEMA_NAME

BACKEND_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = BACKEND_DIR / Paths.CONFIG_FILE

try:  # optional: python-dotenv
    from dotenv import load_dotenv

    load_dotenv(BACKEND_DIR / Paths.ENV_FILE)
except ImportError:
    pass


@dataclass
class Settings:
    # --- money / risk ---
    capital: float = 100_000
    sizing_mode: str = SizingMode.FIXED_AMOUNT    # fixed_amount: CAPITAL_PER_STOCK each | risk_pct: risk % of equity
    capital_per_stock: float = 5_000
    risk_per_trade_pct: float = 2.0      # used when sizing_mode = risk_pct
    stop_loss_pct: float = 30.0          # stop = entry * (1 - 30%)
    target_pct: float = 60.0             # target = entry * (1 + 60%)
    max_position_pct: float = 10.0       # cap one position at 10% of equity
    max_open_positions: int = 20
    cost_per_side_pct: float = 0.1       # brokerage+STT+slippage per buy/sell

    # --- signal (LearnApp system: weekly bars, buy Friday 3 PM on a new 52-week high) ---
    timeframe: str = Timeframe.WEEKLY            # weekly | daily
    lookback_bars: int = 52              # 52 weekly bars = 52-week high (use 252 with daily)
    signal_price: str = SignalPrice.HIGH           # high: bar's High crosses prior range | close: closes above it
    near_high_tolerance_pct: float = 0.0 # 0 = must make a new high; 1 = within 1% also counts
    trail_bars: int = 10                 # trailing SL = lowest Low of last N bars (0 = off)
    target_action: str = TargetAction.EXIT          # exit: sell at target (GTT OCO) | hold: keep, trail only
    same_bar_rule: str = SameBarRule.STOP_FIRST    # if SL and target both touched in one bar
    time_stop_days: int = 0              # 0 = off; else check once after N calendar days
    time_stop_min_gain_pct: float | None = None  # time stop sells only if gain < this % (None = always sells)

    # --- extra rules (all off by default = the plain LearnApp system) ---
    market_filter: str = MarketFilter.OFF   # off | nifty50 | universe: no new buys while the market is below its EMA
    market_ema_days: int = 200
    trend_filter: bool = False           # buy only in a stage-2 uptrend: SMA50 > SMA150 > SMA200 (daily)
    min_volume_ratio: float = 0.0        # breakout bar's volume >= this x average of the prior VOLUME_AVG_BARS bars (0 = off)
    volume_avg_bars: int = 20
    min_price: float = 0.0               # skip stocks below this price (₹)
    min_turnover_cr: float = 0.0         # skip stocks whose median daily turnover (20 days) is below this (₹ crore)
    atr_stop_mult: float = 0.0           # initial stop = entry - N x ATR(14) instead of STOP_LOSS_PCT (0 = off)
    trail_mode: str = TrailMode.LOW      # low: lowest Low of TRAIL_BARS | ema: close below TRAIL_EMA_DAYS EMA | pct: % from peak
    trail_ema_days: int = 50
    trail_pct: float = 15.0

    # --- backtest window ---
    backtest_start: str = "2018-01-01"
    backtest_end: str = ""               # "" = today

    # --- data ---
    data_source: str = DataSource.UPSTOX          # upstox (real data) | dummy (tests only)
    allow_dummy_fallback: bool = False
    use_live_ltp: bool = True            # price today's signals with Upstox LTP
    symbols: list[str] = field(default_factory=list)  # [] = full NIFTY 100

    # --- order guardrails (real Upstox orders, only ever placed after a confirmation popup) ---
    max_order_value: float = 6000        # hard cap on one buy (₹)
    max_orders_per_day: int = 10
    price_tolerance_pct: float = 2.0     # live price may differ from the plan by at most this
    duplicate_window_min: int = 10       # block a repeat order for the same stock within N minutes
    max_option_order_value: float = 15000  # EMA options: hard cap on the premium of one buy (₹)
    max_option_lots: int = 2             # EMA options: most lots in one order
    autopilot_max_budget: float = 100000  # intraday autopilot: most money one day plan may use (₹)
    autopilot_max_stocks: int = 0        # intraday autopilot: most stocks / indices watched by one plan (0 = no limit)

    # --- storage: SQLite file (DB_PATH in .env, default backend/db/app.sqlite3) ---
    db_schema: str = DEFAULT_DB_SCHEMA
    save_runs: bool = True
    keep_runs: int = 30                  # older runs are deleted (0 = keep all)


    # --- secrets (from env, never serialised to the UI) ---
    upstox_api_key: str = ""
    upstox_api_secret: str = ""
    upstox_redirect_uri: str = DEFAULT_UPSTOX_REDIRECT_URI
    upstox_access_token: str = ""        # Upstox login (TokenStore) first, else UPSTOX_ACCESS_TOKEN in .env
    upstox_token_source: str = ""        # "login" | "env" | ""

    OPTIONAL_NUMBERS = ("time_stop_min_gain_pct",)
    SECRET_FIELDS = ("upstox_api_key", "upstox_api_secret", "upstox_access_token")
    # only changeable by editing config.yaml — never from the UI / API / CLI overrides
    CONFIG_ONLY = ("max_order_value", "max_orders_per_day", "price_tolerance_pct",
                   "duplicate_window_min", "db_schema", "autopilot_max_budget", "autopilot_max_stocks")

    # ------------------------------------------------------------------ helpers
    @property
    def end_date(self) -> str:
        return self.backtest_end or date.today().isoformat()

    @property
    def has_upstox_token(self) -> bool:
        return bool(self.upstox_access_token)

    def public_dict(self) -> dict[str, Any]:
        """Settings safe to send to the browser / store with a run."""
        d = asdict(self)
        for k in self.SECRET_FIELDS:
            d.pop(k, None)
        d["upstox_connected"] = self.has_upstox_token
        d["end_date"] = self.end_date
        return d

    def validate(self) -> None:
        errs = []
        if self.capital <= 0:
            errs.append("capital must be > 0")
        if not 0 < self.stop_loss_pct < 100:
            errs.append("stop_loss_pct must be between 0 and 100")
        if self.target_pct <= 0:
            errs.append("target_pct must be > 0")
        if not 0 < self.risk_per_trade_pct <= 100:
            errs.append("risk_per_trade_pct must be between 0 and 100")
        if self.lookback_bars < 10:
            errs.append("lookback_bars must be >= 10")
        if self.timeframe not in values(Timeframe):
            errs.append(f"timeframe must be one of {sorted(values(Timeframe))}")
        if self.signal_price not in values(SignalPrice):
            errs.append(f"signal_price must be one of {sorted(values(SignalPrice))}")
        if self.trail_bars < 0:
            errs.append("trail_bars must be >= 0")
        if self.sizing_mode not in values(SizingMode):
            errs.append(f"sizing_mode must be one of {sorted(values(SizingMode))}")
        if self.sizing_mode == SizingMode.FIXED_AMOUNT and not 0 < self.capital_per_stock <= self.capital:
            errs.append("capital_per_stock must be > 0 and <= capital")
        if self.target_action not in values(TargetAction):
            errs.append(f"target_action must be one of {sorted(values(TargetAction))}")
        if self.same_bar_rule not in values(SameBarRule):
            errs.append(f"same_bar_rule must be one of {sorted(values(SameBarRule))}")
        if self.trail_mode not in values(TrailMode):
            errs.append(f"trail_mode must be one of {sorted(values(TrailMode))}")
        if self.market_filter not in values(MarketFilter):
            errs.append(f"market_filter must be one of {sorted(values(MarketFilter))}")
        if not 5 <= self.market_ema_days <= 400 or not 5 <= self.trail_ema_days <= 400:
            errs.append("market_ema_days and trail_ema_days must be between 5 and 400")
        if not 0 < self.trail_pct < 100:
            errs.append("trail_pct must be between 0 and 100")
        if self.min_volume_ratio < 0 or self.volume_avg_bars < 2:
            errs.append("min_volume_ratio must be >= 0 and volume_avg_bars >= 2")
        if self.min_price < 0 or self.min_turnover_cr < 0 or self.atr_stop_mult < 0 or self.time_stop_days < 0:
            errs.append("min_price, min_turnover_cr, atr_stop_mult and time_stop_days must be >= 0")
        if self.data_source not in values(DataSource):
            errs.append(f"data_source must be one of {sorted(values(DataSource))}")
        if not SCHEMA_NAME.match(str(self.db_schema)):
            errs.append("db_schema must be lower-case letters, digits or _")
        if errs:
            raise ValueError("; ".join(errs))


    # ------------------------------------------------------------------ loading
    ENV_MAP = {
        "upstox_api_key": Env.UPSTOX_API_KEY,
        "upstox_api_secret": Env.UPSTOX_API_SECRET,
        "upstox_redirect_uri": Env.UPSTOX_REDIRECT_URI,
        "db_schema": Env.DB_SCHEMA,
    }

    @classmethod
    def load(cls, overrides: dict[str, Any] | None = None, config_file: Path = CONFIG_FILE) -> "Settings":
        """config.yaml  <-  environment / .env  <-  per-run overrides (secrets and CONFIG_ONLY keys excluded)."""
        names = {f.name for f in fields(cls)}
        values: dict[str, Any] = {}
        if config_file.exists():
            import yaml

            raw = yaml.safe_load(config_file.read_text()) or {}
            values.update({k.lower(): v for k, v in raw.items() if k.lower() in names})
        values.update({key: os.environ[env] for key, env in cls.ENV_MAP.items() if os.getenv(env)})
        for k, v in (overrides or {}).items():
            if k in cls.OPTIONAL_NUMBERS and v == "":
                v, values[k] = None, None          # a blank box switches an optional rule off
            if k in names and k not in cls.SECRET_FIELDS and k not in cls.CONFIG_ONLY and v is not None and v != "":
                values[k] = v
        s = cls(**values)
        s.symbols = [x.strip().upper().removesuffix(".NS") for x in s.symbols if str(x).strip()]
        s.validate()
        # the access token comes only from "Connect Upstox" (or `python main.py login`)
        login_token = TokenStore(s.db_schema).read()
        env_token = os.getenv(Env.UPSTOX_ACCESS_TOKEN, "").strip()
        s.upstox_access_token = login_token or env_token
        s.upstox_token_source = "login" if login_token else "env" if env_token else ""
        return s


class TokenStore:
    """
    The Upstox access token, saved in the database (kv table) by the login flow — the only
    place a token comes from. Upstox tokens expire at 3:30 AM IST the morning after login.
    """

    KEY = TOKEN_KV_KEY

    def __init__(self, db_schema: str | None = None):
        self.db_schema = db_schema

    def _repo(self):
        from .repositories import Repositories

        return Repositories.for_schema(self.db_schema).kv

    @staticmethod
    def expiry(issued_at: str | None) -> datetime | None:
        """3:30 AM IST after the token was issued."""
        if not issued_at:
            return None
        issued = datetime.fromisoformat(issued_at)
        issued = issued.astimezone(IST)  # naive (older rows) = machine local time
        h, m = TOKEN_EXPIRY_IST
        cutoff = issued.replace(hour=h, minute=m, second=0, microsecond=0)
        return cutoff if issued < cutoff else cutoff + timedelta(days=1)

    def info(self) -> dict:
        """{token, issued_at, expires_at, expired} — token is "" when missing or expired."""
        value, issued_at = self._repo().get(self.KEY)
        expires = self.expiry(issued_at)
        expired = bool(value) and (expires is None or datetime.now(IST) >= expires)
        return {"token": value if value and not expired else "", "issued_at": issued_at,
                "expires_at": expires.isoformat() if expires else None, "expired": expired}

    def read(self) -> str:
        return self.info()["token"]

    def save(self, token: str) -> None:
        self._repo().set(self.KEY, token)

    def clear(self) -> None:
        self._repo().delete(self.KEY)
