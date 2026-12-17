import { useRef, useState } from 'react'
import { AreaSeries, LineSeries, LineStyle, type MouseEventParams, type PriceFormatCustom, type Time } from 'lightweight-charts'
import type { EquityPoint } from '@/types/api'
import { inrPrice, useChart } from './useChart'
import { inr, pct } from '../format'

/** Strategy equity vs buy & hold (top pane) and drawdown % (bottom pane). */
const usdPrice = (v: number): string => `$${Math.round(v).toLocaleString('en-US')}`
const usd = (v: number | null | undefined): string => (v == null ? '—' : `$${Math.round(v).toLocaleString('en-US')}`)

export default function EquityChart({ curve, height = 'h-[420px]', currency = 'INR' }: { curve: EquityPoint[]; height?: string; currency?: 'INR' | 'USD' }) {
  const fmtPrice = currency === 'USD' ? usdPrice : inrPrice
  const fmtMoney = currency === 'USD' ? usd : inr
  const ref = useRef<HTMLDivElement>(null)
  const [hover, setHover] = useState<EquityPoint | null>(null)

  useChart(ref, (chart, c) => {
    const money: PriceFormatCustom = { type: 'custom', minMove: 1, formatter: fmtPrice }
    const percent: PriceFormatCustom = { type: 'custom', minMove: 0.01, formatter: (v: number) => `${v.toFixed(1)}%` }
    const eq = chart.addSeries(AreaSeries, {
      lineColor: c.accent, topColor: `${c.accent}55`, bottomColor: `${c.accent}05`, lineWidth: 2, priceFormat: money, title: 'Strategy',
    })
    const bench = chart.addSeries(LineSeries, { color: c.bench, lineWidth: 1, lineStyle: LineStyle.Dashed, priceFormat: money, title: 'Buy & hold' })
    const dd = chart.addSeries(AreaSeries, {
      lineColor: c.down, topColor: `${c.down}10`, bottomColor: `${c.down}66`, lineWidth: 1, priceFormat: percent, title: 'Drawdown',
    }, 1)
    const bdd = chart.addSeries(LineSeries, { color: c.bench, lineWidth: 1, lineStyle: LineStyle.Dotted, priceFormat: percent, lastValueVisible: false }, 1)

    eq.setData(curve.map((p) => ({ time: p.date, value: p.equity })))
    bench.setData(curve.filter((p) => p.benchmark != null).map((p) => ({ time: p.date, value: p.benchmark as number })))
    dd.setData(curve.map((p) => ({ time: p.date, value: p.drawdown_pct ?? 0 })))
    bdd.setData(curve.filter((p) => p.benchmark_drawdown_pct != null).map((p) => ({ time: p.date, value: p.benchmark_drawdown_pct as number })))
    chart.panes()[1]?.setHeight(110)
    chart.timeScale().fitContent()

    const byDate = new Map(curve.map((p) => [p.date, p]))
    const onMove = (param: MouseEventParams<Time>) => {
      if (!param.time) return setHover(null)
      const t = param.time
      const key = typeof t === 'string' ? t : typeof t === 'number' ? new Date(t * 1000).toISOString().slice(0, 10)
        : `${t.year}-${String(t.month).padStart(2, '0')}-${String(t.day).padStart(2, '0')}`
      setHover(byDate.get(key) || null)
    }
    chart.subscribeCrosshairMove(onMove)
    return () => chart.unsubscribeCrosshairMove(onMove)
  }, [curve, fmtPrice])

  const p = hover || curve[curve.length - 1]
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs">
        <span className="flex items-center gap-1.5"><i className="h-0.5 w-3 bg-blue-400" /> Strategy {p && fmtMoney(p.equity)}</span>
        <span className="flex items-center gap-1.5"><i className="h-0.5 w-3 bg-violet-400" /> Buy &amp; hold {p && fmtMoney(p.benchmark)}</span>
        <span className="text-destructive">Drawdown {p && pct(p.drawdown_pct)}</span>
        {p && <span className="text-muted-foreground">{p.date} · {p.open_positions ?? 0} open · {Math.round(p.invested_pct ?? 0)}% invested</span>}
      </div>
      <div ref={ref} className={`w-full ${height}`} />
    </div>
  )
}
