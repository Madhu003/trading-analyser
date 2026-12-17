/**
 * Every server call goes through TanStack Query — reads are queries, writes are mutations.
 *
 * Freshness policy (the default is "always fresh"):
 *   FRESH     refetched whenever a page using it mounts, the window regains focus, or the network
 *             comes back — never shows a stale number for long (this is every query unless noted)
 *   LIVE(ms)  FRESH + polled while shown — market data that moves on its own (orders, quotes, signals)
 *   CACHED(ms)  may be served from cache for that long — data where slightly old is fine
 *               (instrument lists, config defaults, daily chart candles)
 *   FOREVER   never refetched — immutable data (an old saved run)
 * Mutations invalidate exactly the queries their change touches (see AFFECTS), so every page
 * showing that data refetches at once.
 */
import { useSyncExternalStore } from 'react'
import { QueryClient, useMutation, useQuery, useQueryClient, type QueryKey } from '@tanstack/react-query'
import { toast } from '@/lib/toast'
import { disablePush, enablePush } from '@/lib/push'
import type { StorageGroup, TradingMode } from '@/constants'
import type { ApiError, SaveEmaConfigRequest, EmaScanRequest, EmaSettings, EmaSettingsForm, EmaSignalRequest, EquityBuyRequest, OptionBuyRequest, PlanConfig, PlanForm, RunResult } from '@/types/api'
import { api } from './client'

const noRetryOnClientError = (count: number, err: ApiError) =>
  !(err?.status != null && err.status >= 400 && err.status < 500) && count < 2

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 0,                 // FRESH: data is considered old as soon as it arrives …
      refetchOnMount: true,         // … so opening a page refetches it,
      refetchOnWindowFocus: true,   // coming back to the tab / app refetches it,
      refetchOnReconnect: true,     // and so does getting the network back
      gcTime: 5 * 60_000,
      retry: noRetryOnClientError,  // 4xx (not connected, not found …) won't fix itself by retrying
    },
    mutations: { retry: 0 },
  },
})

const LIVE = (ms: number) => ({ refetchInterval: ms, refetchIntervalInBackground: false })
const CACHED = (ms: number) => ({ staleTime: ms })
const FOREVER = { staleTime: Infinity, gcTime: Infinity }

export const keys = {
  settings: ['settings'],
  run: (id?: number | null) => ['run', id ?? 'latest'],
  runs: ['runs'],
  storage: ['storage', 'status'],
  usage: ['storage', 'usage'],
  upstox: ['upstox', 'status'],
  quote: (symbol: string) => ['quote', symbol],
  orders: ['orders'],
  broker: (what: string) => ['broker', what],
  tool: ['tool', 'positions'],
  chart: (symbol: string, tf: string) => ['chart', symbol, tf],
  emaOptions: ['ema', 'options'],                // instrument list / timeframes / defaults
  optionPositions: ['ema', 'option-positions'],  // option trades — must not share a key with emaOptions
  emaSignal: (s: EmaSignalRequest | null) => ['ema', 'signal', s],
  emaLatest: ['ema', 'backtest', 'latest'],
  push: ['push'],
  books: (start?: string | null, end?: string | null, mode: TradingMode = 'live') => ['books', mode, start || '', end || ''],
  tracker: ['tracker'],
  trading: ['trading'],
  autopilot: ['autopilot'],
  plan: (id: number | null) => ['autopilot', 'plan', id ?? 0],
  indices: ['market', 'indices'],
  indexMembers: (id: string) => ['market', 'indices', id],
  wealth: ['wealth'],
  crypto: ['crypto'],
  mudrex: (check: boolean) => ['crypto', 'connection', check],
  us: ['us'],
  usSystem: (id: string) => ['us', 'system', id],
} satisfies Record<string, QueryKey | ((...args: never[]) => QueryKey)>

