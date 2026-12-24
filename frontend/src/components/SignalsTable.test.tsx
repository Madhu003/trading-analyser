import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { RunResult, Signal } from '@/types/api'
import { TooltipProvider } from '@/components/ui/tooltip'
import SignalsTable from './SignalsTable'

vi.mock('../charts/StockChart', () => ({ default: ({ symbol }: { symbol: string }) => <div data-testid="chart">{symbol}</div> }))
vi.mock('./OrderDialog', () => ({ default: ({ order }: { order: { symbol: string; qty: number } }) => <div data-testid="order">{order.symbol} x{order.qty}</div> }))
vi.mock('./UpstoxOrderPreview', () => ({ default: () => <div data-testid="preview" /> }))

const sig = (o: Partial<Signal>): Signal => ({
  symbol: 'SUNPHARMA', name: 'Sun Pharmaceutical', industry: 'Pharma', hit_date: '2026-12-21', hit_on: 'day_high', price: 1800,
  price_source: 'upstox_ltp', day_high: 1810, prior_52w_high: 1790, pct_vs_52w_high: 0.5, hits_last_5_days: 2, fresh_breakout: false,
  qty: 2, investment: 3600, initial_sl: 1260, tsl: 1300, stop_loss: 1300, target: 2880, max_loss: -1000, potential_gain: 2160, size_capped: false, ...o,
})
const result = {
  signals: [sig({}), sig({ symbol: 'HAL', name: 'Hindustan Aeronautics', price: 5000, qty: 0, investment: 0, stop_loss: 3500, target: 8000 })],
  settings: { sizing_mode: 'fixed_amount', capital_per_stock: 5000, stop_loss_pct: 30, target_pct: 60, risk_per_trade_pct: 1 },
  market_date: '2026-12-21', live_prices: true,
} as unknown as RunResult

describe('SignalsTable', () => {
  const ui = (canBuy = true) => render(<TooltipProvider><SignalsTable result={result} canBuy={canBuy} /></TooltipProvider>)

  it('lists every stock as a row and flags the over-budget one', () => {
    ui()
    expect(screen.getByText('Sun Pharmaceutical')).toBeInTheDocument()
    expect(screen.getByText('Hindustan Aeronautics')).toBeInTheDocument()
    expect(screen.getAllByText('over budget')).toHaveLength(1)
    expect(screen.queryByText('Buy + GTT')).not.toBeInTheDocument()   // the buttons live in the sheet
  })

  it('tapping a row opens its details and chart; an over-budget stock is still buyable at 1 share', async () => {
    ui()
    await userEvent.click(screen.getByText('Hindustan Aeronautics'))
    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByText('Previous 52-week high')).toBeInTheDocument()
    expect(within(dialog).getByText('If target hit')).toBeInTheDocument()
    expect(screen.getByTestId('chart')).toHaveTextContent('HAL')
    await userEvent.click(within(dialog).getByText('Buy + GTT'))
    expect(screen.getByTestId('order')).toHaveTextContent('HAL x1')
  })

  it('has no buy buttons on the system pages', async () => {
    ui(false)
    await userEvent.click(screen.getByText('Sun Pharmaceutical'))
    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).queryByText('Buy + GTT')).not.toBeInTheDocument()
  })
})
