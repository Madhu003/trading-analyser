/**
 * Every request and response of the backend API (FastAPI, backend/app/handlers/*), as the web app uses it.
 * One section per router. Numbers are rupees / percent numbers (30 = 30%) unless the name says otherwise.
 * Dates are ISO strings: "2026-12-05" (day) or "2026-12-05T14:01:26+05:30" (time, IST).
 * When you change a backend response, change its interface here — the compiler then shows every page to update.
 */
import type {
  BookKind, EmaMode, EmaSizing, EmaTimeframe, OptionStatus, OptionType, OrderAction, OrderBucket, OrderStage,
  PlanStatus, Product, Segment, StorageGroup, StrategyId, ToolStatus, TradingMode, Trend,
} from '@/constants'

/** Error thrown by the API client: message = backend `detail`, status = HTTP status. */
export interface ApiError extends Error {
  status?: number
}

// ─────────────────────────────────────────────────────────────── system  (/api/health, /api/me, /api/settings)
export interface Health { status: 'ok' }

export interface Me { uid: string; email: string; name: string | null; provider: string | null }

/** 52-week breakout settings (config.yaml defaults; the UI edits a copy for the next run). */
export interface BreakoutSettings {
  capital: number
  sizing_mode: 'fixed_amount' | 'risk_pct'
  capital_per_stock: number
  risk_per_trade_pct: number
  stop_loss_pct: number
  target_pct: number
  max_position_pct: number
  max_open_positions: number
  cost_per_side_pct: number
  timeframe: 'weekly' | 'daily'
  lookback_bars: number
  signal_price: 'high' | 'close'
  near_high_tolerance_pct: number
  trail_bars: number
  target_action: 'exit' | 'hold'
  same_bar_rule: 'stop_first' | 'target_first'
  time_stop_days: number
  /** time stop sells only if the gain is below this % (null = always sells) */
  time_stop_min_gain_pct: number | null
  market_filter: 'off' | 'nifty50' | 'universe'
  market_ema_days: number
  trend_filter: boolean
  min_volume_ratio: number
  volume_avg_bars: number
  min_price: number
  min_turnover_cr: number
  atr_stop_mult: number
  trail_mode: 'low' | 'ema' | 'pct'
  trail_ema_days: number
  trail_pct: number
  backtest_start: string
  backtest_end: string
  data_source: 'upstox' | 'dummy'
  allow_dummy_fallback?: boolean
  use_live_ltp?: boolean
  symbols: string[]
  max_order_value: number
  max_orders_per_day: number
  price_tolerance_pct: number
  duplicate_window_min: number
  max_option_order_value: number
  max_option_lots: number
  save_runs?: boolean
  keep_runs?: number
  upstox_connected?: boolean
  end_date?: string
  [key: string]: unknown
}

/** Settings keys a run may override (strings so form values can be blank). */
export type BreakoutOverrides = Partial<Record<keyof BreakoutSettings, unknown>>

export interface StorageStatus {
  path: string
  size_mb: number
  runs: number
  orders: number
  tool_positions: number
  price_rows: number
  universe: number
  keep_runs?: number
}

// ─────────────────────────────────────────────────────────────── 52-week runs  (/api/run, /api/results, /api/runs)
/** A NIFTY 100 stock at a new 52-week high today, sized and priced for a buy. */
export interface Signal {
  symbol: string
  name: string
  industry: string
  hit_date: string
  /** 'day_high' (closed day) or 'live' (crossed during today's session) */
  hit_on: string
  price: number
  price_source: string
  day_high: number
  prior_52w_high: number
  pct_vs_52w_high: number
  hits_last_5_days: number
  fresh_breakout: boolean
  qty: number
  investment: number
  initial_sl: number
  tsl: number
  stop_loss: number
  target: number
  max_loss: number
  potential_gain: number
  size_capped: boolean
  /** breakout bar volume ÷ average of the prior bars */
  volume_ratio?: number | null
  /** false = a 52-week high that fails the extra entry rules (volume / trend / liquidity) */
  filters_ok?: boolean
  filter_note?: string | null
}

/** Market filter state of a run: new buys only while the index is above its EMA. */
export interface MarketState {
  filter: 'off' | 'nifty50' | 'universe'
  used?: string
  index?: string
  ema_days?: number
  date?: string
  close?: number
  ema?: number | null
  buys_allowed?: boolean
  days_blocked_pct?: number
  note?: string
}

/** One backtest trade (open trades are priced at the current price, cmp). */
export interface LedgerRow {
  sr: number
  symbol: string
  entry_date: string
  exit_date: string | null
  entry_price: number
  days_held: number
  bars_held: number
  cmp: number | null
  initial_sl: number
  tsl: number | null
  stop_loss: number
  target: number
  exit_price: number | null
  qty: number
  invested: number
  charges: number
  pnl: number
  ret_pct: number
  /** "TGT Hit" | "TSL Hit" | "SL Hit" | "Time Stop" | "Open" … */
  remarks: string
  status: 'open' | 'closed' | string
}

/** One day of the equity curve (shared by the 52-week and EMA backtests). */
export interface EquityPoint {
  date: string
  equity: number
  cash?: number
  benchmark?: number | null
  drawdown_pct?: number | null
  benchmark_drawdown_pct?: number | null
  open_positions?: number
  invested_pct?: number
}

