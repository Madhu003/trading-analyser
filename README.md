# Trading Analyser — NIFTY 100 · 52-Week High Breakouts

Finds NIFTY 100 stocks trading at their 52-week high, tells you **how many shares to buy**, where the
**stop-loss (−30%)** and **target (+60%)** are, and backtests the same rules so you can judge whether
to believe them. Every number is configurable. Results are shown in the terminal and the web UI, and
everything is stored in one SQLite database file (through SQLAlchemy).

```
trading-analyser/
├── dev.sh                 ← start backend + frontend in one go
├── deploy.sh              ← deploy: backend → Cloud Run, frontend → Firebase Hosting
├── firebase.json          ← Firebase Hosting config (.firebaserc: project + site)
├── backend/
│   ├── config.yaml        ← strategy settings (commented)
│   ├── .env.example       ← secrets & environment values: Upstox keys, FRONTEND_URL, DB_PATH, …
│   ├── db/                ← old local SQLite file, kept only as a backup (gitignored)
│   ├── scripts/           ← migrate_from_postgres.py (one-time Supabase → SQLite copy), backup_sqlite.py
│   ├── main.py            ← CommandLine: run / login / quote
│   ├── api.py             ← `uvicorn api:app` entry point (imports app.main)
│   ├── app/               ← HTTP layer — read top-down:
│   │   ├── main.py        ←   create_app(): FastAPI, CORS, error handling, routers
│   │   ├── handlers/      ←   routes only: system, runs, upstox, charts, orders, broker
│   │   ├── services/      ←   business logic per area (raise app.errors, never touch HTTP)
│   │   ├── models/        ←   Pydantic request / response schemas
│   │   ├── dependencies.py ←  FastAPI Depends(): settings, repositories, services
│   │   ├── errors.py      ←   NotFound / BadRequest / Unauthorized / … → HTTP status
│   │   └── config.py      ←   environment values (from .env)
│   ├── tests/             ← test_db.py, test_tool_portfolio.py, test_upstox_login.py (throwaway SQLite files)
│   └── screener/          ← domain core (also used by the CLI)
│       ├── constants.py   ← every fixed value: Upstox/NSE identifiers, statuses, reasons, limits
│       ├── settings.py    ← Settings.load() (config.yaml + .env + overrides), TokenStore
│       ├── db.py          ← Database: SQLAlchemy models + the SQLite engine
│       ├── repositories/  ← ALL SQL: runs, prices, universe, orders, tool positions, kv, stats
│       ├── universe.py    ← Stock, Universe (NIFTY 100 from NSE Indices → Upstox keys)
│       ├── upstox.py      ← UpstoxClient (login, candles, LTP, market status)
│       ├── data.py        ← MarketData, UpstoxPriceSource, SplitAdjuster
│       ├── strategy.py    ← BreakoutStrategy (weekly bars, 52W signal, today's scan), PositionSizer
│       ├── backtest.py    ← Backtester, Portfolio, Position
│       ├── analytics.py   ← TradeLedger, PerformanceAnalyzer, StatisticsReport, TrustEvaluator
│       ├── report.py      ← ConsoleReport, LedgerFormatter, ResultSerializer
│       ├── pipeline.py    ← ScreenerPipeline (universe → prices → scan → backtest → DB)
│       ├── orders.py      ← OrderService, OrderGuardrails, ConfirmationTokens, UpstoxOrderExecutor
│       ├── tool_portfolio.py ← ToolPortfolio: positions opened by the app, kept apart from your own shares
│       └── broker.py      ← Broker (order book, GTT, holdings, positions), Reconciler (tally)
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
.venv/bin/python main.py --no-save                # don't save the run to the database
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

### Extra rules (all off by default)

Switchable in `config.yaml` and in **Rules & settings**, with three one-click rule sets: *LearnApp original*,
*Best tested: EMA-50 exit*, *Strict filters*.

| Rule | Setting |
|---|---|
| Market filter: no new buys while NIFTY 50 (Upstox daily candles) is below its 200-day EMA | `MARKET_FILTER` (`off` / `nifty50` / `universe`), `MARKET_EMA_DAYS` |
| Volume: breakout bar's volume ≥ 1.5 × the prior 20 bars' average | `MIN_VOLUME_RATIO`, `VOLUME_AVG_BARS` |
| Stage-2 trend: SMA50 > SMA150 > SMA200 | `TREND_FILTER` |
| Liquidity floors: price, median daily turnover (₹ crore) | `MIN_PRICE`, `MIN_TURNOVER_CR` |
| Initial stop = entry − N × ATR(14) | `ATR_STOP_MULT` |
| Trailing exit: lowest low of N bars / bar close below the N-day EMA / N% below the peak | `TRAIL_MODE` (`low` / `ema` / `pct`), `TRAIL_EMA_DAYS`, `TRAIL_PCT` |
| Time stop: after N days, sell only if up less than X% | `TIME_STOP_DAYS`, `TIME_STOP_MIN_GAIN_PCT` |

Today's buy list marks 52-week highs that fail the entry filters as **filtered** (with the reason), and shows whether
the market filter allows buys.

### Backtest rule comparison (NIFTY 100, Upstox data, ₹1L, ₹5k × 20 stocks, 0.1% costs per side)

| Rules | 2018–2026 CAGR | Max DD | 2018–21 CAGR | 2022–26 CAGR |
|---|---|---|---|---|
| LearnApp original (SL 30%, target 60%, 10-week-low trail) | 10.9% | −18.5% | 13.3% | 13.7% |
| **EMA-50 exit, no fixed target** | **12.9%** | −19.5% | **18.6%** | **14.9%** |
| + NIFTY 50 > 200-EMA market filter | 12.1% | −20.0% | | |
| + stage-2 trend filter | 12.2% | −18.1% | | |
| Strict set (market + close breakout on 1.5× volume + trend + SL 10% + EMA-50 + 20-day time stop) | 8.5% | −12.4% | | |
| Equal-weight buy & hold of the same stocks | 18.5% | −36.7% | | |

What this shows: the EMA-50 exit is the only change that helped in both halves. The market filter cost returns in
these years: it was out during quick recoveries such as 2020. The strict set has the smallest drawdown, but it sits
mostly in cash (about 26% invested). Most of the gap to buy & hold is idle cash: ₹5,000 × 20 slots keeps only about
50% invested. Caveats: today's NIFTY 100 list is used for all years (survivorship bias flatters every row), and
there are no taxes. The EMA exit can't be a GTT order: you check it every Friday and sell by hand.

The UI has a left menu: **Dashboard**, **Buy candidates** (stocks whose 52-week high was hit today / on the last
trading day, with Initial SL / TSL / StopLoss / Target and a
candle chart, Buy + GTT), **Orders & positions**, **Backtest trades** (summary + full ledger in the tracking-sheet layout; click a trade to see
it on the chart), **Backtest report** (AmiBroker-style statistics, equity & drawdown, monthly returns) and
**Should I trust it?**, **Settings** and a **Glossary**. Every term has an ⓘ tooltip. Charts use TradingView
Lightweight Charts; icons are react-icons (Lucide).

**Frontend stack:** React + Vite, [shadcn/ui](https://ui.shadcn.com) components on Tailwind CSS v4 (dark mode by
default, toggle in the sidebar), TanStack Query for every API call (caching, auto-refresh of the order book, mutations
that refresh what they change) and TanStack Table v9 for sortable, paginated tables.

The backtest walks every stock on one shared calendar with one cash balance, so you can't
fund trades you couldn't afford. It's compared with equal-weight buy & hold of the same
stocks, and the **Should you trust it?** score checks sample size, profit factor, win rate
vs break-even, beating buy & hold, drawdown, and how much of the profit is still unrealized.

## Upstox

1. Create an app at <https://account.upstox.com/developer/apps> with redirect URL
   `http://localhost:8000/api/upstox/callback`.
