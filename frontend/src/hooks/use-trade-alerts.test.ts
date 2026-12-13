import type { CryptoEvent, TrackedOrder } from '@/types/api'
import { cryptoAlert, orderAlert } from './use-trade-alerts'

const order = (o: Partial<TrackedOrder>): TrackedOrder => ({
  id: 1, time: '', mode: 'live', strategy: '52w', action: 'BUY', symbol: 'TCS', qty: 2, price: 4000, stop_loss: null, target: null,
  value: null, order_id: null, gtt_id: null, status: null, broker_status: null, synced_at: null, message: null,
  stage: 'sent', steps: [], done: 0, detail: null, position: null, ...o,
} as TrackedOrder)

describe('order alerts', () => {
  it('fill, stop-loss hit, failure; nothing when the stage is unchanged', () => {
    const sent = order({ stage: 'sent' })
    expect(orderAlert(sent, sent)).toBeNull()
    const filled = orderAlert(sent, order({ stage: 'holding', position: { id: 1, status: 'OPEN', pnl: null, fill_price: 4010, exit_price: null } }))
    expect(filled).toMatchObject({ kind: 'success', title: 'Order filled' })
    expect(filled?.description).toContain('BUY 2 TCS')
    const sl = orderAlert(order({ stage: 'holding' }), order({ stage: 'closed', detail: 'Stop Loss', position: { id: 1, status: 'CLOSED', pnl: -300, fill_price: 4010, exit_price: 3860 } }))
    expect(sl).toMatchObject({ kind: 'warning', title: 'Stop-loss hit: TCS' })
    expect(sl?.description).toContain('P&L')
    expect(orderAlert(sent, order({ stage: 'failed', detail: 'Insufficient funds', mode: 'paper' }))).toMatchObject({ kind: 'error', title: 'Order failed (paper): TCS' })
  })
})

describe('crypto alerts', () => {
  const ev = (message: string, level: CryptoEvent['level'] = 'trade'): CryptoEvent => ({ time: 't', level, symbol: 'BTCUSDT', message })
  it('stop-loss, open / close toast; errors (already in Activity) and plain signals do not', () => {
    expect(cryptoAlert(ev('DRY RUN stop-loss hit — P&L ₹-120'))?.kind).toBe('warning')
    expect(cryptoAlert(ev('LONG opened'))?.kind).toBe('success')
    expect(cryptoAlert(ev('Closed LONG on the opposite crossover'))?.kind).toBe('info')
    expect(cryptoAlert(ev('Mudrex refused', 'error'))).toBeNull()
    expect(cryptoAlert(ev('Placing LONG 0.01 @ market'))).toBeNull()
  })
})
