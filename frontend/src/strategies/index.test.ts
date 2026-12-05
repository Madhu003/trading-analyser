import { STRATEGIES, strategyById, strategyName } from './index'

describe('strategy registry', () => {
  it('has unique systems and pages, each with a component', () => {
    const ids = STRATEGIES.map((s) => s.id)
    expect(new Set(ids).size).toBe(ids.length)
    for (const s of STRATEGIES) {
      const pages = s.pages.map((p) => p.id)
      expect(new Set(pages).size).toBe(pages.length)
      expect(s.pages.length).toBeGreaterThan(0)
      for (const p of s.pages) expect(typeof p.component === 'function' || typeof p.component === 'object').toBe(true)
    }
  })
  it('looks systems up by id', () => {
    expect(strategyById('ema')?.short).toBe('EMA')
    expect(strategyName('52w')).toBe('52-week breakout')
    expect(strategyName('other')).toBe('Other')
    expect(strategyName(null)).toBe('Other')
  })
})
