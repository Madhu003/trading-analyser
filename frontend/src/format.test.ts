import { dateTime, inr, istDate, istHour, istStamp, num, pct, pnlInr, price, tone } from './format'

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

describe('IST time', () => {
  it('converts UTC / offset timestamps to IST and keeps zone-less ones', () => {
    expect(dateTime('2026-12-13T05:00:00+00:00')).toBe('2026-12-13 10:30')
    expect(dateTime('2026-12-13T23:45:00Z')).toBe('2026-12-14 05:15')
    expect(dateTime('2026-12-05T14:01:26+05:30')).toBe('2026-12-05 14:01')
    expect(dateTime('2026-12-05T14:01:26')).toBe('2026-12-05 14:01')
    expect(dateTime('2026-12-05')).toBe('2026-12-05')
    expect(dateTime(null)).toBe('')
  })
  it('uses the IST date, not the UTC one', () => {
    expect(istDate(new Date('2026-12-12T20:00:00Z'))).toBe('2026-12-13')   // 01:30 IST next day
    expect(istHour(new Date('2026-12-13T04:30:00Z'))).toBe(10)
  })
  it('formats a stamp in IST', () => {
    expect(istStamp('2026-12-13T05:00:00+00:00')).toMatch(/13 Dec 2026, 10:30 am/i)
  })
})

describe('pnlInr', () => {
  it('signs and uses 2 decimals', () => {
    expect(pnlInr(1.5)).toBe('+₹1.50')
    expect(pnlInr(-16.234)).toBe('-₹16.23')
    expect(pnlInr(0)).toBe('₹0.00')
    expect(pnlInr(123456.7)).toBe('+₹1,23,456.70')
    expect(pnlInr(null)).toBe('—')
  })
})

describe('price', () => {
  it('keeps precision that fits the size', () => {
    expect(price(48165.274)).toBe('48,165.27')
    expect(price(188.25)).toBe('188.25')
    expect(price(0.2725)).toBe('0.2725')
    expect(price('0.27')).toBe('0.27')
    expect(price(0.00001234)).toBe('0.00001234')
    expect(price(null)).toBe('—')
  })
})
