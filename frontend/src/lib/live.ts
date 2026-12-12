/**
 * Real-time Upstox prices and order updates (GET /api/live, Server-Sent Events read with fetch so the sign-in token
 * goes in the Authorization header, never in the URL).
 *
 *   const q = useLivePrice({ key: 'NSE_EQ|INE467B01029' })   // or { symbol: 'TCS' } for NIFTY 100 stocks
 *   q?.ltp, q?.cp
 *
 * One stream for the whole app, watching exactly the instruments on screen (components register what they show).
 * It reconnects with backoff, pauses while the app is in the background, and keeps prices in memory only.
 * Order / position / GTT updates refresh the order tracker, positions and holdings at once (alerts fire from there).
 */
import { useEffect, useSyncExternalStore } from 'react'
import { idToken } from '@/lib/firebase'

const API_BASE: string = import.meta.env.VITE_API_BASE || '/api'

export interface LiveQuote { key: string; ltp: number; cp: number | null; ltt: number | null; at: number }
export interface LiveStatus { connected: boolean; market?: string; portfolio?: string; error?: string | null }
export interface PortfolioUpdate { update_type?: string; order_id?: string; status?: string; trading_symbol?: string; [k: string]: unknown }

type Listener = () => void
type UpdateListener = (u: PortfolioUpdate) => void

class LiveFeed {
  private quotes = new Map<string, LiveQuote>()
  private symbolKey = new Map<string, string>()          // TCS -> NSE_EQ|INE…
  private wantKeys = new Map<string, number>()            // ref counts
  private wantSymbols = new Map<string, number>()
  private listeners = new Set<Listener>()
  private updateListeners = new Set<UpdateListener>()
  private ctrl: AbortController | null = null
  private openFor = ''
  private retry = 0
  private timer: ReturnType<typeof setTimeout> | null = null
  private hiddenTimer: ReturnType<typeof setTimeout> | null = null
  status: LiveStatus = { connected: false }
  version = 0

  constructor() {
    if (typeof document !== 'undefined') {
      document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'hidden') {
          // background: close after 30 s (saves battery); prices are refetched fresh on return
          this.hiddenTimer = setTimeout(() => this.close(), 30_000)
        } else {
          if (this.hiddenTimer) clearTimeout(this.hiddenTimer)
          this.schedule(0)
        }
      })
      window.addEventListener('online', () => this.schedule(0))
    }
  }

  // ── what the screen shows ─────────────────────────────────────────────
  watch(keys: string[], symbols: string[]): () => void {
    keys.forEach((k) => this.wantKeys.set(k, (this.wantKeys.get(k) || 0) + 1))
    symbols.forEach((s) => this.wantSymbols.set(s, (this.wantSymbols.get(s) || 0) + 1))
    this.schedule(250)
    return () => {
      const dec = (m: Map<string, number>, v: string) => { const n = (m.get(v) || 1) - 1; if (n <= 0) m.delete(v); else m.set(v, n) }
      keys.forEach((k) => dec(this.wantKeys, k))
      symbols.forEach((s) => dec(this.wantSymbols, s))
      this.schedule(1500)              // small delay: page changes re-register the same instruments
    }
  }

  quote(ref: { key?: string | null; symbol?: string | null }): LiveQuote | undefined {
    const key = ref.key || (ref.symbol ? this.symbolKey.get(ref.symbol.toUpperCase()) : undefined)
    return key ? this.quotes.get(key) : undefined
  }

  subscribe(l: Listener): () => void { this.listeners.add(l); return () => { this.listeners.delete(l) } }
  onUpdate(l: UpdateListener): () => void { this.updateListeners.add(l); return () => { this.updateListeners.delete(l) } }

  // ── the stream ───────────────────────────────────────────────────────
  private wantedQuery(): string {
    const keys = [...this.wantKeys.keys()].sort().join(',')
    const symbols = [...this.wantSymbols.keys()].sort().join(',')
    return new URLSearchParams({ keys, symbols }).toString()
  }

  private schedule(ms: number) {
    if (this.timer) clearTimeout(this.timer)
    this.timer = setTimeout(() => this.sync(), ms)
  }

  private sync() {
    if (typeof document !== 'undefined' && document.visibilityState === 'hidden') return
    const q = this.wantedQuery()
    if (q === this.openFor && this.ctrl) return
    this.close()
    this.open(q)                       // always open: order updates matter even with no prices on screen
  }

  private close() {
    this.ctrl?.abort()
    this.ctrl = null
    this.openFor = ''
    this.setStatus({ connected: false })
  }

  private async open(query: string) {
    const ctrl = new AbortController()
    this.ctrl = ctrl
    this.openFor = query
    try {
      const token = await idToken()
      if (!token) throw new Error('not signed in')
      const res = await fetch(`${API_BASE}/live?${query}`, { headers: { Authorization: `Bearer ${token}`, Accept: 'text/event-stream' }, signal: ctrl.signal, cache: 'no-store' })
      if (!res.ok || !res.body) throw new Error(`HTTP ${res.status}`)
      this.retry = 0
      const reader = res.body.getReader()
      const dec = new TextDecoder()
      let buf = ''
      for (;;) {
        const { value, done } = await reader.read()
        if (done) break
        buf += dec.decode(value, { stream: true })
        let i: number
        while ((i = buf.indexOf('\n\n')) >= 0) {
          this.handle(buf.slice(0, i))
          buf = buf.slice(i + 2)
        }
      }
      throw new Error('stream ended')
    } catch (e) {
      if (ctrl.signal.aborted) return
      this.setStatus({ connected: false, error: (e as Error).message })
      this.ctrl = null
      this.openFor = ''
      this.retry += 1
      this.schedule(Math.min(30_000, 1000 * 2 ** Math.min(this.retry, 5)) + Math.random() * 500)
    }
  }

  private handle(block: string) {
    let event = 'message'
    const data: string[] = []
    for (const line of block.split('\n')) {
      if (line.startsWith('event:')) event = line.slice(6).trim()
      else if (line.startsWith('data:')) data.push(line.slice(5).trimStart())
    }
    if (!data.length) return
    let payload: unknown
    try { payload = JSON.parse(data.join('\n')) } catch { return }
    if (event === 'hello') {
      const p = payload as { symbols: Record<string, string>; status: Omit<LiveStatus, 'connected'> }
      Object.entries(p.symbols || {}).forEach(([key, sym]) => this.symbolKey.set(sym, key))
      this.setStatus({ connected: true, ...p.status })
    } else if (event === 'status') {
      this.setStatus({ connected: true, ...(payload as object) })
    } else if (event === 'quotes') {
      const now = Date.now()
      Object.values(payload as Record<string, Omit<LiveQuote, 'at'>>).forEach((q) => this.quotes.set(q.key, { ...q, at: now }))
      this.emit()
    } else {
      this.updateListeners.forEach((l) => l(payload as PortfolioUpdate))
    }
  }

  private setStatus(s: LiveStatus) { this.status = s; this.emit() }
  private emit() { this.version += 1; this.listeners.forEach((l) => l()) }
}

