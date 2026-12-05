import { useRef } from 'react'
import { HistogramSeries, type HistogramData, type Time } from 'lightweight-charts'
import type { MonthRow } from '@/types/api'
import { useChart } from './useChart'

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

/** Monthly strategy returns as green / red bars. */
export default function MonthlyChart({ monthly }: { monthly: MonthRow[] }) {
  const ref = useRef<HTMLDivElement>(null)
  useChart(ref, (chart, c) => {
    const s = chart.addSeries(HistogramSeries, { priceFormat: { type: 'custom', formatter: (v: number) => `${v.toFixed(1)}%` }, title: 'Monthly %' })
    const data: HistogramData<Time>[] = []
    monthly.forEach((row) => MONTHS.forEach((m, i) => {
      const v = row[m as keyof MonthRow]
      if (typeof v !== 'number') return
      data.push({ time: `${row.year}-${String(i + 1).padStart(2, '0')}-01`, value: v, color: v >= 0 ? c.up : c.down })
    }))
    s.setData(data)
    chart.timeScale().fitContent()
  }, [monthly])
  return <div ref={ref} className="h-[220px] w-full" />
}