export interface BacktestSummary {
  start: string
  end: string
  years: number
  initial_capital: number
  final_equity: number
  total_return_pct: number
  cagr_pct: number
  max_drawdown_pct: number
  sharpe: number | null
  benchmark_return_pct: number
  benchmark_cagr_pct: number
  benchmark_max_drawdown_pct: number
  closed_trades: number
  wins: number
  losses: number
  win_rate_pct: number
  breakeven_win_rate_pct: number
  avg_win: number | null
  avg_loss: number | null
  profit_factor: number | null
  expectancy_per_trade: number | null
  realized_pnl: number
  unrealized_pnl: number
  open_positions: number
  avg_hold_days: number
  avg_invested_pct: number
  signals_total: number
  skipped_no_slot: number
  skipped_no_cash: number
  /** strategy bars on which the market filter blocked new buys */
  market_blocked_bars?: number
  market?: MarketState | null
}

export interface BacktestPortfolio {
  starting_capital: number
  invested_capital: number
  current_cash: number
  market_value: number
  portfolio_value: number
  net_pnl: number
  realized_pnl: number
  unrealized_pnl: number
  capital_per_stock: number
  sizing: string
  net_return_pct: number
  return_on_capital_pct: number
  total_trades: number
  open_trades: number
  closed_trades: number
  tgt_hit: number
  tsl_hit: number
  sl_hit: number
}

export interface TrustCheck { check: string; status: 'pass' | 'warn' | 'fail'; detail: string }
export interface Trust { score: number; verdict: string; checks: TrustCheck[]; caveats: string[] }

/** AmiBroker-style report: sections of label / value rows. */
export interface ReportStat { label: string; value: number | null; kind: 'money' | 'pct' | 'num' | 'int' | 'text'; tone: 'pos' | 'neg' | '' }
export interface ReportSection { title: string; headline: string; rows: ReportStat[] }

export interface YearRow { year: number; strategy_pct: number; benchmark_pct: number; max_drawdown_pct: number }
/** Monthly returns %: one row per year, a key per month (Jan … Dec) and full_year. */
export type MonthRow = { year: number; full_year: number | null } & Partial<Record<'Jan' | 'Feb' | 'Mar' | 'Apr' | 'May' | 'Jun' | 'Jul' | 'Aug' | 'Sep' | 'Oct' | 'Nov' | 'Dec', number | null>>
export interface ExitBreakdownRow { remarks: string; count: number; total_pnl: number; avg_pnl: number; avg_ret_pct: number; avg_days: number }
export interface PerSymbolRow { symbol: string; trades: number; total_pnl: number; win_rate_pct: number; best: number; worst: number }

export interface Backtest {
  summary: BacktestSummary
  portfolio: BacktestPortfolio
  trust: Trust
  report: ReportSection[]
  ledger: LedgerRow[]
  equity_curve: EquityPoint[]
  yearly: YearRow[]
  monthly: MonthRow[]
  exit_breakdown: ExitBreakdownRow[]
  per_symbol: PerSymbolRow[]
}

export interface RunResult {
  run_id?: number | null
  run_at: string
  data_source: string
  market_date?: string | null
  live_prices?: boolean
  storage_error?: string
  settings: BreakoutSettings
  signals: Signal[]
  backtest: Backtest
}

export interface RunListItem {
  run_id: number
  run_at: string
  data_source?: string | null
  market_date?: string | null
  cagr_pct?: number | null
  benchmark_cagr_pct?: number | null
  max_drawdown_pct?: number | null
  closed_trades?: number | null
  trust_score?: number | null
}

// ─────────────────────────────────────────────────────────────── charts  (/api/chart/{symbol})
export interface Candle { time: string; open: number; high: number; low: number; close: number; volume: number }
export interface ChartPoint { time: string; value: number }
export interface StockChart {
  symbol: string
  name: string
  source: string
  timeframe: string
  trail_bars: number
  candles: Candle[]
  high52: ChartPoint[]
  trail: ChartPoint[]
  /** backtest trades of this stock (ledger rows) */
  trades: LedgerRow[]
  signal: Signal | null
}

// ─────────────────────────────────────────────────────────────── Upstox login  (/api/upstox/*, /api/quotes)
export interface UpstoxStatus {
  configured: boolean
  connected: boolean
  user_name?: string
  user_id?: string
  email?: string
  token_issued_at?: string | null
  token_expires_at?: string | null
  token_source?: 'login' | 'env' | null
  error?: string
}
export interface LoginUrl { url: string }
/** {symbol: last traded price} */
export type Quotes = Record<string, number | null>

// ─────────────────────────────────────────────────────────────── 52-week orders  (/api/orders/*)
export interface OrderCheck { check: string; ok: boolean; blocking: boolean; detail: string }

export interface OrderPreviewRequest {
  action: OrderAction
  symbol: string
  qty?: number | null
  price?: number | null
  stop_loss?: number | null
  target?: number | null
  /** trailing stop-loss gap, % of the price (null = the stop's own distance, 0 = off) */
  trail_pct?: number | null
}

/** Preview of a real (or paper) order: plan + every guardrail; confirm_token only when nothing blocks. */
export interface OrderPreview<Plan = StockOrderPlan> {
  mode: TradingMode
  kind?: string
  action: OrderAction
  symbol: string
  plan: Plan
  checks: OrderCheck[]
  blocked_by: string[]
  steps: string[]
  confirm_token?: string
  expires_in?: number
}

export interface StockOrderPlan {
  qty: number
  /** Upstox trailing stop-loss: ₹ the stop stays below the highest price since the buy (0 = no trailing) */
  trailing_gap?: number
  trail_pct?: number
  price: number
  value: number
  stop_loss?: number
  target?: number
  max_loss?: number
  potential_gain?: number
  instrument_key?: string
  name?: string
  gtt_id?: string | null
  position_id?: number | null
  avg_price?: number | null
  pnl_estimate?: number
}

