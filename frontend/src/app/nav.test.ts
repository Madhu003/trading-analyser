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
    expect(parseHash('#/s/52w/whatever').key).toBe('s/52w/dashboard')
    expect(parseHash('#/s/unknown/x').key).toBe('home')
  })
  it('reads ?params', () => {
    expect(parseHash('#/s/52w/backtest?tab=trust').params).toEqual({ tab: 'trust' })
    expect(parseHash('#/holdings?tab=check').params.tab).toBe('check')
  })
  it('keeps old links working', () => {
    expect(parseHash('#/scanner').key).toBe('s/52w/dashboard')
    expect(parseHash('#/scanner').params.tab).toBe('candidates')
    expect(parseHash('#/dashboard').key).toBe('s/52w/dashboard')
    expect(parseHash('#/portfolio').params.tab).toBe('trades')
    expect(parseHash('#/ema-signal').key).toBe('s/ema/dashboard')
    expect(parseHash('#/tally').key).toBe('holdings')
  })
  it('maps old page ids of a system to the unified menu', () => {
    expect(parseHash('#/s/52w/overview').key).toBe('s/52w/dashboard')
    expect(parseHash('#/s/52w/signals').params.tab).toBe('candidates')
    expect(parseHash('#/s/52w/settings').key).toBe('s/52w/rules')
    expect(parseHash('#/s/ema/signal').key).toBe('s/ema/dashboard')
  })
  it('old Today / Autopilot / Positions links land on the merged Dashboard', () => {
    for (const old of ['today', 'autopilot', 'positions']) {
      expect(parseHash(`#/s/ema/${old}`).key).toBe('s/ema/dashboard')
      expect(parseHash(`#/s/crypto/${old}`).key).toBe('s/crypto/dashboard')
    }
    expect(parseHash('#/s/52w/today?tab=candidates').params.tab).toBe('candidates')
  })
  it('every system has exactly the same pages, in the same order', () => {
    for (const s of STRATEGIES) expect(s.pages.map((p) => p.id)).toEqual(['dashboard', 'backtest', 'rules'])
  })
  it('switching system keeps the page', () => {
    const [b, e] = STRATEGIES
    expect(switchHref(b, 'backtest')).toBe('#/s/52w/backtest')
    expect(switchHref(e, 'dashboard')).toBe('#/s/ema/dashboard')
  })
  it('builds links', () => {
    expect(href('books')).toBe('#/books')
    expect(systemHref('ema', 'signal')).toBe('#/s/ema/signal')
  })
})