/** What each kind of change makes out of date. */
const AFFECTS: Record<string, QueryKey[]> = {
  order: [keys.tracker, keys.orders, ['broker'], keys.wealth, ['tool'], keys.optionPositions, ['books'], ['reports'], keys.trading, keys.autopilot],
  run: [keys.runs, keys.storage, keys.usage],
  storage: [keys.runs, ['run'], keys.emaLatest, keys.storage, keys.usage],
  books: [['books'], ['reports']],
  push: [keys.push],
  upstox: [keys.upstox, ['broker'], keys.wealth, ['tool'], ['quote'], keys.optionPositions, ['ema', 'signal'], keys.tracker, keys.autopilot],
}

type AffectGroup = keyof typeof AFFECTS

function useInvalidate() {
  const qc = useQueryClient()
  return (...groups: AffectGroup[]) => groups.flatMap((g) => AFFECTS[g]).forEach((queryKey) => qc.invalidateQueries({ queryKey }))
}

// ── app / runs ───────────────────────────────────────────────────────────────
/** config.yaml defaults — only seed the settings form, so a cached copy is fine. */
export const useSettings = () => useQuery({ queryKey: keys.settings, queryFn: api.settings, ...CACHED(10 * 60_000) })
/** The latest run is FRESH (a run made in another tab / device shows up); an older run by id never changes. */
export const useRun = (id?: number | null) => useQuery({
  queryKey: keys.run(id), queryFn: () => (id ? api.runById(id) : api.latest()), ...(id ? FOREVER : {}),
})
export const useRuns = () => useQuery({ queryKey: keys.runs, queryFn: api.runs })
export const useStorage = () => useQuery({ queryKey: keys.storage, queryFn: api.storageStatus })

export function useRunMutation() {
  const qc = useQueryClient()
  const invalidate = useInvalidate()
  return useMutation({
    mutationFn: api.run,
    onSuccess: (result: RunResult) => {
      qc.setQueryData(keys.run(null), result)
      if (result.run_id) qc.setQueryData(keys.run(result.run_id), result)
      qc.removeQueries({ queryKey: ['chart'] })
      invalidate('run')
    },
  })
}

// ── Upstox login ─────────────────────────────────────────────────────────────
/** Polled: the token expires at 3:30 AM and can be connected / revoked from another device. */
export const useUpstoxStatus = () => useQuery({ queryKey: keys.upstox, queryFn: api.upstoxStatus, ...LIVE(60_000) })

/** Get a one-time Upstox login link and go to Upstox's login page. */
export function useUpstoxLogin() {
  return useMutation({
    mutationFn: () => api.upstoxLoginUrl(),
    onSuccess: ({ url }) => window.location.assign(url),
    onError: (e) => toast.error('Can’t start the Upstox login', { description: e.message }),
  })
}

/** Disconnect: revoke today's Upstox token; every broker view becomes "not connected". */
export function useUpstoxLogout() {
  const qc = useQueryClient()
  const invalidate = useInvalidate()
  return useMutation({
    mutationFn: () => api.upstoxLogout(),
    onSuccess: (status) => {
      qc.setQueryData(keys.upstox, status)
      invalidate('upstox')
    },
  })
}

/** After Upstox sends you back logged in: everything that needs the token may now load. */
export function useAfterUpstoxLogin() {
  const qc = useQueryClient()
  return () => qc.invalidateQueries()
}

// ── market data ──────────────────────────────────────────────────────────────
/** Live Upstox LTP for one symbol. */
export const useQuote = (symbol: string) => useQuery({
  queryKey: keys.quote(symbol), queryFn: () => api.quotes([symbol]), enabled: !!symbol, ...LIVE(15_000),
})
/** Daily / weekly candles: they only change once a day, so 5 minutes of cache is fine. */
export const useChart = (symbol: string, tf: string) => useQuery({
  queryKey: keys.chart(symbol, tf), queryFn: () => api.chart(symbol, tf), enabled: !!symbol, ...CACHED(5 * 60_000),
})

