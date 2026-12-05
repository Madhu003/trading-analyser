import { href, parseHash, systemHref } from './nav'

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
    expect(parseHash('#/s/52w/whatever').key).toBe('s/52w/overview')
    expect(parseHash('#/s/unknown/x').key).toBe('home')
  })
  it('reads ?params', () => {
    expect(parseHash('#/s/52w/backtest?tab=trust').params).toEqual({ tab: 'trust' })
    expect(parseHash('#/holdings?tab=check').params.tab).toBe('check')
  })
  it('keeps old links working', () => {
    expect(parseHash('#/scanner').key).toBe('s/52w/signals')
    expect(parseHash('#/dashboard').key).toBe('s/52w/overview')
    expect(parseHash('#/portfolio').params.tab).toBe('trades')
    expect(parseHash('#/ema-signal').key).toBe('s/ema/signal')
    expect(parseHash('#/tally').key).toBe('holdings')
  })
  it('builds links', () => {
    expect(href('books')).toBe('#/books')
    expect(systemHref('ema', 'signal')).toBe('#/s/ema/signal')
  })
})
