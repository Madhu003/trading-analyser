"""
Every fixed value the backend relies on, in one place.

  • Secrets and environment-specific values (API keys, access token, frontend URL, log level)
    come from the environment / backend/.env — see Env below and .env.example.
  • Strategy knobs a user may change live in config.yaml (Settings).
  • Everything else — identifiers of external APIs, the app's own vocabulary (statuses,
    reasons, option values) and fixed tuning numbers — is defined here.

String enums (StrEnum) compare equal to plain strings, so values read from config.yaml,
the database or JSON work unchanged.
"""
from __future__ import annotations

from datetime import timedelta, timezone
from enum import StrEnum


def values(enum_cls) -> set[str]:
    """All allowed values of a StrEnum (for validation messages and membership checks)."""
    return {m.value for m in enum_cls}


# ─────────────────────────────────────────────────────────────── app & environment
APP_NAME = "NIFTY 100 Breakout API"
APP_VERSION = "3.0.0"
LOGGER_NAME = "screener"
LOG_FORMAT = "%(asctime)s %(levelname)-7s %(message)s"
LOG_DATE_FORMAT = "%H:%M:%S"
DATE_FORMAT = "%Y-%m-%d"


class Env(StrEnum):
    """Environment variable names (values live in backend/.env, never in code)."""

    UPSTOX_API_KEY = "UPSTOX_API_KEY"
    UPSTOX_API_SECRET = "UPSTOX_API_SECRET"
    UPSTOX_REDIRECT_URI = "UPSTOX_REDIRECT_URI"
    UPSTOX_ACCESS_TOKEN = "UPSTOX_ACCESS_TOKEN"   # fallback when there is no token from Connect Upstox
    FRONTEND_URL = "FRONTEND_URL"
    CORS_ORIGINS = "CORS_ORIGINS"
    LOG_LEVEL = "LOG_LEVEL"
    DB_PATH = "DB_PATH"                   # SQLite file (default backend/db/app.sqlite3)
    DATABASE_URL = "DATABASE_URL"         # old Supabase Postgres — read only by scripts/migrate_from_postgres.py
    DB_SCHEMA = "DB_SCHEMA"               # optional: schema for the app's tables (tests use a temporary one)
    FIREBASE_PROJECT_ID = "FIREBASE_PROJECT_ID"     # app sign-in (Firebase Authentication)
    AUTH_ALLOWED_EMAILS = "AUTH_ALLOWED_EMAILS"     # comma-separated e-mails allowed to use the app
    AUTH_MAX_SESSION_DAYS = "AUTH_MAX_SESSION_DAYS"   # sign in again after this many days (default 30)
    SUPABASE_PROJECT_REF = "SUPABASE_PROJECT_REF"   # informational — the backend talks Postgres directly
    SUPABASE_URL = "SUPABASE_URL"
    SUPABASE_SECRET_KEY = "SUPABASE_SECRET_KEY"
    VAPID_PUBLIC_KEY = "VAPID_PUBLIC_KEY"           # web push (python main.py vapid writes both keys)
    VAPID_PRIVATE_KEY = "VAPID_PRIVATE_KEY"
    VAPID_SUBJECT = "VAPID_SUBJECT"                 # mailto: or https: contact for push services (optional)
    PUSH_REMINDERS = "PUSH_REMINDERS"               # "on" = send the morning "connect Upstox" reminder (server only)
    PUSH_REMINDER_TIMES = "PUSH_REMINDER_TIMES"     # IST times, e.g. "09:00,09:20"
    AUTOPILOT = "AUTOPILOT"                         # "off" = don't run armed day plans in this process (tests)


# defaults used only when the variable isn't set
DEFAULT_FRONTEND_URL = "http://localhost:5173"
DEFAULT_CORS_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173"
DEFAULT_UPSTOX_REDIRECT_URI = "http://localhost:8000/api/upstox/callback"
DEFAULT_LOG_LEVEL = "INFO"
DEFAULT_PUSH_REMINDER_TIMES = "09:00"
DEFAULT_DB_SCHEMA = "trading"   # the app database; any other name = a throwaway test file


class Paths:
    CONFIG_FILE = "config.yaml"
    ENV_FILE = ".env"
    LEGACY_SQLITE = "db/trading.sqlite3"   # the old local database (read once by scripts/migrate_sqlite.py)


TOKEN_KV_KEY = "upstox_access_token"  # where the daily Upstox token is kept in the kv table
TOKEN_EXPIRY_IST = (3, 30)             # Upstox access tokens expire at 3:30 AM IST the next morning