export interface PlacedOrder {
  mode: TradingMode
  action: OrderAction
  symbol: string
  qty: number
  price: number
  status: string
  order_id?: string | null
  gtt_id?: string | null
  message?: string | null
  tool_position_id?: number
  position_id?: number
}

export interface OrderRow {
  id: number
  time: string
  mode?: TradingMode | string | null
  action?: OrderAction | null
  symbol?: string | null
  qty?: number | null
  price?: number | null
  stop_loss?: number | null
  target?: number | null
  value?: number | null
  status?: string | null
  order_id?: string | null
  gtt_id?: string | null
  message?: string | null
  broker_status?: string | null
  strategy?: StrategyId | string | null
}

export interface OrderLog {
  mode: string
  limits: { max_order_value: number; max_orders_per_day: number; price_tolerance_pct: number; duplicate_window_min: number; max_open_positions: number }
  orders: OrderRow[]
}

// ─────────────────────────────────────────────────────────────── broker views  (/api/broker/*, /api/tool/positions)
export interface BrokerOverview {
  user_name?: string | null
  user_id?: string | null
  broker?: string | null
  available_margin?: number | null
  used_margin?: number | null
  market_status?: string | null
}

export interface BrokerOrder {
  order_id?: string | null
  time?: string | null
  symbol: string
  side?: OrderAction | null
  qty?: number | null
  filled?: number | null
  pending?: number | null
  price?: number | null
  trigger_price?: number | null
  avg_price?: number | null
  order_type?: string | null
  product?: string | null
  status?: string | null
  bucket: OrderBucket | string
  message?: string | null
  tag?: string | null
  from_tool: boolean
}

export interface GttLeg { strategy: string; trigger_type?: string; trigger_price?: number | null; status?: string | null; order_id?: string | null; message?: string | null; side?: string }
export interface GttOrder { gtt_order_id: string; symbol: string; qty?: number | null; state: string; legs: GttLeg[]; created_at?: string | null; expires_at?: string | null }

export interface Holding {
  /** Upstox instrument key, for the live price feed */
  instrument_key?: string | null
  symbol: string
  name?: string
  qty: number
  tool_qty: number
  other_qty: number
  avg_price?: number | null
  last_price?: number | null
  pnl?: number | null
  invested?: number | null
  value?: number | null
  day_change_pct?: number | null
  pnl_pct?: number | null
  /** shares bought in the last day, not settled yet */
  t1_qty?: number | null
  product?: string | null
  buy_qty?: number | null
  sell_qty?: number | null
  /** the app's own position in this stock (52-week system) */
  tool_position_id?: number | null
  gtt_id?: string | null
  stop_loss?: number | null
  target?: number | null
  from_tool: boolean
  nifty100: boolean
}

export interface Position {
  instrument_key?: string | null
  symbol: string
  product?: string | null
  qty?: number | null
  avg_price?: number | null
  last_price?: number | null
  buy_qty?: number
  sell_qty?: number
  pnl?: number | null
  realised?: number | null
  unrealised?: number | null
}

export interface Trade { trade_id?: string | null; order_id?: string | null; time?: string | null; symbol: string; side?: OrderAction | null; qty?: number | null; price?: number | null; product?: string | null }

export interface SyncResult { checked: number; updated: number; tool_position_changes: number }

export interface TallyCheck { check: string; ok: boolean; ms: number; detail: string }
export interface TallyFinding { level: 'error' | 'warn' | 'ok' | 'info'; item: string; detail: string }
export interface Tally { ok: boolean; checked_at: string; checks: TallyCheck[]; findings: TallyFinding[]; counts: Record<string, number> }

/** A 52-week position opened from the app (live or paper). */
export interface ToolPosition {
  instrument_key?: string | null
  /** client-side: the price is streaming live */
  live?: boolean
  id: number
  symbol: string
  name?: string
  qty: number
  status: ToolStatus
  plan_price?: number | null
  fill_price?: number | null
  stop_loss?: number | null
  target?: number | null
  gtt_id?: string | null
  exit_price?: number | null
  exit_reason?: string | null
  pnl?: number | null
  unrealized_pnl?: number | null
  ltp?: number | null
  invested?: number | null
  note?: string | null
  outside_qty?: number | null
  created_at?: string | null
  opened_at?: string | null
  closed_at?: string | null
  strategy?: StrategyId | null
  mode?: TradingMode | null
}
export interface ToolPositions { positions: ToolPosition[]; changes: Array<Record<string, unknown>>; mode?: TradingMode }

// ─────────────────────────────────────────────────────────────── 9/21 EMA  (/api/ema/*)
export interface EmaSettings {
  instrument_key: string
  symbol: string
  timeframe: EmaTimeframe
  fast: number
  slow: number
  mode: EmaMode
  capital: number
  sizing: EmaSizing
  position_pct: number
  lot_size: number
  quantity: number
  stop_loss_pct: number
  target_pct: number
  intraday_squareoff: boolean
  squareoff_time: string
  cost_per_side_pct: number
  slippage_pct: number
  backtest_start: string
  backtest_end: string
}
/** What the settings form holds: any field may be blank while typing. */
export type EmaSettingsForm = { [K in keyof EmaSettings]: EmaSettings[K] | '' } & { stocks?: { key: string; symbol: string }[] }

export interface Instrument { key: string; symbol: string; name: string }
export interface TimeframeOption { value: EmaTimeframe; label: string; intraday: boolean }
export interface EmaOptions { indices: Instrument[]; stocks: Instrument[]; defaults: EmaSettings; timeframes: TimeframeOption[] }

