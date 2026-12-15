import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { feedFromText } from './ActivityFeed'
import { TradeList, TradeSections, type TradeRow } from './TradeList'

const rows: TradeRow[] = [
  { id: 1, symbol: 'TCS', side: 'LONG', quantity: 10, entry: 100, now: 110, pnl: 100, tags: ['Autopilot'] },
  { id: 2, symbol: 'INFY', side: 'LONG', quantity: 5, entry: 200, now: 190, pnl: -50, tags: ['By hand'] },
]

describe('TradeList', () => {
  it('shows a signed total P&L for the cards on screen', () => {
    render(<TradeList rows={rows} />)
    expect(screen.getByText(/Open P&L · 2 positions/)).toBeInTheDocument()
    expect(screen.getByText('+₹50.00')).toBeInTheDocument()
  })
  it('the total follows the filters', async () => {
    render(<TradeList rows={rows} closed />)
    await userEvent.click(screen.getByRole('button', { name: 'In loss' }))
    expect(screen.getByText(/Total P&L · 1 trades · 0 won, 1 lost/)).toBeInTheDocument()
    expect(screen.getAllByText('-₹50.00')).toHaveLength(2)   // the total and the card
  })
})

describe('TradeList details', () => {
  it('shows the opened date in IST and opens every detail on tap, without the action firing', async () => {
    let exited = 0
    const row: TradeRow = { id: 1, symbol: 'TCS', side: 'LONG', quantity: 10, entry: 100, now: 110, pnl: 100, opened: '2026-12-13T05:00:00+00:00',
      details: [['GTT id', 'GTT-77']], action: <button onClick={() => { exited++ }}>Exit</button> }
    render(<TradeList rows={[row]} />)
    expect(screen.getByText('13 Dec, 10:30 am')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Exit' }))
    expect(exited).toBe(1)
    expect(screen.queryByText('GTT-77')).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'TCS details' }))
    expect(screen.getByText('GTT-77')).toBeInTheDocument()
    expect(screen.getByText('13 Dec 2026, 10:30 am')).toBeInTheDocument()
  })
})

describe('TradeSections', () => {
  it('keeps by-hand and automated positions in separate cards', () => {
    const r = (id: number, symbol: string, source: 'manual' | 'auto'): TradeRow => ({ id, symbol, quantity: 1, entry: 10, now: 11, pnl: 1, source })
    render(<TradeSections open={[r(1, 'TCS', 'manual'), r(2, 'INFY', 'auto')]} closed={[]} />)
    expect(screen.getByText('Open positions · By hand')).toBeInTheDocument()
    expect(screen.getByText('Open positions · Automated')).toBeInTheDocument()
    expect(screen.getAllByText('TCS')).toHaveLength(1)
  })
})

describe('feedFromText', () => {
  it('reads stock-system log lines into kinds', () => {
    expect(feedFromText({ id: 1, time: 't', message: 'Bought 10 TCS' }).kind).toBe('opened')
    expect(feedFromText({ id: 2, time: 't', message: 'Sold TCS at stop-loss' }).kind).toBe('closed')
    expect(feedFromText({ id: 3, time: 't', level: 'error', message: 'order rejected' }, 'live').kind).toBe('error')
    expect(feedFromText({ id: 4, time: 't', message: 'Bought 10 TCS' }, 'live').mode).toBe('real')
  })
})
