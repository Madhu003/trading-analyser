# db/

All app data lives here in `trading.sqlite3` (created on first run, gitignored):
prices, the NIFTY 100 list, every screen/backtest run, every order and the daily
Upstox login token. See `screener/db.py` for the tables. Delete the file to start fresh.
