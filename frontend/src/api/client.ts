/**
 * The backend API, one typed function per endpoint (shapes in src/types/api.ts).
 * Components never call these directly — they use the TanStack Query hooks in ./queries.ts.
 */
import { idToken } from '@/lib/firebase'
import type { StorageGroup, TradingMode } from '@/constants'
import type { CoinCheck, CryptoManualPreview, CryptoManualStatus, WeeklyPlanConfig, WeeklyPlanPreview, WeeklyPlanStatus,
  ApiError, Books, Reports, DcaBacktest, DcaConfig, DcaStatus, NewWealthItem, Wealth, WealthSettings, BreakoutOverrides, BreakoutSettings, BrokerOrder, BrokerOverview, EmaBacktestResult, EmaOptions, EmaScanRequest, EmaScanResult, SavedEmaConfig, SaveEmaConfigRequest,
  EmaSettings, EmaSettingsForm, EmaSignal, EmaSignalRequest, GttOrder, Holding, LoginUrl, Me, NewBookEntry,
  OptionBuyRequest, OptionOrderPreview, AutoPilotPreview, AutoPilotStatus, EquityBuyRequest, IndexCatalogue, IndexMembers, PlanConfig, PlanForm, PlanEvent, OptionPosition, OptionPositions, OrderLog, OrderPreview, OrderPreviewRequest, PlacedOrder,
  Position, PushInfo, PushSendResult, Quotes, RunListItem, RunResult, StockChart, StorageResult, StorageStatus,
  StorageUsage, SyncResult, UsBacktestRequest, UsBacktestResult, UsDetail, UsOverview, UsPreview, UsPreviewRequest, UsScan, CryptoBacktest, CryptoForm, CryptoPreview, CryptoStatus, MudrexConnection, Tally, Tracker, Trade, TradingState, ToolPositions, UpstoxStatus,
} from '@/types/api'

/** VITE_API_BASE lets a deployed frontend call a backend on another origin (default: same origin /api). */
const API_BASE: string = import.meta.env.VITE_API_BASE || '/api'

/** Fired when the backend says the app sign-in is missing / expired / not allowed (AuthProvider listens). */
export const AUTH_REQUIRED_EVENT = 'auth-required'
export interface AuthRequiredDetail { status: number; message?: string }

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = await idToken()
  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
  })
  const body = await res.json().catch(() => ({}))
  if (!res.ok) {
    if (body.auth_required) {
      window.dispatchEvent(new CustomEvent<AuthRequiredDetail>(AUTH_REQUIRED_EVENT, { detail: { status: res.status, message: body.detail } }))
    }
    const detail = typeof body.detail === 'string' ? body.detail
      : Array.isArray(body.detail) ? body.detail.map((d: { msg?: string }) => d.msg).join('; ') : ''
    const err = new Error(detail || `HTTP ${res.status}`) as ApiError
    err.status = res.status
    throw err
  }
  return body as T
}

const get = <T>(path: string) => request<T>(path)
const post = <T>(path: string, data: unknown = {}) => request<T>(path, { method: 'POST', body: JSON.stringify(data) })
const del = <T>(path: string) => request<T>(path, { method: 'DELETE' })
const put = <T>(path: string, data: unknown = {}) => request<T>(path, { method: 'PUT', body: JSON.stringify(data) })
const qs = (params: Record<string, string | null | undefined>) =>
  new URLSearchParams(Object.entries(params).filter((e): e is [string, string] => !!e[1])).toString()