// ── broker (read-only views of the Upstox account) ──────────────────────────
export const useBrokerOverview = () => useQuery({ queryKey: keys.broker('overview'), queryFn: api.broker.overview, ...LIVE(60_000) })
export const useBrokerOrders = () => useQuery({ queryKey: keys.broker('orders'), queryFn: api.broker.orders, ...LIVE(30_000) })
export const useBrokerGtt = () => useQuery({ queryKey: keys.broker('gtt'), queryFn: api.broker.gtt, ...LIVE(30_000) })
export const useBrokerHoldings = () => useQuery({ queryKey: keys.broker('holdings'), queryFn: api.broker.holdings, ...LIVE(60_000) })
export const useBrokerPositions = () => useQuery({ queryKey: keys.broker('positions'), queryFn: api.broker.positions, ...LIVE(30_000) })
export const useBrokerTrades = () => useQuery({ queryKey: keys.broker('trades'), queryFn: api.broker.trades, ...LIVE(30_000) })
export const useTally = () => useQuery({ queryKey: keys.broker('tally'), queryFn: api.broker.tally })
export const useOrderLog = () => useQuery({ queryKey: keys.orders, queryFn: api.orders })
/** The 52-week tool's own positions (synced with Upstox on every fetch), with live P&L. */
export const useToolPositions = () => useQuery({ queryKey: keys.tool, queryFn: api.toolPositions, ...LIVE(30_000) })

export function useSyncMutation() {
  const invalidate = useInvalidate()
  return useMutation({ mutationFn: () => api.broker.sync(), onSuccess: () => invalidate('order') })
}

// ── 52-week orders: preview (no side effects) and place (real Upstox order) ──
export const usePreviewOrder = () => useMutation({ mutationFn: api.previewOrder })
export function usePlaceOrder() {
  const invalidate = useInvalidate()
  return useMutation({ mutationFn: api.placeOrder, onSettled: () => invalidate('order') })
}

// ── 9/21 EMA crossover ───────────────────────────────────────────────────────
/** Instrument list + timeframes + defaults: changes rarely, an hour of cache is fine. */
export const useEmaOptions = () => useQuery({ queryKey: keys.emaOptions, queryFn: api.ema.options, ...CACHED(60 * 60_000) })
/** Live signal: polled every minute while shown. */
export const useEmaSignal = (settings: EmaSignalRequest | null, enabled = true) => useQuery({
  queryKey: keys.emaSignal(settings), queryFn: () => api.ema.signal(settings as EmaSignalRequest), enabled: enabled && !!settings, ...LIVE(60_000),
})
/** Signal of every stock in a list; refreshed every 5 minutes while shown (a candle closes at most every 5 minutes). */
export const useEmaScanSignals = (req: EmaScanRequest | null) => useQuery({
  queryKey: ['ema', 'scan', req], queryFn: () => api.ema.scan(req as EmaScanRequest), enabled: !!req, ...LIVE(5 * 60_000),
})
export const useEmaScanBacktest = () => useMutation({ mutationFn: (req: EmaScanRequest) => api.ema.scan(req) })
export const useEmaConfigs = () => useQuery({ queryKey: ['ema', 'configs'], queryFn: api.ema.configs })
export function useEmaConfigActions() {
  const qc = useQueryClient()
  const put = (items: unknown) => qc.setQueryData(['ema', 'configs'], items)
  return {
    save: useMutation({ mutationFn: (b: SaveEmaConfigRequest) => api.ema.saveConfig(b), onSuccess: put }),
    remove: useMutation({ mutationFn: (id: string) => api.ema.deleteConfig(id), onSuccess: put }),
  }
}
export const useEmaLatest = () => useQuery({ queryKey: keys.emaLatest, queryFn: api.ema.latest })
export function useEmaBacktest() {
  const qc = useQueryClient()
  const invalidate = useInvalidate()
  return useMutation({
    mutationFn: (settings: EmaSettings | EmaSettingsForm) => api.ema.backtest(settings),
    onSuccess: (result) => {
      qc.setQueryData(keys.emaLatest, result)
      invalidate('run')
    },
  })
}