2. `cp backend/.env.example backend/.env` and fill in `UPSTOX_API_KEY` / `UPSTOX_API_SECRET`.
3. Log in each morning (tokens expire at 3:30 AM IST): click **Connect Upstox** in the UI, or run
   `.venv/bin/python main.py login`.

The token comes from the Upstox login first. **Connect Upstox** sends you to Upstox's own login page.
- The redirect comes back with a one-time `state` value, valid for 10 minutes, so only a login started from this app
  is accepted.
- The token is saved in the database, and the app shows when it expires.
- **Disconnect** revokes the token at Upstox and deletes it.

If there's no token from the login, the backend uses `UPSTOX_ACCESS_TOKEN` from `backend/.env`. The app then shows
the token as coming from `.env`.

All market data comes from the Upstox SDK only: price history, the buy list's live prices (LTP), market status,
holdings and orders. Upstox candles aren't split-adjusted, so `SplitAdjuster` detects standard split/bonus ratios and
adjusts them (dividends aren't adjusted). The NIFTY 100 *membership list* comes from NSE Indices, because Upstox has no
index-constituents API; the instrument keys are built from its ISINs.

## Database (SQLite + SQLAlchemy) — all app data

Every piece of data lives in one SQLite file, `backend/db/app.sqlite3` (set `DB_PATH` in `backend/.env` to move it).
The tables are SQLAlchemy models in `backend/screener/db.py`, and all queries are in `backend/screener/repositories/`.
The file and its tables are created on first start.

| Table | What |
|---|---|
| `prices`, `price_meta` | daily candles per source and symbol, refreshed once a day (a cache; safe to delete) |
| `universe` | NIFTY 100 list from NSE Indices, refreshed weekly |
| `runs` + `signals`, `ledger`, `equity_curve`, `monthly_returns`, `yearly`, `exit_breakdown`, `per_symbol` | every 52-week screen + backtest run (last `keep_runs` kept); result rows stored as JSON |
| `orders` | every order sent to Upstox (both systems, tagged with `strategy`) + its latest broker status |
| `tool_positions` | 52-week positions opened from the app, separate from shares you bought in Upstox |
| `option_positions` | NIFTY options bought from the 9/21 EMA signal |
| `journal` | book entries you added by hand |
| `push_subscriptions` | devices with notifications on |
| `kv` | today's Upstox token, the latest EMA backtest, reminder log |

- SQLite runs in WAL mode, so reads don't wait for writes, with foreign keys on. One API process on one server is a
  good fit. The file isn't meant to be shared between machines: your Mac and the Lightsail server each have their own.
- **Backups:** `python -m scripts.backup_sqlite` takes a consistent copy into `backend/db/backups/` (keeps 7) even while
  the API runs. On Lightsail a daily cron job does this at 02:00 IST. `./deploy-lightsail.sh backup` downloads the
  newest copy to your Mac.
- **Space:** Settings → Data & storage deletes old backtests or the price cache, then runs `VACUUM`, so the file
  really shrinks.
- **Coming from Supabase:** `python -m scripts.migrate_from_postgres` copies every table from `DATABASE_URL` into the
  SQLite file once, keeping row ids, and checks the row counts. Supabase is only read, so it stays as a backup.
- The tests use throwaway SQLite files and never touch the real one.

## Sign-in (Firebase Authentication)

The web app opens on a sign-in page with only two ways in: **Continue with Google**, or **e-mail + password**
(Firebase). The page can't create accounts or reset passwords, because real money is involved.

- **New accounts:** sign-up is switched off in Firebase (`disabledUserSignup`), so a sign-up attempt gets
  `ADMIN_ONLY_OPERATION`. The owner adds accounts and sets passwords in the Firebase console (**Authentication → Users**).
- **Passwords:** Firebase requires at least 12 characters with upper and lower case letters and a number.
- **Account discovery:** Firebase's email-enumeration protection is on, so the sign-in page doesn't reveal which emails
  have accounts.
- **Verified email:** a password account still needs a verified email. The backend refuses unverified tokens.
- **Sessions:** a session lasts `AUTH_MAX_SESSION_DAYS` (default 30, at most 90). After that you sign in again.
- **Other providers** (anonymous, phone) are refused.
- **Emails:** the app never emails, texts or calls for a password, PIN or OTP, and never sends sign-in links.

- **Backend check:** every API call carries the Firebase ID token. The backend verifies it against Google's public
  keys, the project (`FIREBASE_PROJECT_ID`) and the expiry. The sign-in provider must be `google.com` or `password`,
  `email_verified` must be true, the sign-in must be newer than `AUTH_MAX_SESSION_DAYS` (default 30), and only emails listed in `AUTH_ALLOWED_EMAILS` get in. If either setting is missing,
  every call is refused.
- **Public routes:** only `/api/health` and the Upstox redirect work without signing in.
- **Setup:**
  - `backend/.env`: `FIREBASE_PROJECT_ID` and `AUTH_ALLOWED_EMAILS`.
  - `frontend/.env.local`: the Firebase web config (`VITE_FIREBASE_*`, see `frontend/.env.example`).
  - Firebase console, **Authentication → Sign-in method**: enable Google and Email/Password.
- **Installed app:** sign-in uses a Google pop-up. Where pop-ups are blocked (some installed phone apps), it falls back
  to a full-page redirect.

### App lock (per device)

The app lock is **always on**, on top of the Google sign-in. The first time the app opens on a device, it asks you to set the lock up before it shows anything. **Settings → App lock** changes the unlock method or the lock time. It uses the phone's own unlock (fingerprint, face or
screen-lock PIN, through WebAuthn) or an app PIN of 4–8 digits. The app locks when it is opened, and again after it has
been in the background for the time you pick: right away, or after 1, 5 or 15 minutes. A reload inside that time,
such as coming back from the Upstox login, doesn't lock it again.

