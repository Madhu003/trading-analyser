import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { feedFromText } from './ActivityFeed'
import { TradeList, type TradeRow } from './TradeList'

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

describe('feedFromText', () => {
  it('reads stock-system log lines into kinds', () => {
    expect(feedFromText({ id: 1, time: 't', message: 'Bought 10 TCS' }).kind).toBe('opened')
    expect(feedFromText({ id: 2, time: 't', message: 'Sold TCS at stop-loss' }).kind).toBe('closed')
    expect(feedFromText({ id: 3, time: 't', level: 'error', message: 'order rejected' }, 'live').kind).toBe('error')
    expect(feedFromText({ id: 4, time: 't', message: 'Bought 10 TCS' }, 'live').mode).toBe('real')
  })
})
