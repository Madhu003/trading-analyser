"""
Settings: config.json  <-  .env / environment  <-  per-run overrides (CLI / API).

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
CONFIG_FILE = BACKEND_DIR / "config.json"
TOKEN_FILE = BACKEND_DIR / ".upstox_token.json"

try:  # optional: python-dotenv
    from dotenv import load_dotenv

    load_dotenv(BACKEND_DIR / ".env")
except ImportError:
    pass


@dataclass
class Settings:
    # --- money / risk ---
    capital: float = 1_000_000
    risk_per_trade_pct: float = 2.0      # % of current equity risked per trade
    stop_loss_pct: float = 30.0          # stop = entry * (1 - 30%)
    target_pct: float = 60.0             # target = entry * (1 + 60%)
    max_position_pct: float = 10.0       # cap one position at 10% of equity
    max_open_positions: int = 15
    cost_per_side_pct: float = 0.1       # brokerage+STT+slippage per buy/sell

    # --- signal ---
    lookback_days: int = 252             # 52 weeks of trading days
    near_high_tolerance_pct: float = 1.0 # close within 1% of prior 52W high counts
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

    # --- google sheets ---
    google_sheet_write: bool = False
    google_sheet_id: str = ""

    # --- paths ---
    cache_dir: str = "cache"
    results_dir: str = "output"

    # --- secrets (from env, never serialised to the UI) ---
    upstox_api_key: str = ""
    upstox_api_secret: str = ""
    upstox_redirect_uri: str = "http://localhost:8000/api/upstox/callback"
    upstox_access_token: str = ""
    google_credentials_file: str = "google_credentials.json"

    SECRET_FIELDS = ("upstox_api_key", "upstox_api_secret", "upstox_access_token")

    # ------------------------------------------------------------------ helpers
    @property
    def end_date(self) -> str:
        return self.backtest_end or date.today().isoformat()

    @property
    def cache_path(self) -> Path:
        p = Path(self.cache_dir)
        return p if p.is_absolute() else BACKEND_DIR / p

    @property
    def results_path(self) -> Path:
        p = Path(self.results_dir)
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
        if self.lookback_days < 20:
            errs.append("lookback_days must be >= 20")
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
        raw = json.loads(config_file.read_text())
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
        if k in names and k not in Settings.SECRET_FIELDS and v is not None:
            values[k] = v

    s = Settings(**values)
    s.symbols = [x.strip().upper().removesuffix(".NS") for x in s.symbols if str(x).strip()]
    s.validate()
    s.cache_path.mkdir(parents=True, exist_ok=True)
    s.results_path.mkdir(parents=True, exist_ok=True)
    return s
