/**
 * App-wide enums and constants. Enums are `as const` objects + a union type of the same name, so the
 * value (`TradingMode.Paper`) and the type (`TradingMode`) read the same and plain API strings type-check.
 * Keep these in step with backend/screener/constants.py.
 */

/** live = real Upstox orders (default) · paper = virtual money, never sent to Upstox */
export const TradingMode = { Live: 'live', Paper: 'paper' } as const
export type TradingMode = (typeof TradingMode)[keyof typeof TradingMode]

/** The trading systems (see src/strategies/index.tsx). */
export const StrategyId = { Breakout52w: '52w', Ema: 'ema', Crypto: 'crypto', CryptoDca: 'crypto_dca', Us: 'us' } as const
export type StrategyId = (typeof StrategyId)[keyof typeof StrategyId]

export const OrderAction = { Buy: 'BUY', Sell: 'SELL' } as const
export type OrderAction = (typeof OrderAction)[keyof typeof OrderAction]

/** Where an order placed from the app is now (order tracker). */
export const OrderStage = {
  Waiting: 'waiting', Holding: 'holding', Exiting: 'exiting', Sent: 'sent', Filled: 'filled',
  Closed: 'closed', Failed: 'failed', Cancelled: 'cancelled', Test: 'test',
} as const
export type OrderStage = (typeof OrderStage)[keyof typeof OrderStage]
export const ACTIVE_STAGES: readonly OrderStage[] = [OrderStage.Waiting, OrderStage.Holding, OrderStage.Exiting, OrderStage.Sent]

/** 52-week tool position lifecycle. */
export const ToolStatus = { Pending: 'PENDING', Open: 'OPEN', Exiting: 'EXITING', Closed: 'CLOSED', Cancelled: 'CANCELLED' } as const
export type ToolStatus = (typeof ToolStatus)[keyof typeof ToolStatus]

/** EMA option position lifecycle. */
export const OptionStatus = { ...ToolStatus, Failed: 'FAILED' } as const
export type OptionStatus = (typeof OptionStatus)[keyof typeof OptionStatus]

/** What an EMA position holds: index options, or intraday shares of a stock. */
export const Segment = { Option: 'option', Equity: 'equity' } as const
export type Segment = (typeof Segment)[keyof typeof Segment]

/** How long a system holds a trade: intraday systems can run on autopilot. */
export const Horizon = { Intraday: 'intraday', Positional: 'positional', Always: '24x7' } as const
export type Horizon = (typeof Horizon)[keyof typeof Horizon]

/** Intraday autopilot day plan lifecycle. */
export const PlanStatus = { Armed: 'armed', Running: 'running', Paused: 'paused', Stopped: 'stopped', Done: 'done' } as const
export type PlanStatus = (typeof PlanStatus)[keyof typeof PlanStatus]
export const ACTIVE_PLAN: readonly PlanStatus[] = [PlanStatus.Armed, PlanStatus.Running, PlanStatus.Paused]

export const OptionType = { Call: 'CE', Put: 'PE' } as const
export type OptionType = (typeof OptionType)[keyof typeof OptionType]

/** Upstox product: I = intraday (squared off by Upstox), D = carry forward (NRML / delivery). */
export const Product = { Intraday: 'I', Carry: 'D' } as const
export type Product = (typeof Product)[keyof typeof Product]

export const EmaTimeframe = { M5: '5m', M15: '15m', M30: '30m', H1: '1h', D1: '1d' } as const
export type EmaTimeframe = (typeof EmaTimeframe)[keyof typeof EmaTimeframe]

/** EMA direction: always in the market (long + short) or long only. */
export const EmaMode = { LongShort: 'long_short', LongOnly: 'long_only' } as const
export type EmaMode = (typeof EmaMode)[keyof typeof EmaMode]

/** EMA position size: from capital (% of equity) or a fixed quantity. */
export const EmaSizing = { Capital: 'capital', Fixed: 'fixed' } as const
export type EmaSizing = (typeof EmaSizing)[keyof typeof EmaSizing]

export const Trend = { Bullish: 'bullish', Bearish: 'bearish' } as const
export type Trend = (typeof Trend)[keyof typeof Trend]

/** Book entry kinds (the backend returns their labels in `kinds`). */
export const BookKind = { Trade: 'trade', Charge: 'charge', Income: 'income', Deposit: 'deposit', Withdrawal: 'withdrawal' } as const
export type BookKind = (typeof BookKind)[keyof typeof BookKind]

/** Data groups that Settings → Data & storage can delete. */
export const StorageGroup = { Runs: 'runs', Ema: 'ema', Prices: 'prices' } as const
export type StorageGroup = (typeof StorageGroup)[keyof typeof StorageGroup]

/** Upstox order-book buckets. */
export const OrderBucket = { Pending: 'pending', Executed: 'executed', Rejected: 'rejected', Cancelled: 'cancelled' } as const
export type OrderBucket = (typeof OrderBucket)[keyof typeof OrderBucket]

/** How often live data is polled while shown (ms). */
export const POLL = { Quote: 15_000, OptionPositions: 20_000, AutoPilot: 15_000, Orders: 30_000, Signal: 60_000, Account: 60_000 } as const

/** Hard limits mirrored from the backend for help text (the backend enforces the real ones). */
export const MAX_EMA_SLOW = 400
export const INTRADAY_HISTORY_FROM = '2022-01-01'
