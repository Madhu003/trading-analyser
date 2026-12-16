# Design system (what every screen follows)

Distilled from how Zerodha Kite, Groww, Upstox, Binance and Robinhood present money. Enforced by `src/__guards__/design.test.ts`.

| Topic | Rule | Use |
|---|---|---|
| Money | Indian grouping, ₹, no decimals for balances/amounts | `inr()` |
| P&L | Always signed, 2 decimals, green up / red down / neutral at 0 | `pnlInr()` + `tone()` |
| Percent | Signed, up to 2 decimals | `pct()` |
| Market price | Precision fits the size (0.2725, 188.25, 48,165.27) | `price()` |
| Colour | Green = gain/long/live/ok, red = loss/short/error/danger, amber = paper/dry-run/warning, grey = neutral. Never colour a number against a benchmark; use its own sign | `tone()`, `ToneBadge` |
| Live | Green badge with rippling dot; red is reserved for "real money" warnings | `LiveBadge`, `LiveDot` |
| Time | IST only, never labelled UTC | `istStamp()`, `istShort()`, `dateTime()`, `istToday()` |
| Numbers | Tabular figures so columns don't jitter | `tabular-nums` |
| Position | 3 lines: side · coin · P&L / qty @ entry → price / stop · leverage · action | `CryptoPosCard` |
| Event | 3 lines: kind chip · coin · time / message / detail chips, left stripe by kind | `EventCard` |
| Long forms | Collapsible accordion, closed by default | `<Section collapsible defaultOpen={false}>` |
| Real-time | Prices, P&L, positions and balances are never cached or kept offline | polling / WebSocket only |

## One UI for every system (crypto is the reference)

Every system's pages are built from the same generic components, so a feature added to one shows up everywhere:

- `TradeCard` / `TradeList` / `TradeSections` — a position in 3 lines, search + chip filters, a signed total-P&L row, and "Open positions" / "Closed positions" sections. Map your rows to `TradeRow`; don't draw your own position table.
- `ActivityFeed` / `feedFromText` — the log as cards with type, side and mode chips and filters. Crypto parses its own lines; stock systems use `feedFromText`.
- `LiveBadge` for anything running or streaming real prices; `Section` (collapsible) for every block; `CardFilter` for filters.

## Pages: the same three for every system

Dashboard (automation · positions · signals · activity), Backtest, Rules & settings. Old `today`, `autopilot` and `positions` links open the Dashboard. Every list inside a card has a max height and scrolls on its own (`TradeList`, `ActivityFeed`, `DataTable`, signal cards); every titled `Section` is an accordion.


## Systems are automatic; by-hand orders live on Manual trade

The three system menus (Dashboard, Backtest, Rules & settings) only show what a system does by itself: its automation,
positions, signals and activity. Every order you place yourself, for stocks, options and crypto, is on the separate
**Manual trade** page (`#/manual`). Components that can place an order take an explicit opt-in (`canBuy`, `manual`,
`ticket`), default off, so a system page cannot grow an order button by accident.
