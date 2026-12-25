"""
Crypto futures (Mudrex) — configuration.

Values come from, in order:  the defaults below  <-  backend/.env / environment  <-  the app's saved bot settings.

    MUDREX_API_SECRET      the API secret from Mudrex (Settings → API keys). If it isn't in .env, the one saved
                           with "Connect Mudrex" in the app is used (stored encrypted, see SecretStore).

Hard caps that only .env can change (the app / API can never go above them):
    CRYPTO_MAX_LEVERAGE    highest leverage the bot may set (default 3)
    CRYPTO_MAX_MARGIN_INR  most margin one trade may lock (₹, default 5,000)

Strategy (see bot.py / backtester.py): 9/21 EMA crossover on closed candles, with a 200 EMA trend filter,
an exchange-side stop-loss 2 × ATR(14) from entry, and an exit on the opposite crossover.
"""
from __future__ import annotations

import logging
import os
from dataclasses import asdict, dataclass, field, fields
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent.parent

try:  # optional, like the rest of the backend
    from dotenv import load_dotenv

    load_dotenv(BACKEND_DIR / ".env")
except ImportError:
    pass

# ─────────────────────────────────────────────────────────────── the spec's settings
MUDREX_API_SECRET = os.getenv("MUDREX_API_SECRET", "").strip()
SYMBOLS = ["BTCUSDT", "ETHUSDT"]
TIMEFRAME = "4h"            # 4h candles: fewer, cleaner signals and less fee drag than 1h (backtested)
TRADE_CURRENCY = "INR"
LEVERAGE = 2
MARGIN_TYPE = "ISOLATED"
RISK_PER_TRADE_PCT = 0.5
DRY_RUN = True

# ─────────────────────────────────────────────────────────────── API + strategy constants
BASE_URL = "https://trade.mudrex.com"
KLINE_URL = f"{BASE_URL}/fapi/v1/price/kline"     # public, no authentication
KLINE_MAX_PER_CALL = 1440                         # candles per asset per request (Mudrex limit)

# app timeframe -> (aggregation, seconds per candle). Mudrex's kline API serves only 1m / 1h / 4h itself
# (NATIVE); the others are built from 1-minute candles (under 1 h) or hourly candles (2 h, 3 h).
NATIVE_TIMEFRAMES: dict[str, int] = {"1m": 60, "1h": 3600, "4h": 14400}
TIMEFRAMES: dict[str, tuple[str, int]] = {tf: (tf, sec) for tf, sec in (
    ("5m", 300), ("10m", 600), ("15m", 900), ("20m", 1200), ("30m", 1800), ("45m", 2700),
    ("1h", 3600), ("2h", 7200), ("3h", 10800), ("4h", 14400))}
SUB_HOUR_BACKTEST_DAYS, SUB_HOUR_BACKTEST_COINS = 30, 5   # 1-minute history is heavy: keep these backtests small

EMA_FAST, EMA_SLOW, EMA_TREND = 9, 21, 200
ATR_PERIOD, ATR_STOP_MULT = 14, 2.0
FEE_ROUND_TRIP_PCT = 0.12                         # taker fee, buy + sell
MAX_SYMBOLS = 100                                 # coins one bot may watch
STABLECOINS = {"USDT", "USDC", "DAI", "FDUSD", "TUSD", "BUSD", "USDE", "PYUSD", "USDD"}
FUNDING_RATE_8H_PCT = 0.01                        # typical perpetual funding per 8 h (charged as a cost)
SPOT_STOP_MIN_PCT, SPOT_STOP_MAX_PCT = 1.5, 3.0   # coin-style stop-loss band around the 2 × ATR stop
SLIPPAGE_PCT = 0.05                               # per side, against us
CANDLE_CLOSE_DELAY_S = 2                          # wake up 2 s after a candle closes (UTC)
USDT_INR = float(os.getenv("CRYPTO_USDT_INR", "90"))   # only for sizing INR risk against USDT prices

