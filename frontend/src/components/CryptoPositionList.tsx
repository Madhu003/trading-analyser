import { useMemo } from 'react'
import type { CryptoPosition } from '../types/api'
import { TradeList, type TradeRow } from './TradeList'
import { istShort } from '../format'

const coin = (v: string) => v.replace(/USDT$/, '')

/** Open or closed crypto positions (bot / paper) as generic trade cards. */
export default function PositionList({ rows, closed }: { rows: CryptoPosition[]; closed?: boolean }) {
  const list = useMemo<TradeRow[]>(() => rows.map((p, i) => ({
    id: `${p.position_id || p.id || p.symbol}-${i}`, symbol: p.symbol, side: p.order_type, quantity: p.quantity, entry: Number(p.entry_price),
    now: closed ? Number(p.exit_price) : undefined,
    pnl: closed ? p.pnl : p.unrealized_pnl ? Number(p.unrealized_pnl) : null,
    stop: closed ? undefined : p.stoploss?.price, leverage: p.leverage,
    note: closed ? [p.reason, p.closed_at ? istShort(p.closed_at) : ''].filter(Boolean).join(' · ') : undefined,
    opened: p.created_at, closedAt: closed ? p.closed_at : undefined,
    details: [['Reason', p.reason], ['Position id', p.position_id || p.id], ['Stop-loss', p.stoploss?.price]],
    search: p.reason || '',
  })), [rows, closed])
  return <TradeList rows={list} closed={closed} symbolLabel={coin} />
}