# ─────────────────────────────────────────────────────────────── market & time
IST = timezone(timedelta(hours=5, minutes=30))
NSE_OPEN = (9, 15)
NSE_CLOSE = (15, 30)
WEEK_PERIOD = "W-FRI"          # weekly bars run Monday–Friday
TRADING_DAYS_PER_YEAR = 252
DAILY_52W_BARS = 252           # trading days in 52 weeks


class NSE:
    NIFTY100_CSV_URL = "https://niftyindices.com/IndexConstituent/ind_nifty100list.csv"
    CSV_FIRST_COLUMN = "Company Name"   # sanity check on the download
    USER_AGENT = "Mozilla/5.0"
    INSTRUMENT_PREFIX = "NSE_EQ"        # Upstox key = NSE_EQ|<ISIN>
    UNIVERSE_REFRESH_SECONDS = 7 * 24 * 3600
    UNIVERSE_MEMORY_SECONDS = 6 * 3600


# ─────────────────────────────────────────────────────────────── Upstox API values
class Upstox:
    API_VERSION = "2.0"
    LOGIN_DIALOG_URL = "https://api.upstox.com/v2/login/authorization/dialog"
    GRANT_TYPE = "authorization_code"
    EXCHANGE = "NSE"
    MARKET_OPEN_STATUS = "NORMAL_OPEN"
    HISTORY_UNIT = "days"
    HISTORY_INTERVAL = 1
    CANDLE_COLUMNS = ["Date", "Open", "High", "Low", "Close", "Volume", "OI"]
    MAX_DAYS_PER_CALL = 3000          # v3 'days' unit allows ~10 years per call
    LTP_BATCH = 400                   # quote calls accept up to 500 keys
    REQUEST_PAUSE_SECONDS = 0.05      # stay inside rate limits
    FUNDS_SEGMENTS = ("equity", "SEC")
    ORDER_TAG = "52wh"                # tag on orders placed by this tool

    # order fields
    PRODUCT_DELIVERY = "D"            # equity delivery / F&O carry-forward (NRML)
    PRODUCT_INTRADAY = "I"            # squared off by Upstox before the close
    ORDER_TYPE_LIMIT = "LIMIT"
    OPTION_ORDER_TAG = "ema-opt"      # tag on EMA option orders
    AUTOPILOT_ORDER_TAG = "autopilot" # tag on orders the intraday autopilot places
    ORDER_TYPE_MARKET = "MARKET"
    VALIDITY_DAY = "DAY"
    GTT_TYPE_MULTIPLE = "MULTIPLE"
    TRIGGER_IMMEDIATE = "IMMEDIATE"

    # order statuses (order book, lower-case as returned)
    ORDER_COMPLETE = "complete"
    ORDER_REJECTED = "rejected"
    ORDER_CANCELLED = "cancelled"
    ORDER_PENDING = frozenset({
        "open", "trigger pending", "after market order req received", "put order req received",
        "validation pending", "open pending", "modify pending", "cancel pending", "modify validation pending",
        "modify after market order req received", "cancelled after market order", "not modified",
    })

    # GTT leg statuses (upper-cased before comparing)
    LEG_FIRED = frozenset({"TRIGGERED", "COMPLETED", "COMPLETE", "EXECUTED", "FILLED"})
    LEG_DEAD = frozenset({"CANCELLED", "EXPIRED", "FAILED", "REJECTED"})
    LEG_TRIGGERED = "TRIGGERED"
    LEG_ENDED = frozenset({"CANCELLED", "EXPIRED"})
    LEG_FAILED = "FAILED"


class Side(StrEnum):
    BUY = "BUY"
    SELL = "SELL"


class GttLeg(StrEnum):
    ENTRY = "ENTRY"
    STOPLOSS = "STOPLOSS"
    TARGET = "TARGET"


class OrderBucket(StrEnum):
    """Simplified state of an Upstox order for the UI."""

    PENDING = "pending"
    EXECUTED = "executed"
    REJECTED = "rejected"
    CANCELLED = "cancelled"
    UNKNOWN = "unknown"


class GttState(StrEnum):
    ACTIVE = "active"
    DONE = "done"
    CANCELLED = "cancelled"
    FAILED = "failed"


# ─────────────────────────────────────────────────────────────── settings option values
class Timeframe(StrEnum):
    WEEKLY = "weekly"
    DAILY = "daily"


class SignalPrice(StrEnum):
    HIGH = "high"
    CLOSE = "close"


class TargetAction(StrEnum):
    EXIT = "exit"
    HOLD = "hold"


class TrailMode(StrEnum):
    LOW = "low"      # stop = lowest Low of the last TRAIL_BARS bars, raised each bar
    EMA = "ema"      # sell on a strategy-bar close below the TRAIL_EMA_DAYS-day EMA
    PCT = "pct"      # stop = highest High since entry - TRAIL_PCT %