export const liveFeed = new LiveFeed()

const useVersion = () => useSyncExternalStore((l) => liveFeed.subscribe(l), () => liveFeed.version)

/** Watch instruments while mounted. Keys are Upstox instrument keys; symbols are NSE stock symbols (NIFTY 100). */
export function useLiveWatch(keys: (string | null | undefined)[], symbols: (string | null | undefined)[] = []) {
  const k = keys.filter(Boolean).join(',')
  const s = symbols.filter(Boolean).map((x) => String(x).toUpperCase()).join(',')
  useEffect(() => liveFeed.watch(k ? k.split(',') : [], s ? s.split(',') : []), [k, s])
}

/** The live quote for one instrument (re-renders on every new price). */
export function useLivePrice(ref: { key?: string | null; symbol?: string | null }): LiveQuote | undefined {
  useLiveWatch([ref.key], [ref.key ? null : ref.symbol])
  useVersion()
  return liveFeed.quote(ref)
}

/** Live quotes for many rows at once (tables). */
export function useLiveQuotes(refs: { key?: string | null; symbol?: string | null }[]) {
  useLiveWatch(refs.map((r) => r.key), refs.map((r) => (r.key ? null : r.symbol)))
  useVersion()
  return (ref: { key?: string | null; symbol?: string | null }) => liveFeed.quote(ref)
}

export const useLiveStatus = () => { useVersion(); return liveFeed.status }

/**
 * A row's price and P&L with the live price applied: P&L moves by (live − price the server used) × quantity.
 * Returns the server's numbers unchanged when there is no live price.
 */
export function withLive<T extends { ltp: number | null | undefined; pnl: number | null | undefined; qty: number | null | undefined }>(
  row: T, live: LiveQuote | undefined,
): { ltp: number | null | undefined; pnl: number | null | undefined; live: boolean } {
  if (!live || row.ltp == null || !row.qty) return { ltp: live?.ltp ?? row.ltp, pnl: row.pnl, live: !!live }
  return { ltp: live.ltp, pnl: row.pnl == null ? row.pnl : Math.round((row.pnl + (live.ltp - row.ltp) * row.qty) * 100) / 100, live: true }
}