/** One candle with both EMAs; cross = +1 bullish crossover on this candle, -1 bearish, 0 none. */
export interface EmaCandle { time: string; open: number; high: number; low: number; close: number; ema_fast: number; ema_slow: number; cross: number }

export interface EmaSignal {
  symbol: string
  instrument_key: string
  timeframe: EmaTimeframe
  checked_at: string
  bar_time: string
  last_price: number
  bar_close: number
  ema_fast: number
  ema_slow: number
  gap_pct: number
  trend: Trend
  fresh_cross: boolean
  action: string
  forming_bar: boolean
  last_cross: { time: string; direction: Trend; close: number; bars_ago: number } | null
  candles: EmaCandle[]
}
/** The fields of EmaSettings the signal needs. */
export type EmaSignalRequest = Pick<EmaSettings, 'instrument_key' | 'symbol' | 'timeframe' | 'fast' | 'slow' | 'mode'>

export interface EmaTrade {
  side: 'LONG' | 'SHORT'
  signal_time: string
  entry_time: string
  entry_price: number
  exit_time: string
  exit_price: number
  qty: number
  points: number
  gross_pnl: number
  charges: number
  net_pnl: number
  return_pct: number
  exit_reason: string
  bars: number | null
}

export interface EmaSideStats { trades: number; net_pnl: number; win_rate_pct: number | null }

export interface EmaSummary {
  trades: number
  wins: number
  losses: number
  win_rate_pct: number | null
  net_pnl: number
  gross_pnl: number
  charges: number
  return_pct: number
  cagr_pct: number | null
  max_drawdown_pct: number
  benchmark_max_drawdown_pct: number
  benchmark_return_pct: number
  profit_factor: number | null
  avg_win: number | null
  avg_loss: number | null
  expectancy: number | null
  largest_win: number | null
  largest_loss: number | null
  max_losing_streak: number
  sharpe: number | null
  avg_points: number | null
  long: EmaSideStats
  short: EmaSideStats
  exit_reasons: Record<string, number>
  first_bar: string
  last_bar: string
  bars: number
  final_equity: number
  skipped_entries?: number
  avg_qty?: number | null
}

export interface EmaBacktestResult {
  settings: EmaSettings
  summary: EmaSummary
  trades: EmaTrade[]
  open_trade: { side: 'LONG' | 'SHORT'; entry_time: string; entry_price: number; last_price: number; qty?: number; unrealised_pnl: number } | null
  equity_curve: EquityPoint[]
  candles: EmaCandle[]
  run_at: string
  storage_error?: string
}

// ── EMA options (real or paper orders)
export interface OptionOrderPlan {
  underlying?: string
  underlying_key?: string
  spot?: number | null
  instrument_key: string
  trading_symbol: string
  /** option = an index option; equity = intraday shares of a stock (no contract fields) */
  segment?: Segment
  option_type: OptionType | null
  strike: number | null
  atm_strike?: number | null
  expiry: string | null
  lot_size: number
  lots: number | null
  qty: number
  ltp: number | null
  price: number | null
  value: number
  max_loss?: number
  product: Product
  buffer_pct?: number
  signal?: Trend
  signal_time?: string | null
  timeframe?: EmaTimeframe
  position_id?: number
  entry_price?: number
  pnl_estimate?: number | null
}

export interface OptionBuyRequest {
  settings: EmaSignalRequest
  lots: number
  expiry: 'nearest' | 'next'
  offset: number
  product: Product
  option_type: OptionType | null
}

/** Intraday share buy of a stock from its EMA signal (POST /api/ema/equity/preview). */
export interface EquityBuyRequest { settings: EmaSignalRequest; qty: number }

export type OptionOrderPreview = OrderPreview<OptionOrderPlan> & { signal?: Omit<EmaSignal, 'candles'> }

/** An EMA position: index option or intraday shares, bought by hand or by the autopilot (plan_id). */
export interface OptionPosition {
  /** client-side: the price is streaming live */
  live?: boolean
  id: number
  strategy: StrategyId
  mode?: TradingMode | null
  segment: Segment
  plan_id?: number | null
  exit_wanted?: string | null
  underlying?: string | null
  instrument_key: string
  trading_symbol: string
  option_type?: OptionType | null
  strike?: number | null
  expiry?: string | null
  lot_size?: number | null
  lots?: number | null
  qty: number
  product?: Product | null
  signal?: Trend | null
  signal_time?: string | null
  limit_price?: number | null
  entry_price?: number | null
  exit_price?: number | null
  status: OptionStatus
  pnl?: number | null
  charges?: number | null
  note?: string | null
  created_at?: string | null
  opened_at?: string | null
  closed_at?: string | null
  ltp?: number | null
  unrealised_pnl?: number | null
  invested?: number
}
export interface OptionPositions { positions: OptionPosition[]; limits: { max_option_order_value: number; max_option_lots: number } }

// ─────────────────────────────────────────────────────────────── order tracker  (/api/tracker)
export interface TrackedOrder {
  id: number
  time: string
  mode: TradingMode
  strategy: StrategyId | string
  action: OrderAction
  symbol: string
  qty: number | null
  price: number | null
  stop_loss: number | null
  target: number | null
  value: number | null
  order_id: string | null
  gtt_id: string | null
  status: string | null
  broker_status: string | null
  synced_at: string | null
  message: string | null
  stage: OrderStage
  steps: string[]
  /** how many of `steps` are done */
  done: number
  detail: string | null
  position: { id: number; status: string; pnl: number | null; fill_price: number | null; exit_price: number | null } | null
}
export interface Tracker { orders: TrackedOrder[]; counts: { active: number; closed: number; failed: number; all: number } }