- Only this device keeps the lock. It is stored in localStorage for each Google account, and the PIN is saved only as
  a PBKDF2 hash. The server still checks the Google sign-in on every call.
- After 3 wrong PINs you have to wait, and the wait gets longer each time. After 10 wrong PINs the app signs out.
  **Can't unlock? Sign in with Google again** lets you set a new lock on that device.
- Changing the unlock method needs the current unlock first. Phone unlock needs https (the deployed site) or localhost.

## Install as an app (PWA)

The web app is a Progressive Web App, so it installs on desktop and phone and opens in its own window.

- **Desktop Chrome / Edge:** use the install icon in the address bar, or **Install app** in the sidebar.
- **Android Chrome:** use **Install app** in the sidebar, or the menu's **Add to Home screen**.
- **iPhone / iPad:** in Safari, tap **Share → Add to Home Screen**. The sidebar button shows these steps.

The service worker caches only the app shell (JS, CSS, fonts and icons), so the app opens fast. **API calls are
never cached**: prices, orders and holdings always come live from the backend. After a deploy, the open app shows
a "new version" toast with a **Reload** button. It never reloads on its own, so it can't interrupt an order.
The app is built with `vite-plugin-pwa`, and the icons are in `frontend/public/icons/`.

## App layout

- **Home**: a start-of-day checklist (Upstox connected? morning reminder on? orders in progress?), the books
  snapshot, and one card per system.
