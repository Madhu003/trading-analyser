import type { BookEntry } from '@/types/api'
import { period, toCsv } from './BooksPage'

describe('book periods', () => {
  const now = new Date(Date.UTC(2026, 11, 15))   // 15 Dec 2026
  it('this month / last month', () => {
    expect(period('month', now)).toEqual(['2026-12-01', null])
    expect(period('last', now)).toEqual(['2026-11-01', '2026-11-30'])
  })
  it('Indian financial year runs April to March', () => {
    expect(period('fy', now)).toEqual(['2026-04-01', '2027-03-31'])
    expect(period('fy', new Date(Date.UTC(2027, 1, 10)))).toEqual(['2026-04-01', '2027-03-31'])
  })
  it('all time is open-ended', () => {
    expect(period('all', now)).toEqual([null, null])
  })
})

describe('CSV export', () => {
  const entry: BookEntry = {
    id: 'j-1', entry_id: 1, source: 'manual', kind: 'trade', date: '2026-12-01', strategy: 'ema', symbol: 'NIFTY CE',
    side: 'LONG', qty: 75, entry_price: 100, exit_price: 110, charges: 20, amount: 730, note: 'quick, "scalp"',
  }
  it('has a header and quotes values with commas / quotes', () => {
    const lines = toCsv([entry]).split('\n')
    expect(lines[0]).toBe('date,kind,strategy,symbol,side,qty,entry_price,exit_price,charges,amount,source,note')
    expect(lines[1]).toBe('2026-12-01,trade,ema,NIFTY CE,LONG,75,100,110,20,730,manual,"quick, ""scalp"""')
  })
})
