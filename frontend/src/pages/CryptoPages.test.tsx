import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ReactNode } from 'react'
import { TooltipProvider } from '@/components/ui/tooltip'
import type { CryptoConfig, CryptoPreview } from '@/types/api'
import { StartDialog } from './CryptoPages'
import { MudrexCard } from '../components/MudrexConnect'
import { keys } from '../api/queries'

const cfg: CryptoConfig = {
  symbols: ['BTCUSDT'], timeframe: '1h', trade_currency: 'INR', leverage: 2, margin_type: 'ISOLATED', risk_per_trade_pct: 1,
  dry_run: false, max_margin_inr: 5000, ema_fast: 9, ema_slow: 21, ema_trend: 200, atr_period: 14, atr_stop_mult: 2,
  fee_round_trip_pct: 0.12, slippage_pct: 0.05, usdt_inr: 90,
}
const wrap = (ui: ReactNode) => render(<QueryClientProvider client={new QueryClient()}><TooltipProvider>{ui}</TooltipProvider></QueryClientProvider>)

it('a live start needs the tick box AND typing START', async () => {
  const pv: CryptoPreview = { mode: 'live', plan: cfg, checks: [{ check: 'Mudrex connected', ok: true, blocking: true, detail: 'ok' }],
    blocked_by: [], steps: ['REAL money'], balance: 10000, confirm_token: 't', expires_in: 120 }
  wrap(<StartDialog pv={pv} onClose={() => {}} onRecheck={() => {}} />)
  const start = screen.getByRole('button', { name: /Start real bot/ })
  expect(start).toBeDisabled()
  await userEvent.click(screen.getByRole('checkbox'))
  expect(start).toBeDisabled()
  await userEvent.type(screen.getByLabelText(/Type START/), 'start')
  expect(start).toBeEnabled()
})

it('a blocked preview cannot be started', () => {
  const pv: CryptoPreview = { mode: 'live', plan: cfg, checks: [{ check: 'Mudrex connected', ok: false, blocking: true, detail: 'no' }],
    blocked_by: ['Mudrex connected'], steps: [], balance: null }
  wrap(<StartDialog pv={pv} onClose={() => {}} onRecheck={() => {}} />)
  expect(screen.getByText(/Fix: Mudrex connected/)).toBeInTheDocument()
  expect(screen.queryByRole('checkbox')).not.toBeInTheDocument()
  expect(screen.getByRole('button', { name: /Start real bot/ })).toBeDisabled()
})

it('Connect Mudrex: popup with a password field; a saved secret is only shown masked', async () => {
  const qc = new QueryClient()
  qc.setQueryData(keys.mudrex(false), { connected: false, source: null, hint: null, saved_at: null, bot: { running: false, mode: null } })
  const { unmount } = render(<QueryClientProvider client={qc}><TooltipProvider><MudrexCard /></TooltipProvider></QueryClientProvider>)
  await userEvent.click(screen.getByRole('button', { name: /Connect Mudrex/ }))
  expect(screen.getByLabelText('API secret')).toHaveAttribute('type', 'password')
  expect(screen.getByRole('button', { name: /Check & save/ })).toBeDisabled()
  await userEvent.type(screen.getByLabelText('API secret'), 'x'.repeat(20))
  expect(screen.getByRole('button', { name: /Check & save/ })).toBeEnabled()
  unmount()
  const qc2 = new QueryClient()
  qc2.setQueryData(keys.mudrex(false), { connected: true, source: 'app', hint: '••••abcd', saved_at: null, bot: { running: false, mode: null } })
  qc2.setQueryData(keys.mudrex(true), { connected: true, source: 'app', hint: '••••abcd', saved_at: null, ok: true, balance: 2500, bot: { running: false, mode: null } })
  render(<QueryClientProvider client={qc2}><TooltipProvider><MudrexCard /></TooltipProvider></QueryClientProvider>)
  expect(screen.getByText('••••abcd')).toBeInTheDocument()
  expect(screen.queryByLabelText('API secret')).not.toBeInTheDocument()
  expect(screen.getByRole('button', { name: /Disconnect/ })).toBeInTheDocument()
})
