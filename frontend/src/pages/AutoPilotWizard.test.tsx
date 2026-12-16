import { useState } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { AutoPilotStatus, PlanConfig, PlanForm } from '@/types/api'
import { keys } from '../api/queries'
import { MobilePlanWizard } from './AutoPilotPage'

const defaults: PlanConfig = {
  system: 'ema', orb_minutes: 15, instruments: [], timeframe: '5m', fast: 9, slow: 21, budget: 50000, max_positions: 5, max_trades: 10, max_loss: 2000,
  stop_loss_pct: 1, target_pct: 2, option_stop_pct: 30, option_target_pct: 50, option_offset: 0, option_expiry: 'nearest',
  start_time: '09:30', last_entry_time: '14:30', squareoff_time: '15:10',
}
const st = { systems: { ema: '9/21 EMA', orb: 'Opening range breakout' }, limits: { max_budget: 100000, max_stocks: 0, timeframes: ['5m', '15m'] }, defaults } as unknown as AutoPilotStatus

function Wizard({ review }: { review: () => void }) {
  const [form, setForm] = useState<PlanForm>(defaults as PlanForm)
  return <MobilePlanWizard st={st} form={form} update={(p) => setForm((f) => ({ ...f, ...p }))} reset={() => {}} review={review} pending={false} />
}

it('phone flow: stocks → money → check, then Review & start', async () => {
  window.scrollTo = vi.fn() as unknown as typeof window.scrollTo
  const qc = new QueryClient()
  qc.setQueryData(keys.indices, { lists: [{ id: 'nifty50', name: 'NIFTY 50' }], indices: [] })
  qc.setQueryData(keys.indexMembers('nifty50'), { id: 'nifty50', stocks: [
    { key: 'NSE_EQ|A', symbol: 'TCS', name: 'Tata Consultancy', industry: 'IT' },
    { key: 'NSE_EQ|B', symbol: 'INFY', name: 'Infosys', industry: 'IT' },
  ] })
  const review = vi.fn()
  render(<QueryClientProvider client={qc}><Wizard review={review} /></QueryClientProvider>)
  expect(screen.getByRole('button', { name: /Next/ })).toBeDisabled()
  await userEvent.click(screen.getByRole('button', { name: 'Select all 2' }))
  await userEvent.click(screen.getByRole('button', { name: /Next/ }))
  expect(screen.getByText('How much money?')).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: /Next/ }))
  expect(screen.getByText('Check and start')).toBeInTheDocument()
  expect(screen.getByText('TCS, INFY')).toBeInTheDocument()
  expect(screen.getByText(/₹10,000 each/)).toBeInTheDocument()
  expect(screen.queryByText('Fast EMA')).not.toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: /Change exits/ }))
  expect(screen.getByText('Fast EMA')).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: /Review & start/ }))
  expect(review).toHaveBeenCalled()
  await userEvent.click(screen.getByRole('button', { name: /Back/ }))
  expect(screen.getByText('How much money?')).toBeInTheDocument()
})
