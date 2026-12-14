import { describe, expect, it } from 'vitest'
import type { EmaSettings } from '@/types/api'
import { suggestName } from './SavedConfigs'

const settings = { fast: 9, slow: 21, timeframe: '30m', stop_loss_pct: 0.5, target_pct: 0 } as unknown as EmaSettings

describe('suggestName', () => {
  it('names a single stock backtest by its symbol and rules', () => {
    const n = suggestName({ settings, stocks: [{ key: 'k', symbol: 'TCS' }], results: {} })
    expect(n).toMatch(/^TCS · 9\/21 · 30m · SL 0\.5% · \d{1,2} \w{3}$/)   // target 0 = off is left out
  })
  it('uses the list name for many stocks and stays within 60 characters', () => {
    const stocks = Array.from({ length: 100 }, (_, i) => ({ key: `k${i}`, symbol: `S${i}` }))
    const n = suggestName({ settings, stocks, results: {} }, 'NIFTY 100')
    expect(n).toContain('NIFTY 100 (100)')
    expect(n.length).toBeLessThanOrEqual(60)
  })
})
