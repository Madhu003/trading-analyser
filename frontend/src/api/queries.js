/**
 * Every server call goes through TanStack Query: cached, deduplicated, with loading / error
 * state, and mutations that invalidate whatever they change.
 */
import { QueryClient, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from './client'

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: { staleTime: 30_000, retry: 1, refetchOnWindowFocus: false },
    mutations: { retry: 0 },
  },
})

export const keys = {
  settings: ['settings'],
  run: (id) => ['run', id ?? 'latest'],
  runs: ['runs'],
  storage: ['storage'],
  upstox: ['upstox', 'status'],
  orders: ['orders'],
  broker: (what) => ['broker', what],
  tool: ['tool', 'positions'],
  chart: (symbol, tf) => ['chart', symbol, tf],
}

// ── app / runs ───────────────────────────────────────────────────────────────
export const useSettings = () => useQuery({ queryKey: keys.settings, queryFn: api.settings, staleTime: Infinity })
export const useRun = (id) => useQuery({
  queryKey: keys.run(id), queryFn: () => (id ? api.runById(id) : api.latest()), retry: false, staleTime: Infinity,
})
export const useRuns = () => useQuery({ queryKey: keys.runs, queryFn: api.runs })
export const useStorage = () => useQuery({ queryKey: keys.storage, queryFn: api.storageStatus })
export const useUpstoxStatus = () => useQuery({ queryKey: keys.upstox, queryFn: api.upstoxStatus, staleTime: 5 * 60_000 })
/** Disconnect: revoke today's Upstox token; every broker view becomes "not connected". */
export function useUpstoxLogout() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.upstoxLogout,
    onSuccess: (status) => {
      qc.setQueryData(keys.upstox, status)
      qc.removeQueries({ queryKey: ['broker'] })
      qc.removeQueries({ queryKey: ['tool'] })
    },
  })
}
/** Live Upstox LTP for one symbol (refreshes every 15 s while shown). */
export const useQuote = (symbol) => useQuery({
  queryKey: ['quote', symbol], queryFn: () => api.quotes([symbol]), enabled: !!symbol,
  refetchInterval: 15_000, retry: false, staleTime: 10_000,
})
export const useChart = (symbol, tf) => useQuery({
  queryKey: keys.chart(symbol, tf), queryFn: () => api.chart(symbol, tf), enabled: !!symbol, staleTime: 5 * 60_000,
})

export function useRunMutation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (overrides) => api.run(overrides),
    onSuccess: (result) => {
      qc.setQueryData(keys.run(null), result)
      if (result.run_id) qc.setQueryData(keys.run(result.run_id), result)
      qc.invalidateQueries({ queryKey: keys.runs })
      qc.invalidateQueries({ queryKey: keys.storage })
      qc.removeQueries({ queryKey: ['chart'] })
    },
  })
}

// ── broker (read-only views of the Upstox account) ──────────────────────────
const live = { refetchInterval: 30_000 } // order book / GTTs move during market hours
export const useBrokerOverview = () => useQuery({ queryKey: keys.broker('overview'), queryFn: api.broker.overview })
export const useBrokerOrders = () => useQuery({ queryKey: keys.broker('orders'), queryFn: api.broker.orders, ...live })
export const useBrokerGtt = () => useQuery({ queryKey: keys.broker('gtt'), queryFn: api.broker.gtt, ...live })
export const useBrokerHoldings = () => useQuery({ queryKey: keys.broker('holdings'), queryFn: api.broker.holdings })
export const useBrokerPositions = () => useQuery({ queryKey: keys.broker('positions'), queryFn: api.broker.positions, ...live })
export const useBrokerTrades = () => useQuery({ queryKey: keys.broker('trades'), queryFn: api.broker.trades, ...live })
export const useTally = () => useQuery({ queryKey: keys.broker('tally'), queryFn: api.broker.tally, staleTime: 0 })
export const useOrderLog = () => useQuery({ queryKey: keys.orders, queryFn: api.orders })
/** The tool's own positions (synced with Upstox on every fetch), with live P&L. */
export const useToolPositions = () => useQuery({ queryKey: keys.tool, queryFn: api.toolPositions, ...live })

export function useSyncMutation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.broker.sync,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: keys.orders })
      qc.invalidateQueries({ queryKey: ['broker'] })
      qc.invalidateQueries({ queryKey: ['tool'] })
    },
  })
}

// ── orders: preview (no side effects) and place (real Upstox order) ──────────
export const usePreviewOrder = () => useMutation({ mutationFn: api.previewOrder })

export function usePlaceOrder() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.placeOrder,
    onSettled: () => {
      qc.invalidateQueries({ queryKey: keys.orders })
      qc.invalidateQueries({ queryKey: ['broker'] })
      qc.invalidateQueries({ queryKey: ['tool'] })
    },
  })
}