// ── EMA options (real orders, always previewed + confirmed) ─────────────────
export const useOptionPositions = () => useQuery({ queryKey: keys.optionPositions, queryFn: api.ema.optionPositions, ...LIVE(20_000) })
/** An option buy (body), an intraday share buy (equity), or an exit of an open position (exitId). */
export interface OptionOrderRequest { body?: OptionBuyRequest; equity?: EquityBuyRequest; exitId?: number }

export function useOptionOrder() {
  const invalidate = useInvalidate()
  return {
    preview: useMutation({
      mutationFn: ({ exitId, body, equity }: OptionOrderRequest) => (exitId ? api.ema.optionExitPreview(exitId)
        : equity ? api.ema.equityPreview(equity) : api.ema.optionPreview(body as OptionBuyRequest)),
    }),
    place: useMutation({ mutationFn: api.ema.optionPlace, onSettled: () => invalidate('order') }),
  }
}

// ── intraday autopilot (day plans) ─────────────────────────────────────────
/** Today's plan, positions, log and P&L: polled while shown (it trades by itself). */
export const useAutoPilot = () => useQuery({ queryKey: keys.autopilot, queryFn: api.autopilot.status, ...LIVE(15_000) })
export function useAutoPilotActions() {
  const qc = useQueryClient()
  const invalidate = useInvalidate()
  const saved = (st: import('@/types/api').AutoPilotStatus) => { qc.setQueryData(keys.autopilot, st); invalidate('order') }
  return {
    preview: useMutation({ mutationFn: (plan: PlanConfig | PlanForm) => api.autopilot.preview(plan) }),
    arm: useMutation({ mutationFn: api.autopilot.arm, onSuccess: saved }),
    pause: useMutation({ mutationFn: ({ id, paused }: { id: number; paused: boolean }) => api.autopilot.pause(id, paused), onSuccess: saved }),
    stop: useMutation({ mutationFn: api.autopilot.stop, onSuccess: saved }),
  }
}

// ── crypto futures bot (Mudrex) ─────────────────────────────────────────────
/** Bot state, signals, log, balance and positions: polled while shown (it trades by itself, 24/7). */
export const useDca = () => useQuery({ queryKey: ['crypto', 'dca'], queryFn: api.crypto.dca.status, ...LIVE(60_000) })
export function useDcaActions() {
  const qc = useQueryClient()
  const done = (d: unknown) => qc.setQueryData(['crypto', 'dca'], d)
  return {
    configure: useMutation({ mutationFn: api.crypto.dca.configure, onSuccess: done }),
    run: useMutation({ mutationFn: api.crypto.dca.run, onSuccess: done }),
    reset: useMutation({ mutationFn: api.crypto.dca.reset, onSuccess: done }),
  }
}
// ── US stocks (Upstox): prices, positions and P&L are always live, never cached offline ──
export const useUs = () => useQuery({ queryKey: keys.us, queryFn: api.us.overview, ...LIVE(30_000) })
export const useUsSystem = (id: string | null | undefined) =>
  useQuery({ queryKey: keys.usSystem(id || ''), queryFn: () => api.us.detail(id as string), enabled: !!id, ...LIVE(30_000) })
export function useUsActions() {
  const qc = useQueryClient()
  const changed = () => { qc.invalidateQueries({ queryKey: keys.us }); qc.invalidateQueries({ queryKey: ['reports'] }) }
  return {
    scan: useMutation({ mutationFn: (id: string) => api.us.scan(id) }),
    preview: useMutation({ mutationFn: ({ id, body }: { id: string; body: import('@/types/api').UsPreviewRequest }) => api.us.preview(id, body) }),
    start: useMutation({ mutationFn: ({ id, token }: { id: string; token: string }) => api.us.start(id, token), onSuccess: changed }),
    stop: useMutation({ mutationFn: ({ id, closeAll }: { id: string; closeAll: boolean }) => api.us.stop(id, closeAll), onSuccess: changed }),
    backtest: useMutation({ mutationFn: api.us.backtest }),
  }
}