// ─────────────────────────────────────────────────────────────── books  (/api/books)
export interface BookEntry {
  /** "j-12" manual entry, "p-3" closed 52-week position, "o-5" closed EMA option position */
  id: string
  entry_id: number | null
  source: 'manual' | 'app'
  kind: BookKind
  date: string
  strategy: StrategyId | string | null
  symbol: string | null
  side: 'LONG' | 'SHORT' | null
  qty: number | null
  entry_price: number | null
  exit_price: number | null
  charges: number | null
  amount: number
  note: string | null
  created_at?: string | null
}
export interface BooksSummary {
  realised_pnl: number
  trading_pnl: number
  charges: number
  income: number
  trades: number
  wins: number
  win_rate_pct: number | null
  profit_factor: number | null
  deposits: number
  withdrawals: number
  net_added: number
  by_strategy: Array<{ strategy: string; pnl: number; trades: number; wins: number }>
  by_month: Array<{ month: string; pnl: number; trades: number }>
}
// ─────────────────────────────────────────────────────────────── reports  (/api/reports): this app's own transactions
export interface ReportRow {
  id: string; system: string; system_name: string; asset: string; asset_name: string; source: 'Manual' | 'Auto'; mode: TradingMode
  symbol: string; side: 'LONG' | 'SHORT'; qty: number; entry_price: number | null; exit_price: number | null; invested: number
  opened_at: string | null; closed_at: string | null; opened_day: string; closed_day: string; status: 'open' | 'closed'
  pnl: number | null; charges: number | null; reason: string | null; note: string | null; leverage: string | null
  detail: Record<string, string | number | null | undefined> | null
}
export interface ReportLedgerEntry {
  id: string; kind: string; kind_name: string; time: string | null; day: string; system: string; system_name: string; asset: string; asset_name: string
  source: string; mode: TradingMode; symbol: string | null; side: string | null; qty: number | null; price: number | null; amount: number | null; note: string
}
export interface ReportGroup { key: string; label: string; pnl: number; trades: number; wins: number }
export interface ReportSummary {
  realised_pnl: number; trades: number; wins: number; win_rate_pct: number | null; profit_factor: number | null; charges: number
  open: number; open_invested: number; by_system: ReportGroup[]; by_asset: ReportGroup[]; by_source: ReportGroup[]; by_month: ReportGroup[]
}
export interface Reports {
  mode: TradingMode; rows: ReportRow[]; ledger: ReportLedgerEntry[]; summary: ReportSummary
  systems: Record<string, string>; assets: Record<string, string>; note: string
}
export interface Books { entries: BookEntry[]; summary: BooksSummary; kinds: Record<BookKind, string>; mode: TradingMode }
export interface NewBookEntry {
  kind: BookKind
  date: string
  strategy?: string
  symbol?: string
  side?: 'LONG' | 'SHORT'
  qty?: number | string
  entry_price?: number | string
  exit_price?: number | string
  charges?: number | string
  amount?: number | string
  note?: string
}

// ─────────────────────────────────────────────────────────────── storage  (/api/storage/*)
export interface StorageItem { id: StorageGroup; label: string; mb: number; rows: number; detail: string; effect: string }
export interface StorageUsage { total_mb: number; other_mb: number; items: StorageItem[]; note: string }
export type StorageResult = StorageUsage & { message: string }

// ─────────────────────────────────────────────────────────────── trading mode  (/api/trading)
export interface PaperAccount {
  starting_cash: number
  cash: number
  invested: number
  realised_pnl: number
  closed_trades: number
  open_positions: number
  since: string | null
}
export interface TradingState { mode: TradingMode; modes: TradingMode[]; paper: PaperAccount }

// ─────────────────────────────────────────────────────────────── push notifications  (/api/push)
export interface PushDevice { endpoint: string; user_agent: string | null; created_at: string | null; last_sent_at: string | null }
export interface PushInfo { configured: boolean; public_key: string | null; reminders: boolean; reminder_times: string[]; devices: PushDevice[] }
export interface PushSendResult { sent: number; failed: number; removed: number }

// ─────────────────────────────────────────────────────────────── index stock lists  (/api/market)
export interface IndexList { id: string; name: string }
export interface IndexCatalogue { lists: IndexList[]; indices: Instrument[] }
export interface IndexStock extends Instrument { industry: string }
export interface IndexMembers { id: string; stocks: IndexStock[] }

// ─────────────────────────────────────────────────────────────── intraday autopilot  (/api/autopilot)
/** A stock (traded as intraday shares) or an index (traded with options) in a day plan. */
export interface PlanInstrument { key: string; symbol: string; segment?: Segment }

export type AutoSystem = 'ema' | 'orb'
export interface PlanConfig {
  /** plans of different systems run side by side (one per system) */
  system: AutoSystem
  /** orb: the opening range is the first N minutes after 09:15 */
  orb_minutes: number
  instruments: PlanInstrument[]
  timeframe: EmaTimeframe
  fast: number
  slow: number
  /** most money in positions at any moment */
  budget: number
  max_positions: number
  max_trades: number
  /** the day's loss limit (realised + open): everything is sold and the plan stops */
  max_loss: number
  stop_loss_pct: number
  target_pct: number
  option_stop_pct: number
  option_target_pct: number
  /** trailing stop, % below the highest price since the buy (0 = off) */
  trail_pct?: number
  option_trail_pct?: number
  option_offset: number
  option_expiry: 'nearest' | 'next'
  start_time: string
  last_entry_time: string
  squareoff_time: string
  /** budget / max_positions (read only) */
  per_trade?: number
}
export type PlanForm = { [K in keyof PlanConfig]: PlanConfig[K] | '' }

