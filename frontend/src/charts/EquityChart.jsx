import { useRef, useState } from 'react'
import { AreaSeries, LineSeries, LineStyle } from 'lightweight-charts'
import { COLORS, inrPrice, useChart } from './useChart'
import { inr, pct } from '../format'

/** Strategy equity vs buy & hold (top pane) and drawdown % (bottom pane). */
export default function EquityChart({ curve }) {
  const ref = useRef(null)
  const [hover, setHover] = useState(null)

  useChart(ref, (chart) => {
    const eq = chart.addSeries(AreaSeries, {
      lineColor: COLORS.accent, topColor: 'rgba(56,189,248,0.35)', bottomColor: 'rgba(56,189,248,0.02)',
      lineWidth: 2, priceFormat: { type: 'custom', formatter: inrPrice }, title: 'Strategy',
    })
    const bench = chart.addSeries(LineSeries, {
      color: COLORS.bench, lineWidth: 1, lineStyle: LineStyle.Dashed,
      priceFormat: { type: 'custom', formatter: inrPrice }, title: 'Buy & hold',
    })
    const dd = chart.addSeries(AreaSeries, {
      lineColor: COLORS.down, topColor: 'rgba(248,113,113,0.05)', bottomColor: 'rgba(248,113,113,0.4)',
      lineWidth: 1, invertFilledArea: false, priceFormat: { type: 'custom', formatter: (v) => `${v.toFixed(1)}%` },
      title: 'Drawdown',
    }, 1)
    const bdd = chart.addSeries(LineSeries, {
      color: COLORS.bench, lineWidth: 1, lineStyle: LineStyle.Dotted,
      priceFormat: { type: 'custom', formatter: (v) => `${v.toFixed(1)}%` }, lastValueVisible: false,
    }, 1)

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
    <div>
      <div className="legend">
        <span><i className="sw strat" /> Strategy {p && inr(p.equity)}</span>
        <span><i className="sw bench" /> Buy &amp; hold {p && inr(p.benchmark)}</span>
        <span className="neg">Drawdown {p && pct(p.drawdown_pct)}</span>
        {p && <span className="muted">{p.date} · {p.open_positions} open positions · {Math.round(p.invested_pct)}% invested</span>}
      </div>
      <div ref={ref} className="lw lw-tall" />
    </div>
  )
}