// ── crypto: one bot per strategy, side by side. The page shows the one picked here. ──
const BOT_STORE = 'crypto-bot'
let selectedBot = (() => { try { return localStorage.getItem(BOT_STORE) || 'donchian' } catch { return 'donchian' } })()
const botListeners = new Set<() => void>()
export const getSelectedBot = (): string => selectedBot
export function setSelectedBot(id: string): void {
  selectedBot = id
  try { localStorage.setItem(BOT_STORE, id) } catch { /* private mode */ }
  botListeners.forEach((l) => l())
}
export const useSelectedBot = (): string => useSyncExternalStore((cb) => { botListeners.add(cb); return () => { botListeners.delete(cb) } }, () => selectedBot)
export const useCrypto = () => {
  const bot = useSelectedBot()
  return useQuery({ queryKey: [...keys.crypto, 'bot', bot], queryFn: () => api.crypto.status(bot), ...LIVE(30_000) })
}
/** Mudrex login for the header / Settings. check=true also asks Mudrex whether the secret still works (+ balance). */
export const useMudrexConnection = (check = false, enabled = true) => useQuery({
  queryKey: keys.mudrex(check), queryFn: () => api.crypto.connection(check), enabled,
  // the light check also carries the bot's trade alerts: every 15 s while the bot runs, else every 5 min
  ...(check ? CACHED(30_000) : { refetchIntervalInBackground: false,
    refetchInterval: (q: { state: { data?: import('@/types/api').MudrexConnection } }) => (q.state.data?.bot.running ? 15_000 : 5 * 60_000) }),
})
export function useCryptoActions() {
  const qc = useQueryClient()
  const saved = (st: import('@/types/api').CryptoStatus) => { setSelectedBot(st.selected); qc.setQueryData([...keys.crypto, 'bot', st.selected], st); qc.invalidateQueries({ queryKey: keys.crypto }) }
  const connectionChanged = () => qc.invalidateQueries({ queryKey: ['crypto'] })
  return {
    connect: useMutation({ mutationFn: api.crypto.connect, onSuccess: connectionChanged }),
    disconnect: useMutation({ mutationFn: api.crypto.disconnect, onSuccess: connectionChanged }),
    transfer: useMutation({ mutationFn: ({ amount, direction }: { amount: number; direction: 'to_futures' | 'to_spot' }) => api.crypto.transfer(amount, direction), onSuccess: connectionChanged }),
    preview: useMutation({ mutationFn: api.crypto.preview }),
    start: useMutation({ mutationFn: api.crypto.start, onSuccess: saved }),
    stop: useMutation({ mutationFn: (closeAll: boolean) => api.crypto.stop(closeAll, getSelectedBot()), onSuccess: saved }),
    backtest: useMutation({ mutationFn: api.crypto.backtest }),
  }
}

// ── index stock lists: change a few times a year, an hour of cache is fine ──
export const useIndexCatalogue = () => useQuery({ queryKey: keys.indices, queryFn: api.market.indices, ...CACHED(60 * 60_000) })
export const useIndexMembers = (id: string | null) => useQuery({
  queryKey: keys.indexMembers(id || ''), queryFn: () => api.market.members(id as string), enabled: !!id, ...CACHED(60 * 60_000),
})

// ── order tracker, books, storage ────────────────────────────────────────────
/** Every order placed from the app with its stage (reads the database; Sync asks Upstox). */
/** Orders placed from the app and where each is now: every 10 s while one is still working, else 30 s. */
export const useTracker = () => useQuery({
  queryKey: keys.tracker, queryFn: api.tracker, refetchIntervalInBackground: false,
  refetchInterval: (q) => ((q.state.data?.counts.active || 0) > 0 ? 10_000 : 30_000),
})
export const useBooks = (start?: string | null, end?: string | null, mode: TradingMode = 'live') =>
  useQuery({ queryKey: keys.books(start, end, mode), queryFn: () => api.books.list(start, end, mode) })
