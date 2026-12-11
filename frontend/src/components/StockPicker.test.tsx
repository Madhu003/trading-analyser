import { useState } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { OptionPosition, PlanInstrument } from '@/types/api'
import { keys } from '../api/queries'
import { PositionCard, netPnl } from '../pages/EmaPositionsPage'
import { StockMultiPicker, isIndexKey } from './StockPicker'

function withData(ui: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  qc.setQueryData(keys.indices, { lists: [{ id: 'nifty50', name: 'NIFTY 50' }], indices: [{ key: 'NSE_INDEX|Nifty 50', symbol: 'NIFTY 50', name: 'NIFTY 50 index' }] })
  qc.setQueryData(keys.indexMembers('nifty50'), { id: 'nifty50', stocks: [
    { key: 'NSE_EQ|A', symbol: 'TCS', name: 'Tata Consultancy', industry: 'IT' },
    { key: 'NSE_EQ|B', symbol: 'INFY', name: 'Infosys', industry: 'IT' },
    { key: 'NSE_EQ|C', symbol: 'HDFCBANK', name: 'HDFC Bank', industry: 'Banks' },
  ] })
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>)
}

function Picker({ max = 2, spy }: { max?: number; spy?: (v: PlanInstrument[]) => void }) {
  const [v, setV] = useState<PlanInstrument[]>([])
  return <StockMultiPicker value={v} onChange={(n) => { setV(n); spy?.(n) }} max={max} />
}

describe('StockMultiPicker', () => {
  beforeEach(() => localStorage.clear())

  it('ticks stocks from an index list, searches, and stops at the maximum', async () => {
    const spy = vi.fn()
    withData(<Picker spy={spy} />)
    expect(screen.getByText(/Nothing picked yet/)).toBeInTheDocument()
    await userEvent.click(screen.getAllByRole('checkbox')[0])
    await userEvent.click(screen.getAllByRole('checkbox')[1])
    expect(spy).toHaveBeenLastCalledWith([{ key: 'NSE_EQ|A', symbol: 'TCS' }, { key: 'NSE_EQ|B', symbol: 'INFY' }])
    expect(screen.getAllByRole('checkbox')[2]).toBeDisabled()          // max 2
    expect(screen.getByText('2 of 2 picked', { exact: false })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Remove TCS' }))
    expect(spy).toHaveBeenLastCalledWith([{ key: 'NSE_EQ|B', symbol: 'INFY' }])
    await userEvent.type(screen.getByPlaceholderText('Search'), 'hdfc')
    expect(screen.queryByText('Infosys')).not.toBeInTheDocument()
    expect(screen.getByText('HDFC Bank')).toBeInTheDocument()
  })

  it('with no limit, "Select all" picks the whole list and can undo it', async () => {
    const spy = vi.fn()
    withData(<Picker max={0} spy={spy} />)
    expect(screen.getByText(/or select them all/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Select all 3' }))
    expect(spy).toHaveBeenLastCalledWith([{ key: 'NSE_EQ|A', symbol: 'TCS' }, { key: 'NSE_EQ|B', symbol: 'INFY' }, { key: 'NSE_EQ|C', symbol: 'HDFCBANK' }])
    expect(screen.getByText('3 picked', { exact: false })).toBeInTheDocument()
    expect(screen.getAllByRole('checkbox').every((c) => !(c as HTMLButtonElement).disabled)).toBe(true)
    await userEvent.click(screen.getByRole('button', { name: 'Unselect all 3' }))
    expect(spy).toHaveBeenLastCalledWith([])
  })

  it('"Select all" stops at the limit when there is one', async () => {
    const spy = vi.fn()
    withData(<Picker max={2} spy={spy} />)
    await userEvent.click(screen.getByRole('button', { name: /Select all 3/ }))
    expect(spy).toHaveBeenLastCalledWith([{ key: 'NSE_EQ|A', symbol: 'TCS' }, { key: 'NSE_EQ|B', symbol: 'INFY' }])
  })

  it('tells indices (options) from stocks', () => {
    expect(isIndexKey('NSE_INDEX|Nifty Bank')).toBe(true)
    expect(isIndexKey('NSE_EQ|INE002A01018')).toBe(false)
  })
})

const base: OptionPosition = {
  id: 1, strategy: 'ema', mode: 'paper', segment: 'equity', plan_id: 7, instrument_key: 'NSE_EQ|A', trading_symbol: 'TCS',
  qty: 10, entry_price: 1000, status: 'OPEN', ltp: 1010, unrealised_pnl: 100, created_at: '2026-12-07T09:31:00+05:30',
}

describe('PositionCard', () => {
  it('shows who bought it, the kind, live P&L and an Exit button while held', async () => {
    const onExit = vi.fn()
    render(<PositionCard p={base} onExit={onExit} />)
    expect(screen.getByText('Autopilot')).toBeInTheDocument()
    expect(screen.getByText(/Shares · intraday/)).toBeInTheDocument()
    expect(screen.getByText('paper')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /exit/i }))
    expect(onExit).toHaveBeenCalledWith(1)
  })
  it('closed positions show P&L after charges and no Exit', () => {
    const closed = { ...base, plan_id: null, segment: 'option' as const, option_type: 'CE' as const, status: 'CLOSED' as const, pnl: 500, charges: 60, exit_price: 106 }
    render(<PositionCard p={closed} onExit={vi.fn()} />)
    expect(netPnl(closed)).toBe(440)
    expect(screen.getByText('By hand')).toBeInTheDocument()
    expect(screen.getByText(/Option CE/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /exit/i })).not.toBeInTheDocument()
  })
})
