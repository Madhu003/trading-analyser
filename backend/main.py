"""
NIFTY 100 52-week-high screener + backtester — command line.

  python main.py                         # run with config.yaml
  python main.py --sl 25 --target 50     # override any knob for this run
  python main.py --symbols TCS INFY RELIANCE --start 2015-01-01
  python main.py --no-save               # don't save the run to the database
  python main.py login                   # get today's Upstox access token
  python main.py quote RELIANCE TCS      # live LTP from Upstox

Good for cron / automation: exits non-zero on failure; every run is saved to the database
(Supabase). The CLI never places orders — those need the confirmation popup in the app.
"""
from __future__ import annotations

import argparse
import logging
import sys
import webbrowser
from urllib.parse import parse_qs, urlparse

from screener.constants import LOG_DATE_FORMAT, LOG_FORMAT, DataSource, TargetAction, Timeframe, values
from screener.pipeline import ScreenerPipeline
from screener.settings import Settings
from screener.universe import Universe
from screener.upstox import UpstoxClient


class CommandLine:
    FLAGS = {  # cli flag -> settings field
        "capital": "capital", "risk": "risk_per_trade_pct", "sl": "stop_loss_pct", "target": "target_pct",
        "max_pos": "max_position_pct", "slots": "max_open_positions", "cost": "cost_per_side_pct",
        "lookback": "lookback_bars", "timeframe": "timeframe", "trail_bars": "trail_bars",
        "target_action": "target_action", "per_stock": "capital_per_stock", "tolerance": "near_high_tolerance_pct",
        "start": "backtest_start", "end": "backtest_end", "source": "data_source", "symbols": "symbols",
        "time_stop": "time_stop_days",
    }

    def __init__(self):
        self.parser = self._build_parser()

    def main(self, argv: list[str] | None = None) -> None:
        a = self.parser.parse_args(argv)
        logging.basicConfig(level=logging.INFO, format=LOG_FORMAT, datefmt=LOG_DATE_FORMAT)
        try:
            {"login": self.login, "quote": self.quote}.get(a.cmd, self.run)(a)
        except Exception as exc:
            logging.error("%s", exc)
            sys.exit(1)

    # ------------------------------------------------------------ commands
    def run(self, a) -> None:
        overrides = {field: getattr(a, flag) for flag, field in self.FLAGS.items() if getattr(a, flag) is not None}
        if a.dummy:
            overrides.update(data_source=DataSource.DUMMY)
        result = ScreenerPipeline.from_overrides(overrides).run(save=False if a.no_save else None)
        if result.get("run_id"):
            print(f"\n  Saved as run {result['run_id']} in the database (Supabase)")
        elif result.get("storage_error"):
            print(f"\n  Not saved: {result['storage_error']}")

    def login(self, _a) -> None:
        client = UpstoxClient(Settings.load())
        url = client.login_url()
        print("\n1. Opening Upstox login in your browser (or open this URL):\n\n   " + url)
        print("\n2. After you log in, the browser goes to your redirect URL.")
        print("   Copy that full URL from the address bar (it contains ?code=...) and paste it here.\n")
        webbrowser.open(url)
        pasted = input("Redirect URL or code: ").strip()
        code = parse_qs(urlparse(pasted).query).get("code", [pasted])[0]
        client.exchange_code(code)
        print(f"\n✅ Logged in as {client.profile()['user_name']}. Token saved (valid until ~3:30 AM IST).")

    def quote(self, a) -> None:
        s = Settings.load({"symbols": a.symbols})
        stocks = Universe(s).stocks()
        prices = UpstoxClient(s).ltp([x.upstox_key for x in stocks])
        for x in stocks:
            print(f"  {x.symbol:<12} {prices.get(x.upstox_key, 'n/a')}")

    # ------------------------------------------------------------ arguments
    def _build_parser(self) -> argparse.ArgumentParser:
        p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
        sub = p.add_subparsers(dest="cmd")
        run_p = sub.add_parser("run", help="screen + backtest (default)")
        for parser in (p, run_p):
            self._run_args(parser)
        sub.add_parser("login", help="Upstox login -> save today's access token")
        q = sub.add_parser("quote", help="Upstox LTP for symbols")
        q.add_argument("symbols", nargs="+")
        return p

    @staticmethod
    def _run_args(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--capital", type=float)
        parser.add_argument("--risk", type=float, help="risk per trade, %% of equity")
        parser.add_argument("--sl", type=float, help="stop loss %% below entry")
        parser.add_argument("--target", type=float, help="target %% above entry")
        parser.add_argument("--max-pos", dest="max_pos", type=float, help="max %% of equity in one stock")
        parser.add_argument("--slots", type=int, help="max open positions")
        parser.add_argument("--cost", type=float, help="cost %% per side")
        parser.add_argument("--lookback", type=int, help="52W lookback in bars (52 weekly / 252 daily)")
        parser.add_argument("--timeframe", choices=sorted(values(Timeframe)))
        parser.add_argument("--trail-bars", dest="trail_bars", type=int, help="trailing SL = lowest low of N bars (0=off)")
        parser.add_argument("--target-action", dest="target_action", choices=sorted(values(TargetAction)))
        parser.add_argument("--per-stock", dest="per_stock", type=float, help="capital per stock (fixed sizing)")
        parser.add_argument("--tolerance", type=float, help="%% below 52W high still counted")
        parser.add_argument("--time-stop", dest="time_stop", type=int, help="exit after N days (0=off)")
        parser.add_argument("--start")
        parser.add_argument("--end")
        parser.add_argument("--source", choices=sorted(values(DataSource)))
        parser.add_argument("--symbols", nargs="+")
        parser.add_argument("--no-save", dest="no_save", action="store_true", help="don't save the run to the database")
        parser.add_argument("--dummy", action="store_true", help="fake data, for testing the pipeline")


if __name__ == "__main__":
    CommandLine().main()