export interface DayPlan {
  id: number
  date: string
  system: AutoSystem
  mode: TradingMode
  status: PlanStatus
  config: PlanConfig
  state: Record<string, unknown>
  created_at: string
  ended_at?: string | null
  end_reason?: string | null
}

export interface PlanEvent { id: number; plan_id: number; time: string; level: 'info' | 'trade' | 'warn' | 'error'; symbol?: string | null; message: string }
export interface PlanPnl { realised: number; unrealised: number; total: number; in_use: number; entries: number; open: number }
export interface PlanSummary { id: number; date: string; mode: TradingMode; status: PlanStatus; end_reason?: string | null; budget: number; stocks: string[]; pnl: number; trades: number }

export interface AutoPlanView { plan: DayPlan; positions: OptionPosition[]; events: PlanEvent[]; pnl: PlanPnl }
export interface AutoPilotStatus {
  mode: TradingMode
  plan: DayPlan | null
  /** every plan still running today (one per system) */
  plans: AutoPlanView[]
  systems: Record<AutoSystem, string>
  positions: OptionPosition[]
  events: PlanEvent[]
  pnl: PlanPnl | null
  limits: { max_budget: number; max_stocks: number; timeframes: EmaTimeframe[] }
  defaults: PlanConfig
  history: PlanSummary[]
}

/** Checks + a plain-words summary + a one-time token to arm the plan. */
export type AutoPilotPreview = Omit<OrderPreview<PlanConfig>, 'action'> & { action: 'ARM' }

// ── family wealth dashboard ──────────────────────────────────────────────────
export type WealthCategory = 'equity' | 'mf' | 'gold' | 'bonds' | 'bank' | 'debt'
export interface WealthItem {
  id: number
  owner: string
  category: WealthCategory
  name: string
  invested: number | null
  value: number
  note: string | null
  updated_at: string | null
}
export interface NewWealthItem { owner: string; category: WealthCategory; name: string; value: number | string; invested?: number | string | null; note?: string }
export type WealthTotals = Record<WealthCategory, number> & { total: number; invested: number }
export interface WealthUpstoxRow { name: string; detail: string | null; qty: number | null; value: number; invested: number }
export interface WealthUpstoxPart { ok: boolean; error: string | null; count: number; value: number; invested: number; items: WealthUpstoxRow[] }
export interface WealthUpstox {
  ok: boolean
  error: string | null
  value: number
  invested: number
  count: number
  /** equity = demat shares, gold = sovereign gold bonds / gold ETFs, mf = mutual funds */
  parts: Partial<Record<WealthCategory, WealthUpstoxPart>>
}
export interface Wealth {
  people: string[]
  /** whose equity includes the live Upstox demat holdings (null = nobody) */
  upstox_owner: string | null
  categories: Record<WealthCategory, string>
  /** types that come live from Upstox for its owner */
  upstox_categories: WealthCategory[]
  items: WealthItem[]
  upstox: WealthUpstox | null
  by_person: Record<string, WealthTotals>
  overall: WealthTotals
}
export interface WealthSettings { people?: string[]; upstox_owner?: string | null }