class MarketFilter(StrEnum):
    OFF = "off"
    NIFTY50 = "nifty50"     # NIFTY 50 index (Upstox) above its MARKET_EMA_DAYS-day EMA
    UNIVERSE = "universe"   # equal-weight index of the scanned stocks above its EMA


class SizingMode(StrEnum):
    FIXED_AMOUNT = "fixed_amount"
    RISK_PCT = "risk_pct"


class SameBarRule(StrEnum):
    STOP_FIRST = "stop_first"
    TARGET_FIRST = "target_first"


class DataSource(StrEnum):
    UPSTOX = "upstox"
    DUMMY = "dummy"   # automated tests only


# ─────────────────────────────────────────────────────────────── trades & positions
class ExitReason(StrEnum):
    SL_HIT = "SL Hit"
    TSL_HIT = "TSL Hit"
    TGT_HIT = "TGT Hit"
    TIME_STOP = "Time Stop"
    EMA_EXIT = "EMA Exit"
    OPEN = "Open"
    SOLD_FROM_TOOL = "Sold from tool"
    CLOSED_OUTSIDE = "Closed outside tool"


GAP_SUFFIX = " (gap)"   # appended when the price opened beyond the stop / target


class TradeStatus(StrEnum):
    OPEN = "open"
    CLOSED = "closed"


class ToolStatus(StrEnum):
    PENDING = "PENDING"       # GTT placed, buy not filled yet
    OPEN = "OPEN"             # bought; stop-loss / target active
    EXITING = "EXITING"       # sell sent from the tool
    CLOSED = "CLOSED"
    CANCELLED = "CANCELLED"   # buy never filled


TOOL_ACTIVE = (ToolStatus.PENDING, ToolStatus.OPEN, ToolStatus.EXITING)
TOOL_HOLDING = (ToolStatus.OPEN, ToolStatus.EXITING)   # the tool owns the shares


class OrderLogStatus(StrEnum):
    PAPER_FILLED = "PAPER_FILLED"  # paper order, filled at the live price
    BUY_PLACED = "BUY_PLACED"     # option limit buy (EMA system)
    GTT_PLACED = "GTT_PLACED"
    SELL_PLACED = "SELL_PLACED"
    FAILED = "FAILED"


ORDER_MODE_LIVE = "live"      # a real Upstox order
ORDER_MODE_PAPER = "paper"    # simulated with virtual money (paper trading) — never sent to Upstox


class PriceOrigin(StrEnum):
    UPSTOX_LTP = "upstox_ltp"
    LAST_CLOSE = "last_close"


class HitOn(StrEnum):
    DAY_HIGH = "day_high"
    LIVE = "live"


# ─────────────────────────────────────────────────────────────── checks & reports
class CheckStatus(StrEnum):
    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"


class FindingLevel(StrEnum):
    OK = "ok"
    INFO = "info"
    WARN = "warn"
    ERROR = "error"


class StatKind(StrEnum):
    MONEY = "money"
    PCT = "pct"
    NUM = "num"
    INT = "int"
    TEXT = "text"


class Tone(StrEnum):
    POS = "pos"
    NEG = "neg"
    NONE = ""


# ─────────────────────────────────────────────────────────────── tuning numbers
class Limits:
    CONFIRM_TOKEN_TTL_SECONDS = 120     # order confirmation popup must be used within this
    LOGIN_STATE_TTL_SECONDS = 600       # an Upstox login must come back within 10 minutes
    LTP_MAX_GAP = 0.20                  # ignore a live price >20% from the last close (split mismatch)
    MIN_SOURCE_COVERAGE = 0.8           # a data source must cover 80% of the universe
    CACHE_START_SLACK_DAYS = 10         # stored history may start this many days after the requested start
    SPLIT_RATIOS = (1.5, 2, 2.5, 3, 4, 5, 10)
    SPLIT_DETECT_MIN_RATIO = 1.4        # overnight drop bigger than this is checked for a split
    SPLIT_MATCH_TOLERANCE = 0.04
    CHART_YEARS = 12                    # candles returned for a stock chart
    RECENT_HIT_DAYS = 5                 # "highs in the last N sessions"
    ATR_DAYS = 14                       # ATR period for an ATR-based initial stop
    TURNOVER_DAYS = 20                  # median daily turnover window for the liquidity filter
    TREND_SMAS = (50, 150, 200)         # stage-2 uptrend: SMA50 > SMA150 > SMA200

    ORDER_MESSAGE_MAX = 500



class MarketIndex:
    KEY = "NSE_INDEX|Nifty 50"
    SYMBOL = "^NIFTY50"                 # stored in the prices table under this name
