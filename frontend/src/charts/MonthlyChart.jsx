import { useRef } from 'react'
import { HistogramSeries } from 'lightweight-charts'
import { COLORS, useChart } from './useChart'

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

/** Monthly strategy returns as green/red bars. */
export default function MonthlyChart({ monthly }) {
  const ref = useRef(null)
  useChart(ref, (chart) => {
    const s = chart.addSeries(HistogramSeries, {
      priceFormat: { type: 'custom', formatter: (v) => `${v.toFixed(1)}%` }, title: 'Monthly %',
    })
    const data = []
    monthly.forEach((row) => MONTHS.forEach((m, i) => {
      const v = row[m]
      if (v == null) return
      data.push({ time: `${row.year}-${String(i + 1).padStart(2, '0')}-01`, value: v, color: v >= 0 ? COLORS.up : COLORS.down })
    }))
    s.setData(data)
    chart.timeScale().fitContent()
  }, [monthly])
  return <div ref={ref} className="lw lw-short" />
}