// ── crypto futures on Mudrex (9/21 EMA + 200 EMA, 24/7) ─────────────────────
export interface CryptoConfig {
  symbols: string[]; timeframe: string; trade_currency: string; leverage: number; margin_type: string
  risk_per_trade_pct: number; dry_run: boolean; max_margin_inr: number
  ema_fast: number; ema_slow: number; ema_trend: number; atr_period: number; atr_stop_mult: number
  fee_round_trip_pct: number; slippage_pct: number; usdt_inr: number
  /** futures = long and short with leverage; spot = coin-style, LONG only at 1x */
  style?: 'futures' | 'spot'
  /** most positions the bot holds at once, however many coins it watches */
  max_open_positions?: number
  strategy?: CryptoStrategy
  max_daily_loss_pct?: number; cooldown_losses?: number; cooldown_candles?: number; min_volume_ratio?: number; break_even_r?: number
  /** trailing stop: gap behind the best price = this × the starting stop distance (0 = off) */
  trail_mult?: number
  channel_entry?: number; channel_exit?: number; adx_min?: number
  st_period?: number; st_mult?: number
  mom_lookback?: number; mom_enter_pct?: number
  caps?: { max_leverage: number; max_margin_inr: number }; timeframes?: string[]
  strategies?: Record<CryptoStrategy, { label: string; short: string; about: string }>
}
export type CryptoStrategy = 'donchian' | 'supertrend' | 'momentum' | 'ema'
export type CryptoForm = Pick<CryptoConfig, 'symbols' | 'timeframe' | 'leverage' | 'risk_per_trade_pct' | 'dry_run' | 'max_margin_inr' | 'style' | 'max_open_positions' | 'strategy' | 'channel_entry' | 'channel_exit' | 'adx_min' | 'st_period' | 'st_mult' | 'mom_lookback' | 'mom_enter_pct' | 'trail_mult'>
export interface CryptoSignal {
  candle_time: string; close: number; ema_fast: number | null; ema_slow: number | null; ema_trend: number | null; atr: number | null
  cross_up: boolean; cross_down: boolean; entry: 'LONG' | 'SHORT' | null; trend: 'up' | 'down' | null
}
export interface CryptoEvent { time: string; level: 'info' | 'signal' | 'trade' | 'warn' | 'error'; symbol: string | null; message: string; data?: Record<string, unknown> }
export interface CryptoPosition {
  id?: string; position_id?: string; symbol: string; order_type: 'LONG' | 'SHORT'; quantity: string; entry_price: string
  leverage?: string; stoploss?: { price?: string } | null; unrealized_pnl?: string; created_at?: string
  exit_price?: string; closed_at?: string; reason?: string; pnl?: number
}
export interface CryptoBotInfo { id: CryptoStrategy; label: string; running: boolean; mode: 'dry_run' | 'live' | null; symbols: string[]; timeframe: string | null; started_at: string | null }
export interface CryptoStatus {
  /** the bot this status is about (one bot per strategy, all can run at once) */
  selected: CryptoStrategy
  bots: CryptoBotInfo[]
  connection: { connected: boolean; source: 'env' | 'app' | null; hint: string | null; saved_at: string | null }
  app_mode: TradingMode
  defaults: CryptoConfig
  config: CryptoConfig
  bot: { running: boolean | null; mode: 'dry_run' | 'live' | null; started_at: string | null; stopped_at: string | null; last_tick: string | null; next_tick: string | null }
  signals: Record<string, CryptoSignal>
  events: CryptoEvent[]
  paper: { balance: number; start_balance: number; positions: Record<string, CryptoPosition>; closed: CryptoPosition[] } | null
  account: { ok?: boolean; currency?: string; balance?: number; positions?: CryptoPosition[]; error?: string; spot?: { total?: number; withdrawable?: number; error?: string } } | null
  runner: { alive: boolean }
}
/** GET /crypto/connection — the header / Settings view of the Mudrex login (the secret itself is never sent back). */
export interface MudrexConnection {
  connected: boolean; source: 'env' | 'app' | null; hint: string | null; saved_at: string | null
  ok?: boolean; error?: string | null; balance?: number | null; open_positions?: number; checked_at?: string
  /** INR Spot wallet: deposits land here; `withdrawable` can be moved to Futures */
  spot?: { total?: number; withdrawable?: number; error?: string } | null
  transfer?: { id?: string; amount: number; direction: 'to_futures' | 'to_spot' }
  bot: { running: boolean; mode: 'dry_run' | 'live' | null }
  /** latest trade / error events of the crypto bot (newest first) */
  alerts?: CryptoEvent[]
}
export interface CryptoCheck { check: string; ok: boolean; blocking: boolean; detail: string }
export interface CryptoPreview {
  mode: 'dry_run' | 'live'; plan: CryptoConfig; checks: CryptoCheck[]; blocked_by: string[]; steps: string[]
  balance: number | null; confirm_token?: string; expires_in?: number
}
export interface CryptoMetrics {
  net_return_pct: number; win_rate_pct: number; profit_factor: number | null; max_drawdown_pct: number; total_trades: number
  longs: number; shorts: number; stop_losses: number; trailing_stops?: number; fees_pct_of_capital: number
}
export interface CryptoTrade {
  side: 'LONG' | 'SHORT'; entry_time: string; entry: number; qty: number; stop: number
  exit_time: string | null; exit: number | null; reason: string; pnl: number; fees: number; pnl_pct: number
}
export interface CryptoBacktest {
  config: CryptoConfig; days: number; notes?: string[]
  symbols: Record<string, { metrics: CryptoMetrics; from: string; to: string; bars: number; trades: CryptoTrade[]; curve: { time: string; value: number }[] }>
}

// ---------------------------------------------------------------- 52-week weekly automated plan
export interface WeeklyPlanConfig { budget: number; per_stock: number; max_stocks: number; max_loss: number }
export interface WeeklyPlanEvent { time: string; level: 'info' | 'trade' | 'error'; message: string; symbol?: string | null }
export interface WeeklyPlan {
  id: number; mode: 'live' | 'paper'; config: WeeklyPlanConfig; status: 'active' | 'paused' | 'stopped'
  armed_at: string; last_scan_week: string | null; position_ids: number[]
}
export interface WeeklyPlanStatus {
  mode: 'live' | 'paper'; plan: WeeklyPlan | null; events?: WeeklyPlanEvent[]
  money?: { open: number; invested: number; realised: number; open_symbols: string[] }
  positions?: ToolPosition[]
}
export interface WeeklyPlanPreview {
  mode: 'live' | 'paper'; plan: WeeklyPlanConfig; summary: string[]
  checks: { check: string; ok: boolean; blocking: boolean; detail: string }[]
  blocked_by: string[]; confirm_token?: string
}

// ---------------------------------------------------------------- crypto by hand (paper / live)
export interface CryptoManualPosition {
  id: string | number; symbol: string; side: 'LONG' | 'SHORT'; quantity: number; entry_price: number
  ltp: number | null; pnl: number | null; leverage?: string | number | null; stop_loss?: string | null; opened_at?: string | null
}
export interface CryptoManualStatus {
  mode: 'live' | 'paper'; balance: number; positions: CryptoManualPosition[]
  closed: CryptoPosition[]
}
export interface CryptoManualPreview {
  kind: 'crypto_manual_open' | 'crypto_manual_close'; mode: 'live' | 'paper'; action: string; symbol: string
  plan: { side?: string; quantity?: string | number; price?: number; leverage?: number; margin?: number; stop_loss?: string | null
    stop_loss_pct?: number; trail_pct?: number; max_loss_inr?: number; entry_price?: number; ltp?: number | null; pnl?: number | null }
  checks: { check: string; ok: boolean; blocking: boolean; detail: string }[]; blocked_by: string[]; confirm_token?: string
}
export interface CoinCheck {
  valid: string[]; max: number
  renamed: { coin: string; as: string }[]
  skipped: { coin: string; reason: string }[]
}