MAX_LEVERAGE = int(os.getenv("CRYPTO_MAX_LEVERAGE", "3"))
MAX_MARGIN_INR = float(os.getenv("CRYPTO_MAX_MARGIN_INR", "5000"))
DRY_RUN_BALANCE_INR = 10_000.0                    # dry run without a connected account sizes from this

LOG_FILE = BACKEND_DIR / "logs" / "trading_bot.log"
LOGGER = "crypto"


@dataclass
class CryptoConfig:
    """Everything the bot and the backtester need. The app's saved settings override the defaults."""

    symbols: list[str] = field(default_factory=lambda: list(SYMBOLS))
    timeframe: str = TIMEFRAME
    trade_currency: str = TRADE_CURRENCY
    leverage: int = LEVERAGE
    margin_type: str = MARGIN_TYPE
    risk_per_trade_pct: float = RISK_PER_TRADE_PCT
    dry_run: bool = DRY_RUN
    max_margin_inr: float = MAX_MARGIN_INR       # per trade; never above the .env cap
    ema_fast: int = EMA_FAST
    ema_slow: int = EMA_SLOW
    ema_trend: int = EMA_TREND
    atr_period: int = ATR_PERIOD
    atr_stop_mult: float = ATR_STOP_MULT
    fee_round_trip_pct: float = FEE_ROUND_TRIP_PCT
    slippage_pct: float = SLIPPAGE_PCT
    usdt_inr: float = USDT_INR
    # "futures": long AND short, leverage as set. "spot": coin-style — LONG only at 1x (buy on the bullish
    # crossover above the 200 EMA, back to cash on the bearish one; never short, never borrowed money).
    # Mudrex's API is futures-only, so "spot" runs on the futures wallet with those limits.
    style: str = "futures"
    max_open_positions: int = 5      # most positions the bot holds at once, whatever the number of coins
    # stop-loss: ATR-based, kept inside [stop_min_pct, stop_max_pct] of the price when set (coin-style: 1.5–3 %,
    # so normal crypto wicks don't hit it and one trade can't lose much). None = plain 2 × ATR (futures).
    stop_min_pct: float | None = None
    stop_max_pct: float | None = None
    funding_rate_8h_pct: float = FUNDING_RATE_8H_PCT   # perpetual funding, charged while a position is held
    # risk guardrails (crypto/risk.py) — 0 turns a rule off
    max_daily_loss_pct: float = 3.0   # circuit breaker: realised + unrealised day loss, % of the day's starting equity
    cooldown_losses: int = 3          # this many losing closes in a row on a coin ...
    cooldown_candles: int = 6         # ... pause that coin for this many candles
    min_volume_ratio: float = 0.2     # no entry when the candle's volume is below this × the usual (median of 50)
    strategy: str = "donchian"        # donchian | supertrend | momentum | ema (see crypto/strategies.py)
    channel_entry: int = 40           # Donchian: break the previous N-candle high / low ...
    channel_exit: int = 20            # ... and leave on a close beyond the previous M-candle opposite extreme
    adx_min: float = 20.0             # Donchian: only trade when ADX shows a trend
    st_period: int = 10               # Supertrend: ATR length and band multiplier
    st_mult: float = 4.0
    mom_lookback: int = 90            # momentum: look-back in candles (90 × 4h = 15 days)
    mom_enter_pct: float = 3.0        # momentum: enter when the look-back return is beyond ± this %
    break_even_r: float = 0.0         # move the stop to entry + fees once the trade is this many R in profit (0 = off)
    trail_mult: float = 1.0           # trailing stop: gap below the best price since entry = this × the starting stop distance (0 = off)

    def stop_distance(self, price: float, atr: float) -> float:
        dist = self.atr_stop_mult * atr
        if self.stop_min_pct:
            dist = max(dist, price * self.stop_min_pct / 100)
        if self.stop_max_pct:
            dist = min(dist, price * self.stop_max_pct / 100)
        return dist

    EDITABLE = ("symbols", "timeframe", "leverage", "risk_per_trade_pct", "dry_run", "max_margin_inr", "style",
                "max_open_positions", "max_daily_loss_pct", "cooldown_losses", "cooldown_candles", "min_volume_ratio", "break_even_r", "trail_mult",
                "strategy", "channel_entry", "channel_exit", "adx_min", "st_period", "st_mult", "mom_lookback", "mom_enter_pct")

    @property
    def spot(self) -> bool:
        return self.style == "spot"

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> "CryptoConfig":
        """Defaults + the editable keys of `raw` (anything else is ignored), validated."""
        c = cls()
        for k, v in (raw or {}).items():
            if k in cls.EDITABLE and v is not None and v != "":
                setattr(c, k, v)
        c.symbols = [str(s).strip().upper().replace("/", "") for s in (c.symbols if isinstance(c.symbols, list)
                     else str(c.symbols).split(",")) if str(s).strip()]
        c.symbols = list(dict.fromkeys(c.symbols))
        c.leverage = int(float(c.leverage))
        c.risk_per_trade_pct = float(c.risk_per_trade_pct)
        c.max_margin_inr = float(c.max_margin_inr)
        c.max_open_positions = int(float(c.max_open_positions))
        c.max_daily_loss_pct = max(0.0, float(c.max_daily_loss_pct))
        c.cooldown_losses = max(0, int(float(c.cooldown_losses)))
        c.cooldown_candles = max(0, int(float(c.cooldown_candles)))
        c.min_volume_ratio = max(0.0, float(c.min_volume_ratio))
        c.break_even_r = max(0.0, float(c.break_even_r))
        c.trail_mult = min(5.0, max(0.0, float(c.trail_mult)))
        c.strategy = str(c.strategy or "donchian").lower()
        c.channel_entry, c.channel_exit = int(float(c.channel_entry)), int(float(c.channel_exit))
        c.adx_min, c.st_mult, c.mom_enter_pct = float(c.adx_min), float(c.st_mult), float(c.mom_enter_pct)
        c.st_period, c.mom_lookback = int(float(c.st_period)), int(float(c.mom_lookback))
        c.dry_run = c.dry_run if isinstance(c.dry_run, bool) else str(c.dry_run).lower() in ("1", "true", "yes", "on")
        c.style = str(c.style or "futures").lower()
        if c.style == "spot":
            # crypto coin-style defaults: 1x (no borrowed money), ATR stop kept within 1.5–3 %, 1h candles unless
            # another candle size was picked (1h–4h filters out the noise and fee drag)
            c.leverage = 1
            c.stop_min_pct, c.stop_max_pct = SPOT_STOP_MIN_PCT, SPOT_STOP_MAX_PCT
        c.validate()
        return c

    def validate(self) -> None:
        errs = []
        if not self.symbols or len(self.symbols) > MAX_SYMBOLS:
            errs.append(f"pick 1 to {MAX_SYMBOLS} coins")
        if not 1 <= self.max_open_positions <= 50:
            errs.append("max open positions must be 1 to 50")
        if any(not s.endswith("USDT") or not s[:-4].isalnum() for s in self.symbols):
            errs.append("symbols look like BTCUSDT (USDT-quoted perpetuals)")
        if self.timeframe not in TIMEFRAMES:
            errs.append(f"timeframe must be one of {', '.join(TIMEFRAMES)}")
        if not 1 <= self.leverage <= MAX_LEVERAGE:
            errs.append(f"leverage must be 1 to {MAX_LEVERAGE} (CRYPTO_MAX_LEVERAGE)")
        if self.margin_type != "ISOLATED":
            errs.append("only ISOLATED margin is allowed")
        if self.strategy not in ("donchian", "supertrend", "momentum", "ema"):
            errs.append("strategy must be donchian, supertrend, momentum or ema")
        if not (5 <= self.channel_entry <= 200 and 2 <= self.channel_exit <= 100 and 5 <= self.st_period <= 50
                and 1 <= self.st_mult <= 6 and 10 <= self.mom_lookback <= 500 and 0 <= self.adx_min <= 50 and 0 <= self.mom_enter_pct <= 30):
            errs.append("strategy numbers are out of range (channel 5-200 / 2-100, ADX 0-50, Supertrend 5-50 × 1-6, momentum 10-500 candles, 0-30 %)")
        if self.style not in ("futures", "spot"):
            errs.append("style must be futures or spot")
        if self.trade_currency not in ("INR", "USDT"):
            errs.append("trade currency must be INR or USDT")
        if not 0 < self.risk_per_trade_pct <= 5:
            errs.append("risk per trade must be more than 0 and at most 5 %")
        if not 0 < self.max_margin_inr <= MAX_MARGIN_INR:
            errs.append(f"margin per trade must be more than 0 and at most ₹{MAX_MARGIN_INR:,.0f} (CRYPTO_MAX_MARGIN_INR)")
        if errs:
            raise ValueError("; ".join(errs))

    @property
    def aggregation(self) -> str:
        return TIMEFRAMES[self.timeframe][0]

    @property
    def bar_seconds(self) -> int:
        return TIMEFRAMES[self.timeframe][1]

    def to_dict(self) -> dict[str, Any]:
        return {f.name: getattr(self, f.name) for f in fields(self)}

    def public(self) -> dict[str, Any]:
        from .strategies import STRATEGIES

        return {**asdict(self), "caps": {"max_leverage": MAX_LEVERAGE, "max_margin_inr": MAX_MARGIN_INR},
                "timeframes": list(TIMEFRAMES), "strategies": STRATEGIES}


