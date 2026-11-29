import { useRef, useState } from 'react'
import { AreaSeries, LineSeries, LineStyle } from 'lightweight-charts'
import { inrPrice, useChart } from './useChart'
import { inr, pct } from '../format'

/** Strategy equity vs buy & hold (top pane) and drawdown % (bottom pane). */
export default function EquityChart({ curve, height = 'h-[420px]' }) {
  const ref = useRef(null)
  const [hover, setHover] = useState(null)

  useChart(ref, (chart, c) => {
    const money = { type: 'custom', formatter: inrPrice }
    const percent = { type: 'custom', formatter: (v) => `${v.toFixed(1)}%` }
    const eq = chart.addSeries(AreaSeries, {
      lineColor: c.accent, topColor: `${c.accent}55`, bottomColor: `${c.accent}05`, lineWidth: 2, priceFormat: money, title: 'Strategy',
    })
    const bench = chart.addSeries(LineSeries, { color: c.bench, lineWidth: 1, lineStyle: LineStyle.Dashed, priceFormat: money, title: 'Buy & hold' })
    const dd = chart.addSeries(AreaSeries, {
      lineColor: c.down, topColor: `${c.down}10`, bottomColor: `${c.down}66`, lineWidth: 1, priceFormat: percent, title: 'Drawdown',
    }, 1)
    const bdd = chart.addSeries(LineSeries, { color: c.bench, lineWidth: 1, lineStyle: LineStyle.Dotted, priceFormat: percent, lastValueVisible: false }, 1)

    eq.setData(curve.map((p) => ({ time: p.date, value: p.equity })))
    bench.setData(curve.filter((p) => p.benchmark != null).map((p) => ({ time: p.date, value: p.benchmark })))
    dd.setData(curve.map((p) => ({ time: p.date, value: p.drawdown_pct ?? 0 })))
    bdd.setData(curve.filter((p) => p.benchmark_drawdown_pct != null).map((p) => ({ time: p.date, value: p.benchmark_drawdown_pct })))
    chart.panes()[1]?.setHeight(110)
    chart.timeScale().fitContent()

    const byDate = new Map(curve.map((p) => [p.date, p]))
    const onMove = (param) => {
      if (!param.time) return setHover(null)
      const key = typeof param.time === 'string' ? param.time
        : `${param.time.year}-${String(param.time.month).padStart(2, '0')}-${String(param.time.day).padStart(2, '0')}`
      setHover(byDate.get(key) || null)
    }
    chart.subscribeCrosshairMove(onMove)
    return () => chart.unsubscribeCrosshairMove(onMove)
  }, [curve])

  const p = hover || curve[curve.length - 1]
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs">
        <span className="flex items-center gap-1.5"><i className="h-0.5 w-3 bg-blue-400" /> Strategy {p && inr(p.equity)}</span>
        <span className="flex items-center gap-1.5"><i className="h-0.5 w-3 bg-violet-400" /> Buy &amp; hold {p && inr(p.benchmark)}</span>
        <span className="text-destructive">Drawdown {p && pct(p.drawdown_pct)}</span>
        {p && <span className="text-muted-foreground">{p.date} · {p.open_positions} open · {Math.round(p.invested_pct)}% invested</span>}
      </div>
      <div ref={ref} className={`w-full ${height}`} />
    </div>
  )
}