/** POST /api/ema/scan: one row per stock of a list (nothing is ordered or saved). */
export interface EmaScanRow {
  key: string; symbol: string; error?: string
  action?: string; trend?: 'bullish' | 'bearish'; fresh_cross?: boolean; gap_pct?: number; last_price?: number; bar_time?: string
  trades?: number; wins?: number; losses?: number; win_rate_pct?: number | null; net_pnl?: number; return_pct?: number
  max_drawdown_pct?: number; profit_factor?: number | null; benchmark_return_pct?: number
}
export interface EmaScanResult {
  kind: 'signal' | 'backtest'; settings: EmaSettings; rows: EmaScanRow[]; failed: number
  totals?: { stocks: number; trades: number; net_pnl: number; profitable: number }
}
export interface EmaScanRequest { kind: 'signal' | 'backtest'; settings: EmaSettingsForm | EmaSignalRequest; stocks: { key: string; symbol: string }[] }

/** A backtest's settings + stocks + headline results, saved to use later in the Autopilot. */
export interface SavedEmaConfig {
  id: string; name: string; saved_at: string
  settings: EmaSettings
  stocks: { key: string; symbol: string }[]
  results: { net_pnl?: number; return_pct?: number; win_rate_pct?: number | null; trades?: number; profit_factor?: number | null
    max_drawdown_pct?: number; benchmark_return_pct?: number; stocks?: number; profitable?: number; from?: string; to?: string; run_at?: string }
}
export interface SaveEmaConfigRequest { name: string; settings: EmaSettings | EmaSettingsForm; stocks: { key: string; symbol: string }[]; results: SavedEmaConfig['results'] }

// ─────────────────────────────────────────────────────────────── crypto DCA  (/api/crypto/dca): a tracked plan, nothing is sent to Mudrex
export interface DcaConfig { enabled: boolean; symbols: string[]; amount_inr: number; frequency: 'daily' | 'weekly'; weekday: number; hour: number; max_total_inr: number }
export interface DcaHolding { symbol: string; qty: number; invested: number; buys: number; avg_cost: number | null; price: number | null; value: number | null; pnl: number | null; pnl_pct: number | null }
export interface DcaBuy { time: string; symbol: string; inr: number; price: number; qty: number }
export interface DcaStatus {
  config: DcaConfig; weekdays: string[]; next_due: string | null; last_run: string | null; buys: DcaBuy[]
  holdings: { rows: DcaHolding[]; invested: number; value: number | null; pnl: number | null }; made?: string[]
}
export interface DcaBacktest {
  days: number; amount_inr: number; frequency: string
  symbols: Record<string, { buys: number; invested: number; value: number; pnl: number; pnl_pct: number; lump_sum_pct: number; worst_pct: number; from: string | null }>
}

// ── US stocks (Upstox) ──────────────────────────────────────────────────────
export type UsSystemId = 'us_52w' | 'us_dual' | 'us_orb' | 'us_rsi2'
export interface UsSummary { positions: number; value_usd: number; pnl_usd: number }
export interface UsSystem {
  id: UsSystemId | string
  label: string
  about: string
  kind: 'swing' | 'rotation' | 'intraday' | 'meanrev'
  defaults: Record<string, unknown>
  config: Record<string, unknown>
  running: boolean
  mode: 'paper' | 'live' | null
  started_at: string | null
  last_run: string | null
  next_run: string | null
  summary: UsSummary
}
export interface UsHolding { symbol: string; qty: number; avg: number; last: number | null; value: number | null; pnl: number | null }
export interface UsOverview {
  app_mode: 'paper' | 'live'
  connection: { upstox: boolean; us_activated: boolean | null; data: { ok: boolean; last_error: string | null; last_ok: string | null } }
  market: { open: boolean; holiday: boolean | null; checked_at: string }
  systems: UsSystem[]
  paper: { cash: number; equity: number; holdings: UsHolding[] }
  live: { funds: Record<string, unknown> | null; holdings: UsHolding[] | null }
}
export interface UsEvent { time: string; level: 'info' | 'trade' | 'warn' | 'error'; symbol?: string | null; message: string }
export interface UsPosition { symbol: string; qty: number; entry: number; last: number | null; pnl: number | null; opened_at: string | null; stop?: number | null; target?: number | null }
export interface UsOrder { time: string; symbol: string; side: 'BUY' | 'SELL'; qty: number; price: number | null; status: string; mode: 'paper' | 'live' }
export interface UsDetail {
  system: UsSystem
  events: UsEvent[]
  positions: UsPosition[]
  orders: UsOrder[]
  watch: Record<string, unknown>[]
  last_decision: Record<string, unknown> | null
}
export interface UsScan {
  as_of: string
  buys: { symbol: string; ref_price: number; usd: number; reason: string }[]
  sells: { symbol: string; reason: string }[]
  watch: { symbol: string; dist_pct: number; candidate: boolean }[]
}
export interface UsPreviewRequest { config: Record<string, unknown>; live: boolean; capital_usd: number }
export interface UsPreview {
  mode: 'paper' | 'live'
  checks: { check: string; ok: boolean; blocking: boolean; detail: string }[]
  steps: string[]
  blocked_by: string[]
  confirm_token?: string
  expires_in?: number
}
export interface UsBacktestRequest { system: string; config: Record<string, unknown>; symbols: string[]; years: number; start_cash: number }
export interface UsBacktestResult {
  system: string
  from: string
  to: string
  symbols: string[]
  trades: Record<string, unknown>[]
  equity: { t: string; v: number }[]
  metrics: {
    return_pct: number | null; cagr_pct: number | null; max_drawdown_pct: number | null; trades: number; win_rate_pct: number | null
    profit_factor: number | null; avg_hold_days: number | null; fees_paid: number | null; exposure_pct: number | null
    final_equity: number | null; buy_hold: number | null
  }
  cfg: Record<string, unknown>
}
