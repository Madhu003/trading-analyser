# Trading Analyser — NIFTY 100 · 52-Week High Breakouts

Finds NIFTY 100 stocks trading at their 52-week high, tells you **how many shares to buy**, where the
**stop-loss (−30%)** and **target (+60%)** are, and backtests the same rules so you can judge whether
to believe them. Every number is configurable. Results are shown in the terminal, the web UI,
CSV/JSON files, and (optionally) your Google Sheet.

```
trading-analyser/
├── dev.sh                 ← start backend + frontend in one go
├── backend/
│   ├── config.yaml        ← all settings (commented)
│   ├── .env.example       ← Upstox + Google secrets (copy to .env)
│   ├── main.py            ← CLI: run / login / quote
│   ├── api.py             ← FastAPI for the UI
│   └── screener/
│       ├── settings.py    ← config.yaml + .env + per-run overrides
│       ├── universe.py    ← live NIFTY 100 list from NSE Indices
│       ├── upstox.py      ← Upstox SDK: login, candles, LTP (add orders here later)
│       ├── data.py        ← Upstox → Yahoo Finance fallback, daily parquet cache
│       ├── strategy.py    ← 52W-high signal + position sizing
│       ├── backtest.py    ← portfolio backtest, metrics, "should you trust it?"
│       ├── store.py       ← Google Sheet = database (runs, universe, orders)
│       ├── orders.py      ← Upstox orders with guardrails (preview → confirm → place)
│       ├── report.py      ← console tables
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
.venv/bin/python main.py                          # config.yaml settings
.venv/bin/python main.py --sl 25 --target 50      # override for one run
.venv/bin/python main.py --symbols TCS INFY --start 2015-01-01
.venv/bin/python main.py --no-save                # don't write to the Google Sheet
```

## Strategy rules

This is the 52-week-high system from LearnApp's *Basics of Trading* series (Prateek Singh & Tanmay Bhat),
traded weekly with Zerodha GTT orders. All of it is configurable in `config.yaml`, the CLI and the UI.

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

The UI has a left menu: **Dashboard**, **Buy candidates** (stocks whose 52-week high was hit today / on the last
trading day, with Initial SL / TSL / StopLoss / Target and a
candle chart, Buy + GTT), **Orders & positions**, **Backtest trades** (summary + full ledger in the tracking-sheet layout; click a trade to see
it on the chart), **Backtest report** (AmiBroker-style statistics, equity & drawdown, monthly returns) and
**Should I trust it?**, **Settings** and a **Glossary**. Every term has an ⓘ tooltip. Charts use TradingView
Lightweight Charts; icons are react-icons (Lucide).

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

## Google Sheet = database

Nothing is saved as JSON/CSV in the repo. Every run, the NIFTY 100 list and every order go to the Google Sheet in
`google_sheet_id` (config.yaml), and the UI reads the latest run back from it. Tabs the app owns:
`Portfolio` (summary + ledger in the tracking-sheet layout), `Report`, `Buy_Signals`, `Equity_Curve`, `Monthly_Returns`,
`Yearly`, `Exit_Breakdown`, `Per_Symbol`, `Trust_Check`, `Universe`, `Orders`, `Run_Log` (one row per run) and `Run_Meta`.
The app never writes to a tab it didn't create, so your own tabs are safe.

Setup (once):
1. Google Cloud console → enable **Google Sheets API** → IAM → Service accounts → create → Keys → Add key → JSON.
2. Save it as `backend/google_credentials.json` (or point `GOOGLE_CREDENTIALS_FILE` in `.env` at it).
3. Share the sheet with the service account's `client_email` as **Editor**.

Without it everything still works, but results live only in memory. Only the daily price cache
(`backend/cache/`, gitignored) and the Upstox login token stay on disk.

## Orders (Upstox) — never automatic

**Buy + GTT** on the Buy candidates page and **Sell & clear GTT** on Orders & positions open a confirmation popup with
quantity, price, stop-loss, target, max loss, the exact steps, and every guardrail check. Nothing is sent until you tick
the acknowledgement and press Confirm (live mode also asks you to type the symbol). The server only places an order
with the one-time token from that preview (valid 2 minutes, single use).

- Buy = one Upstox **GTT MULTIPLE** order: ENTRY (buy now) + STOPLOSS + TARGET legs; whichever exit triggers first cancels the other.
- Sell = cancel that GTT, then market-sell the holding.
- Guardrails (server-side): NIFTY 100 only, order value ≤ `max_order_value`, stop < price < target, portfolio not full,
  not already held, no repeat within `duplicate_window_min`, live price within `price_tolerance_pct` of the plan,
  `max_orders_per_day`, market open (live).
- `trading_mode: paper` (default) simulates fills and logs them to the sheet's `Orders` tab. Switch to `live` only by
  editing `config.yaml` — the UI/API can't change it.

## Automating later

`main.py` exits non-zero on failure and saves every run to the Google Sheet, so it can run from cron:

```cron
# 4:15 PM IST, weekdays, after the close — saves to the Google Sheet
45 10 * * 1-5  cd /path/to/backend && .venv/bin/python main.py >> cache/cron.log 2>&1
```

Cron only scans and backtests; it can't place orders (orders need the confirmation popup).

> Caveats: the backtest uses today's NIFTY 100 list, so stocks that dropped out of the index are missing
> (survivorship bias). Results are not investment advice. Paper-trade first.