export const useReports = (start?: string | null, end?: string | null, mode: TradingMode = 'live') =>
  useQuery({ queryKey: ['reports', mode, start || '', end || ''], queryFn: () => api.reports(start, end, mode) })
export function useBookEntry() {
  const invalidate = useInvalidate()
  return {
    add: useMutation({ mutationFn: api.books.add, onSuccess: () => invalidate('books') }),
    remove: useMutation({ mutationFn: api.books.remove, onSuccess: () => invalidate('books') }),
  }
}

// ── family wealth: entries change only when you edit them; the Upstox part moves with prices ──
export const useWealth = () => useQuery({ queryKey: keys.wealth, queryFn: api.wealth.get, ...LIVE(5 * 60_000) })
export function useWealthActions() {
  const qc = useQueryClient()
  // writes answer without the Upstox part: refetch the whole dashboard (the mutation waits for it, so totals never flicker)
  const done = () => qc.invalidateQueries({ queryKey: keys.wealth })
  return {
    add: useMutation({ mutationFn: api.wealth.add, onSuccess: done }),
    update: useMutation({ mutationFn: api.wealth.update, onSuccess: done }),
    remove: useMutation({ mutationFn: api.wealth.remove, onSuccess: done }),
    settings: useMutation({ mutationFn: api.wealth.settings, onSuccess: done }),
  }
}

export const useStorageUsage = () => useQuery({ queryKey: keys.usage, queryFn: api.storage.usage })
export function useStorageActions() {
  const qc = useQueryClient()
  const invalidate = useInvalidate()
  const done = (res: import('@/types/api').StorageResult) => {
    qc.setQueryData(keys.usage, res)
    invalidate('storage')
  }
  return {
    clear: useMutation({ mutationFn: ({ what, keepLatest }: { what: StorageGroup; keepLatest?: boolean }) => api.storage.clear(what, keepLatest), onSuccess: done }),
    deleteRun: useMutation({ mutationFn: api.storage.deleteRun, onSuccess: done }),
  }
}

// ── push notifications ───────────────────────────────────────────────────────
export const usePushInfo = () => useQuery({ queryKey: keys.push, queryFn: api.push.info })
export function usePushActions() {
  const qc = useQueryClient()
  const invalidate = useInvalidate()
  const saved = (info: import('@/types/api').PushInfo | null) => { if (info?.devices) qc.setQueryData(keys.push, info); invalidate('push') }
  return {
    enable: useMutation({ mutationFn: (publicKey: string | null | undefined) => enablePush(publicKey), onSuccess: saved }),
    disable: useMutation({ mutationFn: () => disablePush(), onSuccess: saved }),
    test: useMutation({ mutationFn: () => api.push.test(), onSuccess: () => invalidate('push') }),
    remindNow: useMutation({ mutationFn: () => api.push.remindNow(), onSuccess: () => invalidate('push') }),
  }
}

// ── trading mode: live (real orders) / paper (virtual money) ────────────────
export const useTradingState = () => useQuery({ queryKey: keys.trading, queryFn: api.trading.state, ...LIVE(60_000) })
export function useTradingActions() {
  const qc = useQueryClient()
  // switching mode changes what every order / position / books view shows: refetch everything
  const everything = (state: import('@/types/api').TradingState) => { qc.setQueryData(keys.trading, state); qc.invalidateQueries() }
  return {
    setMode: useMutation({ mutationFn: (mode: TradingMode) => api.trading.setMode(mode), onSuccess: everything }),
    resetPaper: useMutation({ mutationFn: (cash: number) => api.trading.resetPaper(cash), onSuccess: everything }),
  }
}
