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

| Rule | Default | Setting |
|---|---|---|
| Signal | Close within 1% of the prior 252-day high, first day only | `NEAR_HIGH_TOLERANCE_PCT`, `LOOKBACK_DAYS` |
| Entry | Next day's open | – |
| Quantity | risk 2% of equity ÷ (price × 30%), max 10% of equity in one stock | `RISK_PER_TRADE_PCT`, `MAX_POSITION_PCT` |
| Stop / target | −30% / +60% from entry | `STOP_LOSS_PCT`, `TARGET_PCT` |
| Portfolio | one shared pot, at most 15 open positions | `CAPITAL`, `MAX_OPEN_POSITIONS` |
| Costs | 0.1% per buy and per sell | `COST_PER_SIDE_PCT` |
| Same-day SL & target | assume stop first | `SAME_BAR_RULE` |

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

Order placement would go in `screener/upstox.py` (`OrderApi`), which already holds the authenticated client.

> Caveats: the backtest uses today's NIFTY 100 list, so stocks that dropped out of the index are missing
> (survivorship bias). Results are not investment advice. Paper-trade first.
