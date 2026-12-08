import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { TooltipProvider } from '@/components/ui/tooltip'
import SettingsPanel from './SettingsPanel'
import type { ComponentProps } from 'react'
import type { BreakoutSettings } from '@/types/api'

const base = {
  capital: 100000, sizing_mode: 'fixed_amount', capital_per_stock: 5000, risk_per_trade_pct: 2, stop_loss_pct: 30, target_pct: 60,
  max_position_pct: 10, max_open_positions: 20, cost_per_side_pct: 0.1, timeframe: 'weekly', lookback_bars: 52, signal_price: 'high',
  near_high_tolerance_pct: 0, trail_bars: 10, target_action: 'exit', same_bar_rule: 'stop_first', time_stop_days: 0,
  time_stop_min_gain_pct: null, market_filter: 'off', market_ema_days: 200, trend_filter: false, min_volume_ratio: 0, volume_avg_bars: 20,
  min_price: 0, min_turnover_cr: 0, atr_stop_mult: 0, trail_mode: 'low', trail_ema_days: 50, trail_pct: 15,
  backtest_start: '2018-01-01', backtest_end: '', data_source: 'upstox', symbols: [],
  max_order_value: 6000, max_orders_per_day: 10, price_tolerance_pct: 2, duplicate_window_min: 10, max_option_order_value: 15000, max_option_lots: 2,
} as BreakoutSettings

const Panel = (p: ComponentProps<typeof SettingsPanel>) => <TooltipProvider><SettingsPanel {...p} /></TooltipProvider>

describe('SettingsPanel rule sets', () => {
  it('"Best tested" switches to the EMA-50 exit with no fixed target', async () => {
    const onChange = vi.fn()
    render(<Panel values={base} onChange={onChange} onRun={() => {}} running={false} />)
    await userEvent.click(screen.getByRole('button', { name: /Best tested/ }))
    const v = onChange.mock.calls[0][0] as BreakoutSettings
    expect([v.trail_mode, v.trail_ema_days, v.target_action, v.market_filter]).toEqual(['ema', 50, 'hold', 'off'])
    expect(v.stop_loss_pct).toBe(30)
  })

  it('shows only the inputs the chosen exit needs', () => {
    const { rerender } = render(<Panel values={base} onChange={() => {}} onRun={() => {}} running={false} />)
    expect(screen.getByText(/Trailing SL bars/)).toBeInTheDocument()
    expect(screen.queryByText(/Exit below EMA/)).not.toBeInTheDocument()
    rerender(<Panel values={{ ...base, trail_mode: 'ema', target_action: 'hold' }} onChange={() => {}} onRun={() => {}} running={false} />)
    expect(screen.getByText(/Exit below EMA/)).toBeInTheDocument()
    expect(screen.queryByText(/Trailing SL bars/)).not.toBeInTheDocument()
    expect(screen.queryByText(/^Target %/)).not.toBeInTheDocument()
  })
})
