# Trading Analyser — NIFTY 100 · 52-Week High Breakouts

Finds NIFTY 100 stocks trading at their 52-week high, tells you **how many shares to buy**, where the
**stop-loss (−30%)** and **target (+60%)** are, and backtests the same rules so you can judge whether
to believe them. Every number is configurable. Results are shown in the terminal, the web UI,
CSV/JSON files, and (optionally) your Google Sheet.

```
trading-analyser/
├── dev.sh                 ← start backend + frontend in one go
├── backend/
│   ├── config.json        ← all strategy settings
│   ├── .env.example       ← Upstox + Google secrets (copy to .env)
│   ├── main.py            ← CLI: run / login / quote
│   ├── api.py             ← FastAPI for the UI
│   ├── data/nifty100.csv  ← offline snapshot of NIFTY 100 (symbol + ISIN)
│   └── screener/
│       ├── settings.py    ← config.json + .env + per-run overrides
│       ├── universe.py    ← live NIFTY 100 list from NSE Indices
│       ├── upstox.py      ← Upstox SDK: login, candles, LTP (add orders here later)
│       ├── data.py        ← Upstox → Yahoo Finance fallback, daily parquet cache
│       ├── strategy.py    ← 52W-high signal + position sizing
│       ├── backtest.py    ← portfolio backtest, metrics, "should you trust it?"
│       ├── sheets.py      ← Google Sheets export (gspread)
│       ├── report.py      ← console tables + CSV/JSON
│       └── pipeline.py    ← runs everything
└── frontend/              ← React + Vite UI
```

## Run it

```bash
./dev.sh          # first run installs everything; then open http://localhost:5173
```

Or run the CLI without the UI:

```bash
cd backend
.venv/bin/python main.py                          # config.json settings
.venv/bin/python main.py --sl 25 --target 50      # override for one run
.venv/bin/python main.py --symbols TCS INFY --start 2015-01-01
.venv/bin/python main.py --sheets                 # also write to Google Sheets
```

## Strategy rules

This is the 52-week-high system from LearnApp's *Basics of Trading* series (Prateek Singh & Tanmay Bhat),
traded weekly with Zerodha GTT orders. All of it is configurable in `config.json`, the CLI and the UI.

| Rule | Default | Setting |
|---|---|---|
| Universe | NIFTY 100 (live list from NSE Indices) | `SYMBOLS` to restrict |
| Timeframe | **Weekly** bars; scan Friday ~3 PM | `TIMEFRAME` (`weekly` / `daily`) |
| Buy | this week's High crosses the prior 52-week range → buy at Friday's close | `LOOKBACK_BARS`, `SIGNAL_PRICE`, `NEAR_HIGH_TOLERANCE_PCT` |
| Quantity | ₹5,000 per stock → qty = ⌊5000 ÷ price⌋ (stocks above ₹5,000 can't be bought) | `SIZING_MODE`, `CAPITAL_PER_STOCK`, `RISK_PER_TRADE_PCT` |
| StopLoss | max(entry − 30%, lowest Low of the last 10 weekly bars), raised every Friday, never lowered | `STOP_LOSS_PCT`, `TRAIL_BARS` |
| Target | entry + 60% → sell (GTT OCO) | `TARGET_PCT`, `TARGET_ACTION` (`exit` / `hold`) |
| Portfolio | ₹1,00,000, at most 20 stocks | `CAPITAL`, `MAX_OPEN_POSITIONS` |
| Costs | 0.1% per buy and per sell (0 to match a sheet without charges) | `COST_PER_SIDE_PCT` |

Exits are checked on **daily** prices (a GTT triggers on whatever day the price is touched), while new buys and
stop updates happen once a week, exactly as you'd run it by hand.

The UI has four tabs: **Buy candidates** (this week's scan, with Initial SL / TSL / StopLoss / Target and a
candle chart), **Portfolio & trades** (summary + full ledger in the tracking-sheet layout; click a trade to see
it on the chart), **Backtest report** (AmiBroker-style statistics, equity & drawdown, monthly returns) and
**Should I trust it?** (plain-language checks). Charts use TradingView Lightweight Charts.

The backtest walks every stock on one shared calendar with one cash balance, so you can't
fund trades you couldn't afford. It's compared with equal-weight buy & hold of the same
stocks, and the **Should you trust it?** score checks sample size, profit factor, win rate
vs break-even, beating buy & hold, drawdown, and how much of the profit is still unrealized.

## Upstox

1. Create an app at <https://account.upstox.com/developer/apps> with redirect URL
   `http://localhost:8000/api/upstox/callback`.
2. `cp backend/.env.example backend/.env` and fill in `UPSTOX_API_KEY` / `UPSTOX_API_SECRET`.
3. Log in each morning (tokens expire ~3:30 AM IST): click **Connect Upstox** in the UI, or run
   `.venv/bin/python main.py login`.

When connected, `DATA_SOURCE: "auto"` pulls history from Upstox, and today's buy list is priced with live LTP.
Upstox candles aren't split-adjusted, so `data.py` detects standard split/bonus ratios and adjusts them.
Without a token it uses Yahoo Finance (already adjusted).

## Google Sheets

1. In Google Cloud, enable the Sheets and Drive APIs, then create a service account and download its JSON key
   to `backend/google_credentials.json`.
2. Share your sheet with the service-account email as Editor.
3. Set `"GOOGLE_SHEET_WRITE": true` in `config.json` (or tick the box in the UI / pass `--sheets`).

Each run rewrites the tabs `Buy_Signals, Summary, Trust_Check, Trades, Open_Positions, Yearly, Equity_Curve, Settings`
and adds a row to `Run_Log`, so you keep a history of runs.

## Automating later

`main.py` exits non-zero on failure and writes `backend/output/latest.json`, so it can run from cron:

```cron
# 4:15 PM IST, weekdays, after the close
45 10 * * 1-5  cd /path/to/backend && .venv/bin/python main.py --sheets >> output/cron.log 2>&1
```

Order placement would go in `screener/upstox.py` (`OrderApi`). Rule for that: **no order is ever placed automatically** —
the UI shows a confirmation popup with full order details and the order is sent only after you click Confirm.

> Caveats: the backtest uses today's NIFTY 100 list, so stocks that dropped out of the index are missing
> (survivorship bias). Results are not investment advice. Paper-trade first.
