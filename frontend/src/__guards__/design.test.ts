/** Design-system guards: fail when a screen bypasses the shared formatters (see DESIGN.md). */
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'

const files = (dir: string): string[] =>
  readdirSync(dir).flatMap((n) => {
    const p = join(dir, n)
    return statSync(p).isDirectory() ? (n === '__guards__' || n === 'ui' ? [] : files(p)) : /\.tsx?$/.test(n) && !/\.test\./.test(n) ? [p] : []
  })
const src = files('src').map((f) => ({ f, s: readFileSync(f, 'utf8') }))
const lines = src.flatMap(({ f, s }) => s.split('\n').map((l, i) => ({ f, n: i + 1, l })))
const hits = (re: RegExp, skip?: RegExp) => lines.filter(({ l }) => re.test(l) && !(skip && skip.test(l))).map(({ f, n }) => `${f}:${n}`)

describe('design system', () => {
  it('shows every coloured P&L signed (pnlInr), never plain inr()', () => {
    const bad = lines.filter(({ l }) => [...l.matchAll(/tone\(([\w.?]+)\)/g)].some(([, e]) => l.includes(`inr(${e})`))).map(({ f, n }) => `${f}:${n}`)
    expect(bad).toEqual([])
  })
  it('never colours a number by comparing it with a benchmark', () => {
    expect(hits(/>=? [a-z_.]*benchmark[a-z_]* \? 'text-success'/)).toEqual([])
  })
  it('formats dates in IST only (no bare toLocale*String for dates)', () => {
    const bad = lines.filter(({ l }) => /toLocale(Date|Time)?String\(/.test(l) && /(dateStyle|month:|weekday:|hour:)/.test(l) && !/timeZone/.test(l)).map(({ f, n }) => `${f}:${n}`)
    expect(bad).toEqual([])
  })
  it('does not label times UTC', () => {
    expect(hits(/\bUTC\b/, /Date\.UTC|UTCTimestamp|lightweight|^\s*(\/\/|\*|\/\*)/)).toEqual([])
  })
})
