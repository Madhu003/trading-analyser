import { dateTime, inr, num, pct, tone } from './format'

describe('format', () => {
  it('formats rupees with Indian grouping and no decimals', () => {
    expect(inr(123456.7)).toBe('₹1,23,457')
    expect(inr(-500)).toBe('₹-500')
    expect(inr(null)).toBe('—')
  })
  it('formats numbers and signed percents', () => {
    expect(num(1234.567)).toBe('1,234.57')
    expect(pct(3.5)).toBe('+3.5%')
    expect(pct(-2)).toBe('-2%')
    expect(pct(0)).toBe('0%')
    expect(pct(undefined)).toBe('—')
  })
  it('picks a colour for signed values', () => {
    expect(tone(1)).toBe('text-success')
    expect(tone(-1)).toBe('text-destructive')
    expect(tone(0)).toBe('')
    expect(tone(null)).toBe('')
  })
  it('shortens ISO times', () => {
    expect(dateTime('2026-12-05T14:01:26+05:30')).toBe('2026-12-05 14:01')
    expect(dateTime(null)).toBe('')
  })
})
