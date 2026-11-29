"""
NIFTY 100 52-week-high screener + backtester — command line.

  python main.py                         # run with config.yaml
  python main.py --sl 25 --target 50     # override any knob for this run
  python main.py --symbols TCS INFY RELIANCE --start 2015-01-01
  python main.py --source yfinance --no-save   # don't write to the Google Sheet
  python main.py login                   # get today's Upstox access token
  python main.py quote RELIANCE TCS      # live LTP from Upstox

Good for cron / automation: exits non-zero on failure; every run is saved to the Google Sheet.
"""
from __future__ import annotations

import argparse
import logging
import sys
import webbrowser
from urllib.parse import parse_qs, urlparse

from screener.settings import load_settings

FLAGS = {  # cli flag -> settings field
    "capital": "capital", "risk": "risk_per_trade_pct", "sl": "stop_loss_pct", "target": "target_pct",
    "max_pos": "max_position_pct", "slots": "max_open_positions", "cost": "cost_per_side_pct",
    "lookback": "lookback_bars", "timeframe": "timeframe", "trail_bars": "trail_bars",
    "target_action": "target_action", "per_stock": "capital_per_stock", "tolerance": "near_high_tolerance_pct", "start": "backtest_start",
    "end": "backtest_end", "source": "data_source", "symbols": "symbols", "time_stop": "time_stop_days",
}


def cmd_run(a):
    from screener.pipeline import run

    overrides = {field: getattr(a, flag) for flag, field in FLAGS.items() if getattr(a, flag) is not None}
    if a.dummy:
        overrides["data_source"] = "dummy"
    result = run(overrides, save=False if a.no_save else None)
    if result.get("sheet_url"):
        print(f"\n  Saved to Google Sheet: {result['sheet_url']}")
    elif result.get("storage_error"):
        print(f"\n  Not saved: {result['storage_error']}")


def cmd_login(_):
    from screener.upstox import UpstoxClient

    s = load_settings()
    client = UpstoxClient(s)
    url = client.login_url()
    print("\n1. Opening Upstox login in your browser (or open this URL):\n\n   " + url)
    print("\n2. After you log in, the browser goes to your redirect URL.")
    print("   Copy that full URL from the address bar (it contains ?code=...) and paste it here.\n")
    webbrowser.open(url)
    pasted = input("Redirect URL or code: ").strip()
    code = parse_qs(urlparse(pasted).query).get("code", [pasted])[0]
    client.exchange_code(code)
    print(f"\n✅ Logged in as {client.profile()['user_name']}. Token saved (valid until ~3:30 AM IST).")


def cmd_quote(a):
    from screener.universe import load_universe
    from screener.upstox import UpstoxClient

    s = load_settings({"symbols": a.symbols})
    stocks = load_universe(s)
    prices = UpstoxClient(s).ltp([x.upstox_key for x in stocks])
    for x in stocks:
        print(f"  {x.symbol:<12} {prices.get(x.upstox_key, 'n/a')}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd")
    run_p = sub.add_parser("run", help="screen + backtest (default)")
    for parser in (p, run_p):
        parser.add_argument("--capital", type=float)
        parser.add_argument("--risk", type=float, help="risk per trade, %% of equity")
        parser.add_argument("--sl", type=float, help="stop loss %% below entry")
        parser.add_argument("--target", type=float, help="target %% above entry")
        parser.add_argument("--max-pos", dest="max_pos", type=float, help="max %% of equity in one stock")
        parser.add_argument("--slots", type=int, help="max open positions")
        parser.add_argument("--cost", type=float, help="cost %% per side")
        parser.add_argument("--lookback", type=int, help="52W lookback in bars (52 weekly / 252 daily)")
        parser.add_argument("--timeframe", choices=["weekly", "daily"])
        parser.add_argument("--trail-bars", dest="trail_bars", type=int, help="trailing SL = lowest low of N bars (0=off)")
        parser.add_argument("--target-action", dest="target_action", choices=["exit", "hold"])
        parser.add_argument("--per-stock", dest="per_stock", type=float, help="capital per stock (fixed sizing)")
        parser.add_argument("--tolerance", type=float, help="%% below 52W high still counted")
        parser.add_argument("--time-stop", dest="time_stop", type=int, help="exit after N days (0=off)")
        parser.add_argument("--start")
        parser.add_argument("--end")
        parser.add_argument("--source", choices=["auto", "upstox", "yfinance", "dummy"])
        parser.add_argument("--symbols", nargs="+")
        parser.add_argument("--no-save", dest="no_save", action="store_true", help="don't save to the Google Sheet")
        parser.add_argument("--dummy", action="store_true", help="fake data, for testing the pipeline")
    sub.add_parser("login", help="Upstox login -> save today's access token")
    q = sub.add_parser("quote", help="Upstox LTP for symbols")
    q.add_argument("symbols", nargs="+")

    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S")
    try:
        {"login": cmd_login, "quote": cmd_quote}.get(a.cmd, cmd_run)(a)
    except Exception as exc:
        logging.error("%s", exc)
        sys.exit(1)


if __name__ == "__main__":
    main()
