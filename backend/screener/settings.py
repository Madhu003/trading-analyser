"""
Settings: config.yaml  <-  .env / environment  <-  per-run overrides (CLI / API).

Every strategy knob is a field here, so the CLI, the API and the UI all share
one definition. Percentages are written as percent numbers (30 = 30%).
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields
from datetime import date
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = BACKEND_DIR / "config.yaml"
TOKEN_FILE = BACKEND_DIR / ".upstox_token.json"

try:  # optional: python-dotenv
    from dotenv import load_dotenv

    load_dotenv(BACKEND_DIR / ".env")
except ImportError:
    pass


@dataclass
class Settings:
    # --- money / risk ---
    capital: float = 100_000
    sizing_mode: str = "fixed_amount"    # fixed_amount: CAPITAL_PER_STOCK each | risk_pct: risk % of equity
    capital_per_stock: float = 5_000
    risk_per_trade_pct: float = 2.0      # used when sizing_mode = risk_pct
    stop_loss_pct: float = 30.0          # stop = entry * (1 - 30%)
    target_pct: float = 60.0             # target = entry * (1 + 60%)
    max_position_pct: float = 10.0       # cap one position at 10% of equity
    max_open_positions: int = 20
    cost_per_side_pct: float = 0.1       # brokerage+STT+slippage per buy/sell

    # --- signal (LearnApp system: weekly bars, buy Friday 3 PM on a new 52-week high) ---
    timeframe: str = "weekly"            # weekly | daily
    lookback_bars: int = 52              # 52 weekly bars = 52-week high (use 252 with daily)
    signal_price: str = "high"           # high: bar's High crosses prior range | close: closes above it
    near_high_tolerance_pct: float = 0.0 # 0 = must make a new high; 1 = within 1% also counts
    trail_bars: int = 10                 # trailing SL = lowest Low of last N bars (0 = off)
    target_action: str = "exit"          # exit: sell at target (GTT OCO) | hold: keep, trail only
    same_bar_rule: str = "stop_first"    # if SL and target both touched in one bar
    time_stop_days: int = 0              # 0 = off; else exit after N calendar days

    # --- backtest window ---
    backtest_start: str = "2018-01-01"
    backtest_end: str = ""               # "" = today

    # --- data ---
    data_source: str = "auto"            # auto | upstox | yfinance | dummy
    allow_dummy_fallback: bool = False
    use_live_ltp: bool = True            # price today's signals with Upstox LTP
    symbols: list[str] = field(default_factory=list)  # [] = full NIFTY 100

    # --- order guardrails (orders are only ever placed after a confirmation popup) ---
    trading_mode: str = "paper"          # paper: simulated, logged to the sheet | live: real Upstox orders
    max_order_value: float = 6000        # hard cap on one buy (₹)
    max_orders_per_day: int = 10
    price_tolerance_pct: float = 2.0     # live price may differ from the plan by at most this
    duplicate_window_min: int = 10       # block a repeat order for the same stock within N minutes

    # --- storage: Google Sheet is the database ---
    google_sheet_id: str = ""
    save_to_sheet: bool = True

    # --- paths ---
    cache_dir: str = "cache"

    # --- secrets (from env, never serialised to the UI) ---
    upstox_api_key: str = ""
    upstox_api_secret: str = ""
    upstox_redirect_uri: str = "http://localhost:8000/api/upstox/callback"
    upstox_access_token: str = ""
    google_credentials_file: str = "google_credentials.json"

    SECRET_FIELDS = ("upstox_api_key", "upstox_api_secret", "upstox_access_token")
    # only changeable by editing config.yaml — never from the UI / API / CLI overrides
    CONFIG_ONLY = ("trading_mode", "max_order_value", "max_orders_per_day", "price_tolerance_pct",
                   "duplicate_window_min")

    # ------------------------------------------------------------------ helpers
    @property
    def end_date(self) -> str:
        return self.backtest_end or date.today().isoformat()

    @property
    def cache_path(self) -> Path:
        p = Path(self.cache_dir)
        return p if p.is_absolute() else BACKEND_DIR / p

    @property
    def credentials_path(self) -> Path:
        p = Path(self.google_credentials_file)
        return p if p.is_absolute() else BACKEND_DIR / p

    @property
    def has_upstox_token(self) -> bool:
        return bool(self.upstox_access_token)

    def public_dict(self) -> dict[str, Any]:
        """Settings safe to send to the browser / write to Sheets."""
        d = asdict(self)
        for k in self.SECRET_FIELDS:
            d.pop(k, None)
        d.pop("google_credentials_file", None)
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
        if self.timeframe not in ("weekly", "daily"):
            errs.append("timeframe must be weekly or daily")
        if self.signal_price not in ("high", "close"):
            errs.append("signal_price must be high or close")
        if self.trail_bars < 0:
            errs.append("trail_bars must be >= 0")
        if self.sizing_mode not in ("fixed_amount", "risk_pct"):
            errs.append("sizing_mode must be fixed_amount or risk_pct")
        if self.sizing_mode == "fixed_amount" and not 0 < self.capital_per_stock <= self.capital:
            errs.append("capital_per_stock must be > 0 and <= capital")
        if self.trading_mode not in ("paper", "live"):
            errs.append("trading_mode must be paper or live")
        if self.target_action not in ("hold", "exit"):
            errs.append("target_action must be exit or hold")
        if self.same_bar_rule not in ("stop_first", "target_first"):
            errs.append("same_bar_rule must be stop_first or target_first")
        if self.data_source not in ("auto", "upstox", "yfinance", "dummy"):
            errs.append("data_source must be auto | upstox | yfinance | dummy")
        if errs:
            raise ValueError("; ".join(errs))


def _read_saved_token() -> str:
    """Token saved by the login flow; ignored if it was issued on an earlier day."""
    if not TOKEN_FILE.exists():
        return ""
    try:
        data = json.loads(TOKEN_FILE.read_text())
        if data.get("date") == date.today().isoformat():
            return data.get("access_token", "")
    except (json.JSONDecodeError, OSError):
        pass
    return ""


def save_token(access_token: str) -> None:
    TOKEN_FILE.write_text(json.dumps({"access_token": access_token, "date": date.today().isoformat()}))
    try:
        TOKEN_FILE.chmod(0o600)
    except OSError:
        pass


def load_settings(overrides: dict[str, Any] | None = None, config_file: Path = CONFIG_FILE) -> Settings:
    names = {f.name for f in fields(Settings)}
    values: dict[str, Any] = {}

    if config_file.exists():
        import yaml

        raw = yaml.safe_load(config_file.read_text()) or {}
        for k, v in raw.items():
            key = k.lower()
            if key in names:
                values[key] = v

    env_map = {
        "upstox_api_key": "UPSTOX_API_KEY",
        "upstox_api_secret": "UPSTOX_API_SECRET",
        "upstox_redirect_uri": "UPSTOX_REDIRECT_URI",
        "upstox_access_token": "UPSTOX_ACCESS_TOKEN",
        "google_credentials_file": "GOOGLE_CREDENTIALS_FILE",
        "google_sheet_id": "GOOGLE_SHEET_ID",
    }
    for key, env in env_map.items():
        if os.getenv(env):
            values[key] = os.environ[env]
    if not values.get("upstox_access_token"):
        values["upstox_access_token"] = _read_saved_token()

    for k, v in (overrides or {}).items():
        if k in names and k not in Settings.SECRET_FIELDS and k not in Settings.CONFIG_ONLY and v is not None:
            values[k] = v

    s = Settings(**values)
    s.symbols = [x.strip().upper().removesuffix(".NS") for x in s.symbols if str(x).strip()]
    s.validate()
    s.cache_path.mkdir(parents=True, exist_ok=True)
    return s