# ─────────────────────────────────────────────────────────────── the API secret
class SecretStore:
    """
    The Mudrex API secret saved from the app ("Connect Mudrex"). It is encrypted with a key kept in a file
    next to the database (backend/db/.mudrex.key, never committed), so a copy of the database alone — e.g.
    a backup — doesn't reveal it. MUDREX_API_SECRET in .env, if set, wins.
    """

    KV_KEY = "mudrex_api_secret"

    def __init__(self, repos=None):
        self._repos = repos

    @property
    def repos(self):
        if self._repos is None:
            from screener.repositories import Repositories

            self._repos = Repositories.for_schema(None)
        return self._repos

    @staticmethod
    def _key_file() -> Path:
        from screener.db import DEFAULT_DB_FILE

        db = Path(os.getenv("DB_PATH") or DEFAULT_DB_FILE).expanduser()
        return db.parent / ".mudrex.key"

    def _fernet(self):
        from cryptography.fernet import Fernet

        f = self._key_file()
        if not f.exists():
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(Fernet.generate_key())
            f.chmod(0o600)
        return Fernet(f.read_bytes().strip())

    def save(self, secret: str) -> None:
        self.repos.kv.set(self.KV_KEY, self._fernet().encrypt(secret.encode()).decode())

    def clear(self) -> None:
        self.repos.kv.delete(self.KV_KEY)

    def read(self) -> str:
        raw, _ = self.repos.kv.get(self.KV_KEY)
        if not raw:
            return ""
        try:
            return self._fernet().decrypt(raw.encode()).decode()
        except Exception:   # key file lost / changed: treat as not connected
            return ""

    def saved_at(self) -> str | None:
        return self.repos.kv.get(self.KV_KEY)[1]


def api_secret(repos=None) -> tuple[str, str]:
    """(secret, source): source is "env", "app" or "" when not connected."""
    env = os.getenv("MUDREX_API_SECRET", "").strip()
    if env:
        return env, "env"
    saved = SecretStore(repos).read()
    return (saved, "app") if saved else ("", "")


def mask(secret: str) -> str:
    return f"••••{secret[-4:]}" if len(secret) >= 8 else "••••"


# ─────────────────────────────────────────────────────────────── logging
def setup_logging(console: bool = True) -> logging.Logger:
    """Every signal, payload and error, with timestamps, to the console and trading_bot.log (rotated)."""
    log = logging.getLogger(LOGGER)
    if getattr(log, "_configured", False):
        return log
    log.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(message)s", "%Y-%m-%d %H:%M:%S")
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    fh = RotatingFileHandler(LOG_FILE, maxBytes=5_000_000, backupCount=5, encoding="utf-8")
    fh.setFormatter(fmt)
    log.addHandler(fh)
    if console:
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        log.addHandler(sh)
    log.propagate = False
    log._configured = True   # type: ignore[attr-defined]
    return log
