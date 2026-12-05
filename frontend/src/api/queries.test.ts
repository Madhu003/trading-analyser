import { keys, queryClient } from './queries'

describe('query keys', () => {
  it('never share a cache key (two different responses under one key blanked the app once)', () => {
    const fixed = Object.entries(keys).filter(([, v]) => Array.isArray(v)).map(([, v]) => JSON.stringify(v))
    expect(new Set(fixed).size).toBe(fixed.length)
    expect(JSON.stringify(keys.emaOptions)).not.toBe(JSON.stringify(keys.optionPositions))
  })
  it('separate books per mode and period', () => {
    expect(keys.books('2026-12-01', null, 'live')).not.toEqual(keys.books('2026-12-01', null, 'paper'))
    expect(keys.books(null, null)).toEqual(['books', 'live', '', ''])
  })
})

describe('freshness policy', () => {
  const q = queryClient.getDefaultOptions().queries!
  it('treats data as old at once and refetches on focus / reconnect', () => {
    expect(q.staleTime).toBe(0)
    expect(q.refetchOnWindowFocus).toBe(true)
    expect(q.refetchOnReconnect).toBe(true)
  })
  it('does not retry client errors but retries server errors twice', () => {
    const retry = q.retry as (n: number, e: { status?: number }) => boolean
    expect(retry(0, { status: 401 })).toBe(false)
    expect(retry(0, { status: 422 })).toBe(false)
    expect(retry(0, { status: 502 })).toBe(true)
    expect(retry(2, { status: 502 })).toBe(false)
  })
})
