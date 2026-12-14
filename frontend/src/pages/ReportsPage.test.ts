import { describe, expect, it } from 'vitest'
import type { ReportRow } from '@/types/api'
import { reportTradeRow, summarise } from './ReportsPage'

const row = (o: Partial<ReportRow>): ReportRow => ({
  id: 'x', system: 'ema', system_name: '9/21 EMA', asset: 'equity_option', asset_name: 'Equity option', source: 'Auto', mode: 'live', symbol: 'NIFTY CE', side: 'LONG',
  qty: 75, entry_price: 100, exit_price: 120, invested: 7500, opened_at: '2026-12-05T09:30:00+05:30', closed_at: '2026-12-05T11:00:00+05:30', opened_day: '2026-12-05',
  closed_day: '2026-12-05', status: 'closed', pnl: 1450, charges: 50, reason: null, note: null, leverage: null, detail: null, ...o,
})

describe('reports', () => {
  it('totals only what is on screen, grouped by system, asset type and Manual / Auto', () => {
    const t = summarise([row({}), row({ id: 'y', system: 'crypto', system_name: 'Crypto', asset_name: 'Crypto futures', source: 'Manual', pnl: -400 }), row({ id: 'z', status: 'open', pnl: null, closed_at: null, closed_day: '' })])
    expect(t.pnl).toBe(1050)
    expect(t.trades).toBe(2)
    expect(t.open).toHaveLength(1)
    expect(t.bySource.map((g) => [g.key, g.pnl])).toEqual([['Auto', 1450], ['Manual', -400]])
    expect(t.bySystem.map((g) => g.key)).toEqual(['9/21 EMA', 'Crypto'])
  })
  it('turns a record into a generic trade card with system, source and a details list', () => {
    const r = reportTradeRow(row({ mode: 'paper' }))
    expect(r.tags).toEqual(['9/21 EMA', 'Auto', 'paper'])
    expect(r.kind).toBe('Equity option')
    expect(r.details?.find(([k]) => k === 'Placed')?.[1]).toBe('By an automation')
  })
})
