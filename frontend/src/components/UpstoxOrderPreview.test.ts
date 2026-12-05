import { roundTick, tickFor, upstoxPlan } from './UpstoxOrderPreview'

describe('NSE tick sizes', () => {
  it('follow the price bands', () => {
    expect(tickFor(100)).toBe(0.01)
    expect(tickFor(500)).toBe(0.05)
    expect(tickFor(3000)).toBe(0.1)
    expect(tickFor(25000)).toBe(5)
  })
  it('round prices to a valid tick', () => {
    expect(roundTick(500.03)).toBe(500.05)
    expect(roundTick(3000.04)).toBe(3000)
  })
})

describe('upstoxPlan', () => {
  it('works out entry, stop, target and money at risk', () => {
    const p = upstoxPlan({ price: 1000, qty: 5, stop_loss: 700, target: 1600 }, 990, { stop_loss_pct: 30, target_pct: 60 })
    expect(p).toMatchObject({ entry: 1000, stop: 700, target: 1600, required: 5000, maxLoss: -1500, gain: 3000, condition: 'above' })
  })
  it('falls back to the % settings when the signal has no stop / target', () => {
    const p = upstoxPlan({ price: 1000, qty: 1, stop_loss: undefined as unknown as number, target: undefined as unknown as number }, null, { stop_loss_pct: 10, target_pct: 20 })
    expect([p.stop, p.target]).toEqual([900, 1200])
  })
})
