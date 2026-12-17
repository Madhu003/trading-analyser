import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ReactNode } from 'react'
import { vi } from 'vitest'
import { TooltipProvider } from '@/components/ui/tooltip'
import type { UsBacktestResult, UsDetail, UsOverview, UsPreview, UsSystem } from '@/types/api'
import { api } from '../api/client'
import { UsBacktestPage, UsDashboard, UsRulesPage, UsStartDialog, UsSummary } from './UsPages'

vi.mock('../charts/EquityChart', () => ({ default: () => <div data-testid="equity-chart" /> }))

const mk = (id: string, label: string, kind: UsSystem['kind'], running = false): UsSystem => ({
  id, label, about: `About ${label}`, kind, defaults: { capital_usd: 2000, stop_pct: 8, symbols: ['AAPL', 'MSFT'] }, config: { capital_usd: 2000, stop_pct: 8, symbols: ['AAPL', 'MSFT'] },
  running, mode: running ? 'paper' : null, started_at: null, last_run: null, next_run: running ? '2026-12-18T14:30:00+00:00' : null, summary: { positions: 2, value_usd: 1500, pnl_usd: 42.5 },
})
const overview: UsOverview = {
  app_mode: 'paper',
  connection: { upstox: true, us_activated: false, data: { ok: true, last_error: null, last_ok: '2026-12-18T14:00:00+00:00' } },
  market: { open: false, holiday: false, checked_at: '2026-12-18T14:00:00+00:00' },
  systems: [mk('us_52w', 'US 52-week breakout', 'swing', true), mk('us_dual', 'US dual momentum', 'rotation'), mk('us_orb', 'US opening range', 'intraday'), mk('us_rsi2', 'US RSI(2)', 'meanrev')],
  paper: { cash: 8000, equity: 10250, holdings: [{ symbol: 'AAPL', qty: 3, avg: 190, last: 195, value: 585, pnl: 15 }] },
  live: { funds: null, holdings: null },
}
const detail: UsDetail = {
  system: overview.systems[0],
  events: [{ time: '2026-12-18T14:00:00+00:00', level: 'trade', symbol: 'AAPL', message: 'Bought 3 AAPL' }],
  positions: [{ symbol: 'AAPL', qty: 3, entry: 190, last: 195, pnl: 15, opened_at: '2026-12-17T15:00:00+00:00', stop: 175, target: 220 }],
  orders: [{ time: '2026-12-17T15:00:00+00:00', symbol: 'AAPL', side: 'BUY', qty: 3, price: 190, status: 'filled', mode: 'paper' }],
  watch: [], last_decision: null,
}
const wrap = (ui: ReactNode) => {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><TooltipProvider>{ui}</TooltipProvider></QueryClientProvider>)
}
beforeEach(() => {
  vi.spyOn(api.us, 'overview').mockResolvedValue(overview)
  vi.spyOn(api.us, 'detail').mockResolvedValue(detail)
})
afterEach(() => vi.restoreAllMocks())

describe('US dashboard', () => {
  it('shows the paper-default banner, market, a card per system and the paper account', async () => {
    wrap(<UsDashboard />)
    expect(await screen.findByText('Paper money is the default')).toBeInTheDocument()
    expect(screen.getByText('Closed')).toBeInTheDocument()
    for (const id of ['us_52w', 'us_dual', 'us_orb', 'us_rsi2']) expect(screen.getByTestId(`us-card-${id}`)).toBeInTheDocument()
    expect(screen.getByText('Rotation')).toBeInTheDocument()
    expect(screen.getByText('Paper account')).toBeInTheDocument()
    expect(await screen.findByText('Open positions · US 52-week breakout')).toBeInTheDocument()
  })

  it('the Live (real money) switch is OFF by default', async () => {
    wrap(<UsDashboard />)
    await screen.findByTestId('us-card-us_dual')
    const sw = within(screen.getByTestId('us-card-us_dual')).getByRole('switch', { name: /Live \(real money\)/ })
    expect(sw).toHaveAttribute('aria-checked', 'false')
    await userEvent.click(sw)
    expect(sw).toHaveAttribute('aria-checked', 'true')
  })

  it('Start previews first, and nothing starts until ticked (and START typed for live)', async () => {
    const pv: UsPreview = { mode: 'live', checks: [{ check: 'US activated', ok: true, blocking: true, detail: 'ok' }], steps: ['Place real orders'], blocked_by: [], confirm_token: 'tok', expires_in: 60 }
    const preview = vi.spyOn(api.us, 'preview').mockResolvedValue(pv)
    const start = vi.spyOn(api.us, 'start').mockResolvedValue(detail)
    wrap(<UsDashboard />)
    const card = within(await screen.findByTestId('us-card-us_dual'))
    await userEvent.click(card.getByRole('switch'))
    await userEvent.click(card.getByRole('button', { name: /^Start/ }))
    await waitFor(() => expect(preview).toHaveBeenCalled())
    expect(preview.mock.calls[0][0]).toBe('us_dual')
    expect(preview.mock.calls[0][1]).toMatchObject({ live: true, capital_usd: 2000 })
    expect(start).not.toHaveBeenCalled()
    expect(await screen.findAllByText('REAL MONEY')).not.toHaveLength(0)
    const go = screen.getByRole('button', { name: /Start real-money/ })
    expect(go).toBeDisabled()
    await userEvent.click(screen.getByRole('checkbox'))
    expect(go).toBeDisabled()
    await userEvent.type(screen.getByLabelText(/Type START/), 'start')
    expect(go).toBeEnabled()
    await userEvent.click(go)
    await waitFor(() => expect(start).toHaveBeenCalled())
    expect(start.mock.calls[0]).toEqual(['us_dual', 'tok'])
  })

  it('"What would it do now?" lists buys, sells and watch', async () => {
    vi.spyOn(api.us, 'scan').mockResolvedValue({ as_of: '2026-12-18T14:00:00+00:00', buys: [{ symbol: 'NVDA', ref_price: 120, usd: 600, reason: 'new 52-week high' }], sells: [{ symbol: 'IBM', reason: 'stop hit' }], watch: [{ symbol: 'TSLA', dist_pct: 1.2, candidate: true }] })
    wrap(<UsDashboard />)
    await userEvent.click(within(await screen.findByTestId('us-card-us_orb')).getByRole('button', { name: /What would it do now/ }))
    expect(await screen.findByText(/new 52-week high/)).toBeInTheDocument()
    expect(screen.getByText(/stop hit/)).toBeInTheDocument()
    expect(screen.getByText(/TSLA 1.2% away/)).toBeInTheDocument()
  })
})

