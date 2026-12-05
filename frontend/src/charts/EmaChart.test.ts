import { chartTime } from './EmaChart'

describe('chartTime', () => {
  it('keeps days as business-day strings', () => {
    expect(chartTime('2026-12-04')).toBe('2026-12-04')
  })
  it('turns IST wall-clock times into seconds shown as-is on the axis', () => {
    expect(chartTime('2026-12-04T09:15')).toBe(Date.UTC(2026, 11, 4, 9, 15) / 1000)
  })
})
