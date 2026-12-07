import { describe, expect, it } from 'vitest'
import { parseHash } from '../app/nav'
import { gainPct, share } from './WealthPage'

describe('wealth page', () => {
  it('has its own menu route', () => {
    const r = parseHash('#/wealth')
    expect(r.key).toBe('wealth')
    expect(r.label).toBe('Family wealth')
  })
  it('shares of the total', () => {
    expect(share(25, 100)).toBe(25)
    expect(share(5, 0)).toBe(0)
  })
  it('gain on what was invested', () => {
    expect(gainPct({ total: 110, invested: 100 })).toBeCloseTo(10)
    expect(gainPct({ total: 50, invested: 0 })).toBeNull()
  })
})

describe('compact money', () => {
  it('uses lakh and crore', async () => {
    const { compact } = await import('./WealthPage')
    expect(compact(1234567)).toBe('₹12.35 L')
    expect(compact(25_000_000)).toBe('₹2.50 Cr')
    expect(compact(5000)).toBe('₹5,000')
  })
})