export const api = {
  // system
  me: () => get<Me>('/me'),
  settings: () => get<BreakoutSettings>('/settings'),
  storageStatus: () => get<StorageStatus>('/storage/status'),

  // 52-week runs
  latest: () => get<RunResult>('/results/latest'),
  runById: (id: number) => get<RunResult>(`/results/${id}`),
  runs: () => get<RunListItem[]>('/runs'),
  run: (overrides: BreakoutOverrides) => post<RunResult>('/run', { overrides }),
  chart: (symbol: string, tf: string) => get<StockChart>(`/chart/${encodeURIComponent(symbol)}?tf=${tf}`),

  // Upstox login + market data
  upstoxStatus: () => get<UpstoxStatus>('/upstox/status'),
  upstoxLoginUrl: () => get<LoginUrl>('/upstox/login-url'),
  upstoxLogout: () => post<UpstoxStatus>('/upstox/logout'),
  quotes: (symbols: string[]) => get<Quotes>(`/quotes?symbols=${encodeURIComponent(symbols.join(','))}`),

  // 52-week orders (preview -> confirm -> place)
  orders: () => get<OrderLog>('/orders'),
  previewOrder: (order: OrderPreviewRequest) => post<OrderPreview>('/orders/preview', order),
  placeOrder: (confirmToken: string) => post<PlacedOrder>('/orders/place', { confirm_token: confirmToken }),
  toolPositions: () => get<ToolPositions>('/tool/positions'),

  // Upstox account (read-only)
  broker: {
    overview: () => get<BrokerOverview>('/broker/overview'),
    orders: () => get<BrokerOrder[]>('/broker/orders'),
    gtt: () => get<GttOrder[]>('/broker/gtt'),
    holdings: () => get<Holding[]>('/broker/holdings'),
    positions: () => get<Position[]>('/broker/positions'),
    trades: () => get<Trade[]>('/broker/trades'),
    sync: () => post<SyncResult>('/broker/sync'),
    tally: () => get<Tally>('/broker/tally'),
  },

  // 9/21 EMA
  ema: {
    options: () => get<EmaOptions>('/ema/options'),
    signal: (settings: EmaSignalRequest) => post<EmaSignal>('/ema/signal', settings),
    backtest: (settings: EmaSettings | EmaSettingsForm) => post<EmaBacktestResult>('/ema/backtest', settings),
    cancelBacktest: () => post<{ cancelled: boolean }>('/ema/backtest/cancel'),
    configs: () => get<SavedEmaConfig[]>('/ema/configs'),
    saveConfig: (body: SaveEmaConfigRequest) => post<SavedEmaConfig[]>('/ema/configs', body),
    deleteConfig: (id: string) => del<SavedEmaConfig[]>(`/ema/configs/${id}`),
    scan: (body: EmaScanRequest) => post<EmaScanResult>('/ema/scan', body),
    latest: () => get<EmaBacktestResult>('/ema/backtest/latest'),
    optionPositions: () => get<OptionPositions>('/ema/options/positions'),
    optionPreview: (body: OptionBuyRequest) => post<OptionOrderPreview>('/ema/options/preview', body),
    optionExitPreview: (positionId: number) => post<OptionOrderPreview>(`/ema/options/${positionId}/exit/preview`),
    optionPlace: (confirmToken: string) => post<PlacedOrder>('/ema/options/place', { confirm_token: confirmToken }),
    equityPreview: (body: EquityBuyRequest) => post<OptionOrderPreview>('/ema/equity/preview', body),
  },

  // US stocks via Upstox (paper by default)
  us: {
    overview: () => get<UsOverview>('/us'),
    detail: (id: string) => get<UsDetail>(`/us/${id}`),
    scan: (id: string) => post<UsScan>(`/us/${id}/scan`),
    preview: (id: string, body: UsPreviewRequest) => post<UsPreview>(`/us/${id}/preview`, body),
    start: (id: string, confirmToken: string) => post<UsDetail>(`/us/${id}/start`, { confirm_token: confirmToken }),
    stop: (id: string, closeAll: boolean) => post<UsDetail>(`/us/${id}/stop`, { close_all: closeAll }),
    backtest: (body: UsBacktestRequest) => post<UsBacktestResult>('/us/backtest', body),
  },

  // crypto futures on Mudrex (24/7 bot)
  crypto: {
    status: (bot?: string) => get<CryptoStatus>(`/crypto${bot ? `?bot=${bot}` : ''}`),
    connection: (check = false) => get<MudrexConnection>(`/crypto/connection${check ? '?check=true' : ''}`),
    connect: (apiSecret: string) => post<MudrexConnection>('/crypto/connect', { api_secret: apiSecret }),
    disconnect: () => del<MudrexConnection>('/crypto/connect'),
    checkCoins: (text: string) => post<CoinCheck>('/crypto/coins/check', { text }),
    manual: {
      positions: () => get<CryptoManualStatus>('/crypto/manual'),
      preview: (body: { symbol: string; side: 'LONG' | 'SHORT'; margin: number; leverage: number; stop_loss_pct: number; trail_pct?: number | null }) =>
        post<CryptoManualPreview>('/crypto/manual/preview', body),
      place: (confirmToken: string) => post<CryptoManualStatus>('/crypto/manual/place', { confirm_token: confirmToken }),
      closePreview: (symbol: string) => post<CryptoManualPreview>('/crypto/manual/close/preview', { symbol }),
      close: (confirmToken: string) => post<CryptoManualStatus>('/crypto/manual/close', { confirm_token: confirmToken }),
      resetPaper: () => post<CryptoManualStatus>('/crypto/manual/paper/reset'),
    },
    dca: {
      status: () => get<DcaStatus>('/crypto/dca'),
      configure: (body: Partial<DcaConfig>) => post<DcaStatus>('/crypto/dca/config', body),
      run: () => post<DcaStatus>('/crypto/dca/run'),
      reset: () => post<DcaStatus>('/crypto/dca/reset'),
      backtest: (body: Partial<DcaConfig> & { days: number }) => post<DcaBacktest>('/crypto/dca/backtest', body),
    },
    transfer: (amount: number, direction: 'to_futures' | 'to_spot') => post<MudrexConnection>('/crypto/transfer', { amount, direction }),
    backtest: (form: Partial<CryptoForm> & { days: number }) => post<CryptoBacktest>('/crypto/backtest', form),
    preview: (form: CryptoForm) => post<CryptoPreview>('/crypto/bot/preview', form),
    start: (confirmToken: string) => post<CryptoStatus>('/crypto/bot/start', { confirm_token: confirmToken }),
    stop: (closeAll: boolean, bot?: string) => post<CryptoStatus>('/crypto/bot/stop', { close_all: closeAll, bot }),
  },

  // intraday autopilot (day plans)
  autopilot: {
    status: () => get<AutoPilotStatus>('/autopilot'),
    preview: (plan: PlanConfig | PlanForm) => post<AutoPilotPreview>('/autopilot/preview', plan),
    arm: (confirmToken: string) => post<AutoPilotStatus>('/autopilot/arm', { confirm_token: confirmToken }),
    pause: (planId: number, paused: boolean) => post<AutoPilotStatus>(`/autopilot/${planId}/pause`, { paused }),
    stop: (planId: number) => post<AutoPilotStatus>(`/autopilot/${planId}/stop`),
    plan: (planId: number) => get<{ events: PlanEvent[]; positions: OptionPosition[] }>(`/autopilot/${planId}`),
  },

  // 52-week breakout: weekly automated plan
  weeklyPlan: {
    status: () => get<WeeklyPlanStatus>('/weekly-plan'),
    preview: (cfg: WeeklyPlanConfig) => post<WeeklyPlanPreview>('/weekly-plan/preview', cfg),
    arm: (confirmToken: string) => post<WeeklyPlanStatus>('/weekly-plan/arm', { confirm_token: confirmToken }),
    pause: (paused: boolean) => post<WeeklyPlanStatus>('/weekly-plan/pause', { paused }),
    stop: (sellAll: boolean) => post<WeeklyPlanStatus>('/weekly-plan/stop', { sell_all: sellAll }),
  },

  // index stock lists (NSE Indices)
  market: {
    indices: () => get<IndexCatalogue>('/market/indices'),
    members: (indexId: string) => get<IndexMembers>(`/market/indices/${indexId}`),
  },

  // order tracker, books, storage
  tracker: () => get<Tracker>('/tracker'),
  reports: (start?: string | null, end?: string | null, mode: TradingMode = 'live') => get<Reports>(`/reports?${qs({ start, end, mode })}`),
  books: {
    list: (start?: string | null, end?: string | null, mode: TradingMode = 'live') => get<Books>(`/books?${qs({ start, end, mode })}`),
    add: (entry: NewBookEntry) => post<Books>('/books', entry),
    remove: (entryId: number) => del<Books>(`/books/${entryId}`),
  },
  wealth: {
    get: () => get<Wealth>('/wealth'),
    add: (item: NewWealthItem) => post<Wealth>('/wealth/items', item),
    update: ({ id, ...item }: NewWealthItem & { id: number }) => put<Wealth>(`/wealth/items/${id}`, item),
    remove: (id: number) => del<Wealth>(`/wealth/items/${id}`),
    settings: (body: WealthSettings) => put<Wealth>('/wealth/settings', body),
  },
  storage: {
    usage: () => get<StorageUsage>('/storage/usage'),
    clear: (what: StorageGroup, keepLatest = false) => post<StorageResult>('/storage/clear', { what, keep_latest: keepLatest }),
    deleteRun: (runId: number) => del<StorageResult>(`/runs/${runId}`),
  },

  // trading mode (live / paper)
  trading: {
    state: () => get<TradingState>('/trading'),
    setMode: (mode: TradingMode) => post<TradingState>('/trading/mode', { mode }),
    resetPaper: (startingCash: number) => post<TradingState>('/trading/paper/reset', { starting_cash: startingCash }),
  },

  // push notifications
  push: {
    info: () => get<PushInfo>('/push'),
    subscribe: (subscription: PushSubscriptionJSON) => post<PushInfo>('/push/subscribe', subscription),
    unsubscribe: (endpoint: string) => post<PushInfo>('/push/unsubscribe', { endpoint }),
    test: () => post<PushSendResult>('/push/test'),
    remindNow: () => post<PushSendResult>('/push/remind-now'),
  },
}

export type Api = typeof api