- **System**: one switcher (sidebar, and the system name in the header) and the **same menu for every system**:
  **Today** (signals now + orders by hand) · **Autopilot** (intraday systems only) · **Positions** · **Backtest** ·
  **Rules & settings**. Switching system keeps you on the same page when the other system has it.
  - **52-week breakout** (positional): Today = Overview + Buy candidates tabs.
  - **9/21 EMA crossover** (intraday): Today = live signal + trade it (index options, or intraday shares of any stock).
  - To add a system, add one entry to `frontend/src/strategies/index.tsx` (name, icon, `horizon`, a component per page
    slot). The menu, the switcher, the Home card, the strategy tag on orders and the books breakdown all pick it up.
- **Trading**:
  - **Order tracker** shows every order placed from the app, moving through Sent → Waiting for entry → Bought →
    Closed (or Failed, with Upstox's reason). It syncs with Upstox every minute while open. Tabs also show today's
    Upstox order book and the GTT orders.
  - **Holdings & positions** includes the "Upstox check" reconciliation.
  - **Books** combines closed app trades with entries you add by hand: trades, charges, income, money added or
    taken out. It totals by system and month, and exports to CSV.
- **Settings** holds Upstox, notifications, links to each system's rules, and **Data & storage**: what takes space
  in the database, with delete buttons for old 52-week runs, the saved EMA backtest and the downloaded price
  cache. Orders, positions and books are never deleted there.
- **On phones**: a bottom tab bar (Home · Systems · Orders · Books · Settings) and a banner when you're offline.
- Database: orders and positions have a `strategy` column (default `52w`), and manual book entries live in the
  `journal` table. Tests: `.venv/bin/python -m tests.test_books`.

## Family wealth (menu: Family wealth)

This page is a dashboard of what the family owns. Each person (Madhu and Meena by default) is split into six types:
**Equity**, **Mutual funds**, **Gold bonds**, **Corporate bonds**, **Bank accounts** and **FD / PPF / other**.

The page shows:

- the family total with an allocation ring;
- a card for each person with their share of the family total;
- a type × person table with totals for each row and column;
- the entries, grouped by type.

- **Madhu (owner of this app's Upstox account):** equity, mutual funds and gold bonds come live from Upstox.
  - Demat holdings: sovereign gold bonds (`SGB…`) and gold ETFs count as gold, and everything else counts as equity.
  - Mutual funds: from `GET /v2/mf/holdings`.
  - Corporate bonds and bank accounts are typed in.
- **Meena:** everything is typed in.
- **Entries you type in:** each one is any name with today's value. The amount invested is optional and is used to
  show the gain.
- **People** on the page changes the list of people, and whose account the Upstox holdings belong to.
- **When Upstox can't be read:** only that part is left out, and the page says so.

- API: `GET /api/wealth`, `POST/PUT/DELETE /api/wealth/items[/{id}]`, `PUT /api/wealth/settings`.
- Storage: the entries are in the `wealth_items` table, and the people list is in kv `wealth_settings`.

## 9/21 EMA crossover strategy

- **Rules:** when EMA 9 crosses above EMA 21 on a closed candle, the signal is bullish (go long). When it crosses
  below, it's bearish (exit the long, or go short in long + short mode). The fill is at the next candle's open, so the
  backtest never acts on a candle that hasn't closed yet.
- **Today** (`#/s/ema/today`): pick a list (indices, or the stocks of NIFTY 50 / Next 50 / 100 / Bank / IT / Auto /
  Pharma / FMCG / Metal / Energy / Realty / Midcap — from NSE Indices, refreshed weekly), then the instrument. Shows the
  trend, both EMAs, the last crossover and a chart (refreshes every minute). **Trade it now**: an index is traded with
  options (CE on bullish, PE on bearish); a stock with intraday shares (product I, long only). Every order opens the
  confirmation popup.
- **Autopilot** (`#/s/ema/autopilot`): a **day plan** — up to `autopilot_max_stocks` stocks / indices, a budget
  (≤ `autopilot_max_budget`), positions at once, trades per day, a day loss limit, stop-loss / target (shares and
  option premium), candle timeframe, EMA periods, start / last-entry / square-off times. "Review plan" runs the checks
  and shows the plan in plain words; you tick the box (and type START in live mode) to arm it. Then a background
  thread in the API (every 30 s) buys on fresh bullish crossovers, sells on bearish ones / stop-loss / target,
  flips CE↔PE for indices, stops new entries after the last-entry time, sells everything at square-off or when the
  loss limit is hit. **Pause** and **Stop & sell all** are always there; every action is in the plan's activity log
  and sent as a push notification. In paper mode it fills at the live price with virtual money. Live: shares are
  market orders, options limit orders; unfilled buys are cancelled after 3 min, unfilled sells re-sent after 90 s.
  `AUTOPILOT=off` in `.env` disables the thread. Code: `backend/screener/autopilot.py`, `/api/autopilot/*`,
  `/api/market/indices`; tests `tests/test_autopilot.py`.
- **EMA backtest** (`#/ema-backtest`) lets you pick the instrument (NIFTY 50, NIFTY Bank, FINNIFTY or any NIFTY 100
  stock), the timeframe (5 m / 15 m / 30 m / 1 h / 1 d), the EMA periods, the direction, the quantity, an optional
  stop-loss or target, intraday square-off (default 15:15), costs per side and slippage. The latest result is
  saved in the database.
- **Data:** candles come from Upstox. Minute and hour candles are available from January 2022.
- **Caveat:** trades are simulated on the index or stock price itself, like a futures position. The video trades the
  signal with NIFTY options, and an option buyer gets less of each move and loses time value, so expect worse results.
- Code: `backend/screener/ema.py` (engine), `backend/app/services/ema.py`, and `/api/ema/*`. Tests:
  `.venv/bin/python -m tests.test_ema`.

## Push notifications (morning Upstox reminder)

On trading days, if Upstox isn't connected yet, the server sends a push notification at 09:00 IST: "Connect Upstox
for today". Weekends and NSE holidays are skipped; the holiday list comes from Upstox's public holiday API. Tapping
the notification opens the app and goes straight to the Upstox login page.

- **Turn it on for a device:** go to Settings → Notifications → **Turn on for this device**. Do this on each phone or
  computer. On iPhone, install the app first (Share → Add to Home Screen) and turn notifications on from the
  installed app.
- **Server setup (once):**
  1. Run `python main.py vapid`. This writes `VAPID_PUBLIC_KEY` and `VAPID_PRIVATE_KEY` into `backend/.env`. Keep
     these keys: new ones force every device to subscribe again.
  2. Add `PUSH_REMINDERS=on` (and optionally `PUSH_REMINDER_TIMES=09:00,09:20`) on the server only.
  3. Restart the API. A background thread checks every minute. Each reminder is sent once per slot per day: the
     database records it, so two running servers don't send it twice.
- **Development:** the service worker isn't registered by `npm run dev`. Test push with `npm run build && npm run
  preview`, or on the deployed site.
- Code: `backend/app/services/push.py`, `/api/push/*`, `frontend/public/push-sw.js`, `frontend/src/lib/push.js`.

## Crypto futures bot (Mudrex, 24/7)

A third system, **Crypto 9/21 EMA (Mudrex)**, trades USDT perpetual futures on [Mudrex](https://docs.trade.mudrex.com/docs/quickstart) with INR margin.

- **Rules:** signals use closed candles only. LONG when EMA 9 crosses above EMA 21 and the close is above EMA 200; SHORT is the mirror image. Each order carries an exchange-side stop-loss (`is_stoploss`) 2 × ATR(14) from the entry. The opposite 9/21 crossover closes the position.
- **Safety:**
  - Reads the open position first, so it never opens a duplicate.
  - Sets ISOLATED margin and leverage before every entry, capped by `CRYPTO_MAX_LEVERAGE` (default 3) and the coin's own maximum.
  - Caps margin per trade at `CRYPTO_MAX_MARGIN_INR` (default 5000).
  - Retries rate limits (429/423), 5xx and network drops with exponential backoff. An order whose reply was lost is looked up by `client_order_id`, never resent.
- **Dry run is the default.** It logs the exact order payload and keeps virtual positions. The app's PAPER mode forces a dry run. A live start needs a preview, the confirm box and typing START.
- **Mudrex "login":** Mudrex has no OAuth. Paste the API secret on Rules & settings → Connect Mudrex. It is checked against Mudrex, then stored Fernet-encrypted (key file `db/.mudrex.key`, chmod 600) and only the last 4 characters are ever shown. `MUDREX_API_SECRET` in `.env` takes priority.
- **Runs** inside the backend as a thread that ticks 2 s after each candle close (UTC). Set `CRYPTO_BOT=off` to disable it. State lives in the kv table, so a restart resumes the bot. The log is `backend/logs/trading_bot.log`.
- **Command line:**
  - `python -m crypto.backtester --days 365`
  - `python -m crypto.bot` (or `--once`)
  - A heartbeat makes sure only one runner, the app or the CLI, drives the bot.
- **Approximations:** sizing converts USDT to INR at `CRYPTO_USDT_INR` (default 90). The backtest ignores funding fees.
- **Backtest, 1h candles, last 365 days** (after 0.12% fees and 0.05% slippage per side): BTC −29%, ETH +4%, win rate about 24%. Treat these rules as unproven.

## Tests (run before every deploy)

`./test.sh` runs everything and stops at the first failure. `./test.sh backend` or `./test.sh frontend` runs one side.

- **Backend** (`backend/tests`, pytest): about 64 tests covering the API (sign-in enforced on every route,
  request/response shapes), the order guardrails, paper trading, the EMA engine and sizing, options (contract choice,
  ticks, charges, lifecycle), books, the order tracker, storage, push reminders and the database. Every test gets a
  throwaway SQLite file. There's no network, Upstox is faked, and the real database is never touched. Run with
  `cd backend && .venv/bin/python -m pytest`. Dev packages are in `requirements-dev.txt`.
- **Frontend** (`frontend/src/**/*.test.ts(x)`, Vitest + Testing Library): strict TypeScript (`npm run typecheck`),
  then unit tests for formatting, routes (including old links), settings diffs, the API client (errors, sign-in
  event), cache keys (a regression test for the bug where two queries shared a key) and the freshness policy, book
  periods and CSV export, Upstox ticks, and components (error boundary recovery, out-of-date notice, confirm dialog,
  tabs, the sortable table). Run with `npm test`.
- **Deploy gate:** `deploy.sh` runs the tests first. `deploy-lightsail.sh` runs them locally and refuses to deploy
  unpushed code. After pulling on the server, it runs the backend tests there too. If they fail, it rolls back to
  the previous commit and doesn't restart, so the running app stays as it was.

## Paper trading (test mode)

Settings → **Trading mode** switches the whole app between **real orders** (the default) and **paper trading**.

- **Paper orders** go through the same flow as real ones: preview, every guardrail, the confirmation popup, the
  tracker and the books. They are filled at once at the live Upstox price with virtual money, and **nothing is sent to
  Upstox's order API**. The order executor is swapped for `PaperExecutor`, and tests check that.
- **What's checked:** funds are checked against the virtual cash. A closed market is a warning, not a block, so you
  can try orders any time. 52-week paper stop-losses and targets are checked against the live price whenever
  positions are viewed.
- **Separation:** paper rows are tagged `mode = paper` and kept out of every live view, sync and reconciliation.
  Books have a **Real money / Paper** switch. **Reset paper account** deletes only paper orders and positions.
- **Visibility:** while paper mode is on, an amber strip shows at the top of every page, and order dialogs say
  "paper order".
- Code: `backend/screener/paper.py`, `/api/trading/*`.

## Frontend code (TypeScript)

- **Strict TypeScript everywhere.** Every API request and response is typed in `frontend/src/types/api.ts`, one
  section per backend router. When a backend response changes, change its interface there and the compiler lists
  every page to update.
- **Enums and constants** (trading mode, order stages, statuses, timeframes, sizing, book kinds, polling intervals)
  are in `frontend/src/constants/index.ts`, as `as const` objects plus union types.
- **Server calls:** typed endpoints in `src/api/client.ts`. Every read and write goes through the TanStack Query hooks
  in `src/api/queries.ts`, which also documents the cache policy (FRESH / LIVE / CACHED / FOREVER) and what each
  write invalidates.
- **Systems:** `src/strategies/index.tsx` is the registry. Routes are in `src/app/nav.ts`.

## Toasts

Success and error messages use **react-toastify** through `frontend/src/lib/toast.tsx`. Call it as
`toast.success(title, { description })`, or as `toast.loading(...)` followed by `toast.success(title, { id })`.

## Deploy (Lightsail backend + Firebase Hosting frontend)

- **Backend → AWS Lightsail**: `./deploy-lightsail.sh` pulls the code on the server, installs packages and restarts
  `myapp`. The SQLite file lives on the server's disk. Run `./deploy-lightsail.sh setup-sqlite` once to copy the old
  Supabase data into it and install the daily backup job.
- **Frontend → Firebase Hosting**: `API_URL=https://15-206-160-110.sslip.io ./deploy.sh frontend`.

> The Cloud Run path below is the old setup. Cloud Run's disk is wiped on every restart, so it can't hold a
> SQLite file. Use Lightsail for the backend.

### Old: Cloud Run

`./deploy.sh` does both parts (or `./deploy.sh backend` / `./deploy.sh frontend` for one):

- **Backend → Cloud Run** (`trading-api`, Mumbai). It's built from `backend/Dockerfile` with `TZ=Asia/Kolkata`.
  - `DATABASE_URL` and the Upstox key and secret go to **Secret Manager**, read from `backend/.env`. They never go
    into the image or the repo.
  - The service runs a single instance, because Upstox login states and order-confirmation tokens are kept in
    memory.
- **Frontend → Firebase Hosting** (`upstox-trading-003-268eb.web.app`). The web app calls the Cloud Run URL
  directly, because Hosting's proxy cuts requests off after 60 s and a first scan of the day can take longer.
  - The script also adds the site to Firebase Auth's authorised domains.

Requirements:
- The Firebase project must be on the **Blaze** plan (Cloud Run needs billing).
- `gcloud` and `firebase` must be logged in.
- The redirect URL on your Upstox app must be `https://trading-api-<project-number>.asia-south1.run.app/api/upstox/callback`.
  The script prints the exact URL.
- `DATABASE_URL` must use Supabase's **session pooler** (IPv4), because Cloud Run can't reach the IPv6-only direct
  host.

## Orders (Upstox) — every order confirmed (the autopilot: the day plan is confirmed)

**Buy + GTT** on the Buy candidates page and **Sell & clear GTT** on Orders & positions open a confirmation popup with
quantity, price, stop-loss, target, max loss, the exact steps, and every guardrail check. Nothing is sent until you tick
the acknowledgement, type the symbol and press Confirm. Every confirmed order is a **real order in your Upstox demat
account** (there is no paper mode). The server only places an order
with the one-time token from that preview (valid 2 minutes, single use).

- Buy = one Upstox **GTT MULTIPLE** order: ENTRY (buy now) + STOPLOSS + TARGET legs; whichever exit triggers first cancels the other.
- Sell = cancel that GTT, then market-sell the holding.
- Guardrails (server-side): NIFTY 100 only, order value ≤ `max_order_value`, stop < price < target, portfolio not full,
  not already held, no repeat within `duplicate_window_min`, live price within `price_tolerance_pct` of the plan,
  `max_orders_per_day`, market open, enough funds in the Upstox account. Limits can only be changed in `config.yaml`.
- **Tool portfolio:** every position the app opens is tracked on its own — quantity, buy fill, stop-loss/target GTT and
  status (PENDING → OPEN → EXITING → CLOSED, or CANCELLED), synced with Upstox every 30 s. If you also hold the same
  stock bought directly in Upstox, Holdings shows the split (**tool N / yours M**); the tool's buy limits count only its
  own positions, and **Sell** only ever sells the tool's shares.
- **Orders** shows today's Upstox order book (pending / executed / rejected / cancelled), GTTs and this tool's order log;
  **Holdings & positions** shows the demat holdings, today's positions and trades; **Upstox check** tests every API and
  reconciles the tool's log with the account (missing GTTs, quantity mismatches, rejected orders).

## Automating later

`main.py` exits non-zero on failure and saves every run to the database, so it can run from cron:

```cron
# 4:15 PM IST, weekdays, after the close — saves to the SQLite database
45 10 * * 1-5  cd /path/to/backend && .venv/bin/python main.py >> cron.log 2>&1
```

Cron only scans and backtests; it can't place orders (orders need the confirmation popup).

> Caveats: the backtest uses today's NIFTY 100 list, so stocks that dropped out of the index are missing
> (survivorship bias). Results are not investment advice. Start with small positions.
