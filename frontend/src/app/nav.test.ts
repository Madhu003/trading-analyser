import { STRATEGIES } from '../strategies'
import { href, parseHash, switchHref, systemHref } from './nav'

describe('routes', () => {
  it('parses app pages and defaults to home', () => {
    expect(parseHash('#/orders').key).toBe('orders')
    expect(parseHash('').key).toBe('home')
    expect(parseHash('#/no-such-page').key).toBe('home')
  })
  it('parses system pages, falling back to the first page of a system', () => {
    const r = parseHash('#/s/ema/backtest')
    expect(r.key).toBe('s/ema/backtest')
    expect(r.strategy?.id).toBe('ema')
    expect(r.page?.label).toBe('Backtest')
    expect(parseHash('#/s/52w/whatever').key).toBe('s/52w/today')
    expect(parseHash('#/s/unknown/x').key).toBe('home')
  })
  it('reads ?params', () => {
    expect(parseHash('#/s/52w/backtest?tab=trust').params).toEqual({ tab: 'trust' })
    expect(parseHash('#/holdings?tab=check').params.tab).toBe('check')
  })
  it('keeps old links working', () => {
    expect(parseHash('#/scanner').key).toBe('s/52w/today')
    expect(parseHash('#/scanner').params.tab).toBe('candidates')
    expect(parseHash('#/dashboard').key).toBe('s/52w/today')
    expect(parseHash('#/portfolio').params.tab).toBe('trades')
    expect(parseHash('#/ema-signal').key).toBe('s/ema/today')
    expect(parseHash('#/tally').key).toBe('holdings')
  })
  it('maps old page ids of a system to the unified menu', () => {
    expect(parseHash('#/s/52w/overview').key).toBe('s/52w/today')
    expect(parseHash('#/s/52w/signals').params.tab).toBe('candidates')
    expect(parseHash('#/s/52w/settings').key).toBe('s/52w/rules')
    expect(parseHash('#/s/ema/signal').key).toBe('s/ema/today')
  })
  it('every system has the same core pages, in the same order', () => {
    for (const s of STRATEGIES) {
      const ids = s.pages.map((p) => p.id).filter((id) => id !== 'autopilot')
      expect(ids).toEqual(['today', 'positions', 'backtest', 'rules'])
      if (s.id !== 'crypto') expect(s.pages.some((p) => p.id === 'autopilot')).toBe(true)   // 52W weekly plan, EMA day plan; crypto's bot lives on Today
    }
  })
  it('switching system keeps the page when the other system has it', () => {
    const [b, e] = STRATEGIES
    expect(switchHref(b, 'backtest')).toBe('#/s/52w/backtest')
    expect(switchHref(b, 'autopilot')).toBe('#/s/52w/autopilot')
    expect(switchHref(e, 'autopilot')).toBe('#/s/ema/autopilot')
  })
  it('builds links', () => {
    expect(href('books')).toBe('#/books')
    expect(systemHref('ema', 'signal')).toBe('#/s/ema/signal')
  })
})
