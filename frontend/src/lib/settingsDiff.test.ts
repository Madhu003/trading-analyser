import { changedSettings } from './settingsDiff'

describe('changedSettings', () => {
  it('compares numbers as numbers (form strings vs saved numbers)', () => {
    expect(changedSettings({ capital: '200000', fast: 9 }, { capital: 200000, fast: 9 })).toEqual([])
    expect(changedSettings({ capital: 300000, fast: 9 }, { capital: 200000, fast: 9 })).toEqual(['capital'])
  })
  it('treats blank and missing as the same', () => {
    expect(changedSettings({ backtest_end: '' }, { backtest_end: null })).toEqual([])
  })
  it('compares lists by content and booleans strictly', () => {
    expect(changedSettings({ symbols: ['TCS'] }, { symbols: ['TCS'] })).toEqual([])
    expect(changedSettings({ symbols: ['TCS', 'INFY'] }, { symbols: ['TCS'] })).toEqual(['symbols'])
    expect(changedSettings({ intraday_squareoff: false }, { intraday_squareoff: true })).toEqual(['intraday_squareoff'])
  })
  it('only checks the given keys and keys the result knows', () => {
    expect(changedSettings({ a: 1, b: 2 }, { a: 5, b: 9 }, ['b'])).toEqual(['b'])
    expect(changedSettings({ new_field: 1 }, {})).toEqual([])
  })
  it('handles nothing to compare', () => {
    expect(changedSettings(null, { a: 1 })).toEqual([])
  })
})
