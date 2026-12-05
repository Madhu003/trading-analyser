"""Small pure functions and validation rules."""
from __future__ import annotations

from datetime import date, datetime

import pytest

from app.services.books import BooksService
from screener.constants import IST
from screener.ema import EmaSettings, add_emas
from screener.options import OptionChain, estimate_charges, tick_round
from screener.settings import Settings, TokenStore


@pytest.mark.parametrize("bad", [{"stop_loss_pct": "x"}, {"timeframe": "hourly"}, {"data_source": "yahoo"},
                                 {"sizing_mode": "magic"}])
def test_settings_reject_bad_values(bad):
    with pytest.raises((ValueError, TypeError)):
        s = Settings.load(bad)
        float(s.stop_loss_pct)


def test_settings_overrides_cannot_touch_order_limits():
    s = Settings.load({"max_order_value": 10**9, "upstox_api_secret": "evil"})
    assert s.max_order_value != 10**9 and s.upstox_api_secret != "evil"


@pytest.mark.parametrize("bad", [{"fast": 21, "slow": 9}, {"slow": 1000}, {"timeframe": "1w"}, {"mode": "both"},
                                 {"quantity": 0}, {"capital": -1}, {"stop_loss_pct": -1}, {"squareoff_time": "3pm"},
                                 {"backtest_start": "yesterday"}, {"sizing": "kelly"}, {"position_pct": 0.5}])
def test_ema_settings_validation(bad):
    with pytest.raises(ValueError):
        EmaSettings.from_dict(bad)


def test_ema_settings_ignore_blanks_and_coerce_types():
    s = EmaSettings.from_dict({"fast": "5", "slow": "13", "capital": "300000", "backtest_start": "", "symbol": None})
    assert (s.fast, s.slow, s.capital, s.symbol) == (5, 13, 300000.0, "NIFTY 50")


def test_intraday_history_starts_2022():
    s = EmaSettings.from_dict({"timeframe": "5m", "backtest_start": "2019-01-01"})
    assert s.start == "2022-01-01"
    assert EmaSettings.from_dict({"timeframe": "1d", "backtest_start": "2019-01-01"}).start == "2019-01-01"


def test_no_cross_during_warmup():
    import pandas as pd

    close = [100 + (i % 7) for i in range(60)]
    df = pd.DataFrame({"Time": pd.date_range("2024-01-01", periods=60), "Close": close})
    assert (add_emas(df, 9, 21)["Cross"].iloc[:42] == 0).all()


@pytest.mark.parametrize("price,tick,up,expected", [(101.37, 0.05, True, 101.4), (101.37, 0.05, False, 101.35),
                                                    (100.0, 0.05, True, 100.0), (0.01, 0.05, False, 0.05)])
def test_tick_round(price, tick, up, expected):
    assert tick_round(price, tick, up) == expected


def test_charges_grow_with_size_and_include_flat_brokerage():
    small, big = estimate_charges(1000, 1100), estimate_charges(100_000, 110_000)
    assert 40 < small < 60 and big > small


def test_option_pick_falls_back_to_last_expiry():
    from tests.test_options import E1, contracts

    only_one = [c for c in contracts() if c["expiry"] == E1]
    assert OptionChain.pick(only_one, 25712, "CE", expiry="next")["expiry"] == E1


def test_token_expiry_is_next_330am_ist():
    assert TokenStore.expiry("2026-12-05T14:00:00+05:30") == datetime(2026, 12, 6, 3, 30, tzinfo=IST)
    assert TokenStore.expiry("2026-12-05T02:00:00+05:30") == datetime(2026, 12, 5, 3, 30, tzinfo=IST)
    assert TokenStore.expiry(None) is None


def test_books_summary_math():
    rows = [
        {"kind": "trade", "strategy": "ema", "date": "2026-11-02", "amount": 300.0, "charges": 20.0},
        {"kind": "trade", "strategy": "ema", "date": "2026-11-03", "amount": -100.0, "charges": 20.0},
        {"kind": "charge", "strategy": None, "date": "2026-11-05", "amount": -50.0, "charges": None},
        {"kind": "deposit", "strategy": None, "date": "2026-11-01", "amount": 10_000.0, "charges": None},
    ]
    m = BooksService.summarise(rows)
    assert m["trading_pnl"] == 200 and m["realised_pnl"] == 150 and m["charges"] == 90
    assert m["win_rate_pct"] == 50 and m["profit_factor"] == 3.0 and m["net_added"] == 10_000
    assert m["by_month"] == [{"month": "2026-11", "pnl": 150.0, "trades": 2}]


def test_market_calendar_weekends():
    from app.services.push import MarketCalendar

    assert MarketCalendar.is_trading_day(date(2026, 12, 5)) is False      # Saturday
    assert MarketCalendar.is_trading_day(date(2026, 12, 6)) is False      # Sunday