describe('start dialog gating', () => {
  const sys = overview.systems[1]
  it('a blocked preview cannot be started and shows the capital cap for live', () => {
    const pv: UsPreview = { mode: 'live', checks: [{ check: 'US activated', ok: false, blocking: true, detail: 'no' }], steps: [], blocked_by: ['US activated'] }
    wrap(<UsStartDialog system={sys} pv={pv} capital={1500} onClose={() => {}} onRecheck={() => {}} />)
    expect(screen.getByText(/Fix: US activated/)).toBeInTheDocument()
    expect(screen.getByText('$1,500.00')).toBeInTheDocument()
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Start real-money/ })).toBeDisabled()
  })
  it('a paper start needs only the tick box', async () => {
    const pv: UsPreview = { mode: 'paper', checks: [], steps: ['Simulate'], blocked_by: [], confirm_token: 't', expires_in: 60 }
    wrap(<UsStartDialog system={sys} pv={pv} capital={1500} onClose={() => {}} onRecheck={() => {}} />)
    const go = screen.getByRole('button', { name: /Start paper/ })
    expect(go).toBeDisabled()
    await userEvent.click(screen.getByRole('checkbox'))
    expect(go).toBeEnabled()
  })
})

describe('US backtest', () => {
  it('runs with the entered inputs and renders metrics, chart, trades and buy-and-hold', async () => {
    const res: UsBacktestResult = {
      system: 'us_52w', from: '2021-12-01', to: '2026-12-01', symbols: ['AAPL', 'MSFT'],
      trades: [{ symbol: 'AAPL', entry_date: '2022-01-03', exit_date: '2022-02-01', pnl: 120.5 }],
      equity: [{ t: '2021-12-01', v: 10000 }, { t: '2022-01-01', v: 10500 }],
      metrics: { return_pct: 25, cagr_pct: 4.6, max_drawdown_pct: -12, trades: 14, win_rate_pct: 57, profit_factor: 1.8, avg_hold_days: 9, fees_paid: 40, exposure_pct: 55, final_equity: 12500, buy_hold: 60 },
      cfg: {},
    }
    const bt = vi.spyOn(api.us, 'backtest').mockResolvedValue(res)
    wrap(<UsBacktestPage />)
    const symbols = await screen.findByLabelText(/Symbols/)
    await waitFor(() => expect(symbols).toHaveValue('AAPL, MSFT'))
    expect(screen.getByLabelText(/Years/)).toHaveValue(5)
    expect(screen.getByText(/do not predict the future/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /Run backtest/ }))
    await waitFor(() => expect(bt).toHaveBeenCalled())
    expect(bt.mock.calls[0][0]).toMatchObject({ system: 'us_52w', years: 5, symbols: ['AAPL', 'MSFT'] })
    expect(await screen.findByText('CAGR')).toBeInTheDocument()
    expect(screen.getByText('$12,500.00')).toBeInTheDocument()
    expect(screen.getByTestId('equity-chart')).toBeInTheDocument()
    expect(screen.getByTestId('us-buy-hold')).toHaveTextContent('+60%')
    expect(screen.getByText('Trades (1)')).toBeInTheDocument()
  })
})

describe('US rules and home summary', () => {
  it('explains the four systems, the Upstox rules and the free data source', () => {
    wrap(<UsRulesPage />)
    expect(screen.getByText('US RSI(2) mean reversion')).toBeInTheDocument()
    expect(screen.getByText('$1 minimum brokerage')).toBeInTheDocument()
    expect(screen.getByText(/free public source/)).toBeInTheDocument()
  })
  it('summarises running systems and paper equity', async () => {
    wrap(<UsSummary />)
    expect(await screen.findByText(/1 of 4 systems running/)).toBeInTheDocument()
    expect(screen.getByText('$10,250.00')).toBeInTheDocument()
  })
})
