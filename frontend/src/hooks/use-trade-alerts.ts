/**
 * Real-time trade alerts as toasts, wherever you are in the app:
 *   - Upstox orders placed from the app (tracker): filled, closed at stop-loss / target, failed
 *   - the Mudrex crypto bot: positions opened / closed, stop-loss hits, errors
 * The first load is the baseline (no toasts for old news); after that every change toasts once.
 */
import { useEffect, useRef } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { keys, useMudrexConnection, useTracker } from '@/api/queries'
import { liveFeed, type PortfolioUpdate } from '@/lib/live'
import { toast } from '@/lib/toast'
import type { CryptoEvent, Tracker, TrackedOrder } from '@/types/api'
import { inr } from '../format'

export interface OrderAlert { kind: 'success' | 'error' | 'warning' | 'info'; title: string; description?: string }

const isStop = (s: string | null | undefined) => /stop|sl\b/i.test(s || '')

/** What changed for one order between two tracker reads (null = nothing worth a toast). */
export function orderAlert(prev: TrackedOrder | undefined, now: TrackedOrder): OrderAlert | null {
  if (prev?.stage === now.stage) return null
  const what = `${now.action} ${now.qty ?? ''} ${now.symbol}`.replace(/\s+/g, ' ').trim()
  const paper = now.mode === 'paper' ? ' (paper)' : ''
  switch (now.stage) {
    case 'holding':
    case 'filled': {
      const px = now.position?.fill_price ?? now.price
      return { kind: 'success', title: `Order filled${paper}`, description: `${what}${px ? ` at ${inr(px)}` : ''}` }
    }
    case 'closed': {
      const pnl = now.position?.pnl
      const reason = now.detail || 'Closed'
      return {
        kind: isStop(reason) ? 'warning' : pnl != null && pnl < 0 ? 'warning' : 'success',
        title: `${isStop(reason) ? 'Stop-loss hit' : reason}${paper}: ${now.symbol}`,
        description: [now.position?.exit_price ? `exit ${inr(now.position.exit_price)}` : '', pnl != null ? `P&L ${inr(pnl)}` : ''].filter(Boolean).join(' · ') || undefined,
      }
    }
    case 'failed':
      return { kind: 'error', title: `Order failed${paper}: ${now.symbol}`, description: now.detail || now.message || undefined }
    case 'cancelled':
      return prev ? { kind: 'info', title: `Order cancelled: ${now.symbol}`, description: now.detail || undefined } : null
    default:
      return null
  }
}

/** A crypto bot event worth a toast. */
export function cryptoAlert(e: CryptoEvent): OrderAlert | null {
  const sym = e.symbol ? `${e.symbol}: ` : ''
  if (e.level === 'error') return { kind: 'error', title: `Crypto bot error`, description: `${sym}${e.message}` }
  if (/stop-loss hit/i.test(e.message)) return { kind: 'warning', title: `Stop-loss hit — ${e.symbol}`, description: e.message }
  if (/opened|closed/i.test(e.message)) return { kind: /closed/i.test(e.message) ? 'info' : 'success', title: `Crypto: ${sym}${e.message}` }
  return null
}

const show = (a: OrderAlert) => toast[a.kind](a.title, { description: a.description, duration: a.kind === 'error' ? 10_000 : 7_000 })
const eventKey = (e: CryptoEvent) => `${e.time}|${e.symbol}|${e.message}`

export function useTradeAlerts() {
  const orders = useTracker().data?.orders
  const alerts = useMudrexConnection().data?.alerts
  const seenOrders = useRef<Map<number, TrackedOrder> | null>(null)
  const seenEvents = useRef<Set<string> | null>(null)

  useEffect(() => {
    if (!orders) return
    const before = seenOrders.current
    if (before) {
      for (const o of orders) {
        const a = orderAlert(before.get(o.id), o)
        if (a && (before.has(o.id) || a.kind !== 'info')) show(a)
      }
    }
    seenOrders.current = new Map(orders.map((o) => [o.id, o]))
  }, [orders])

  useEffect(() => {
    if (!alerts) return
    if (seenEvents.current) {
      for (const e of [...alerts].reverse()) {
        if (seenEvents.current.has(eventKey(e))) continue
        const a = cryptoAlert(e)
        if (a) show(a)
      }
    }
    seenEvents.current = new Set(alerts.map(eventKey))
  }, [alerts])
}

/** An Upstox push update (order / GTT) worth its own toast: only for orders the app's tracker doesn't follow. */
export function upstoxAlert(u: PortfolioUpdate, tracked: Set<string>): OrderAlert | null {
  const sym = u.trading_symbol || ''
  const st = String(u.status || '').toLowerCase()
  if (u.update_type === 'gtt_order') {
    return /trigger/.test(st) ? { kind: 'warning', title: `GTT triggered: ${sym}`, description: 'Stop-loss or target order sent by Upstox' } : null
  }
  if (u.update_type && u.update_type !== 'order') return null
  if (u.order_id && tracked.has(String(u.order_id))) return null          // the tracker alert covers it
  const what = `${u.transaction_type || ''} ${u.filled_quantity || u.quantity || ''} ${sym}`.replace(/\s+/g, ' ').trim()
  if (st === 'complete') return { kind: 'success', title: `Order filled: ${sym}`, description: `${what}${u.average_price ? ` at ₹${u.average_price}` : ''}` }
  if (st === 'rejected') return { kind: 'error', title: `Order rejected: ${sym}`, description: String(u.status_message || '') || undefined }
  return null
}

/** Upstox WebSocket push → refresh orders / positions / holdings at once, and toast orders placed outside the app. */
export function useLiveUpdates() {
  const qc = useQueryClient()
  useEffect(() => {
    const unwatch = liveFeed.watch([], [])          // keeps the stream open for order updates
    let refreshTimer: ReturnType<typeof setTimeout> | null = null
    const off = liveFeed.onUpdate((u) => {
      const orders = qc.getQueryData<Tracker>(keys.tracker)?.orders || []
      const a = upstoxAlert(u, new Set(orders.map((o) => o.order_id).filter(Boolean) as string[]))
      if (a) show(a)
      if (refreshTimer) clearTimeout(refreshTimer)
      refreshTimer = setTimeout(() => {         // a burst of updates → one refresh
        for (const k of [keys.tracker, keys.orders, ['broker'], ['tool'], keys.optionPositions, keys.autopilot, keys.wealth, keys.trading]) {
          qc.invalidateQueries({ queryKey: k })
        }
      }, 300)
    })
    return () => { off(); unwatch(); if (refreshTimer) clearTimeout(refreshTimer) }
  }, [qc])
}
