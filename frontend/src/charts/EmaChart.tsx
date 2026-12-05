import { useRef, useState } from 'react'
import { CandlestickSeries, LineSeries, createSeriesMarkers, type MouseEventParams, type SeriesMarker, type Time, type UTCTimestamp } from 'lightweight-charts'
import type { EmaCandle, EmaTrade } from '@/types/api'
import { useChart } from './useChart'
import { num } from '../format'

/** '2026-12-04T15:15' (IST wall clock) -> seconds, shown as-is on the axis; '2026-12-04' stays a business day. */
export const chartTime = (t: string): Time => {
  if (!t.includes('T')) return t
  const [d, hm] = t.split('T')
  const [y, m, day] = d.split('-').map(Number)
  const [h, mi] = hm.split(':').map(Number)
  return (Date.UTC(y, m - 1, day, h, mi) / 1000) as UTCTimestamp
}

/**
 * Candles with the fast / slow EMA. Markers: crossovers (signal page) or trade entries / exits (backtest).
 * trades: [{ side, entry_time, exit_time, net_pnl }]
 */
interface EmaChartProps {
  candles: EmaCandle[]
  /** backtest trades to mark (omit to mark crossovers instead) */
  trades?: Pick<EmaTrade, 'side' | 'entry_time' | 'exit_time' | 'net_pnl'>[]
  fast?: number
  slow?: number
  height?: string
}

export default function EmaChart({ candles, trades, fast = 9, slow = 21, height = 'h-[380px] md:h-[460px]' }: EmaChartProps) {
  const ref = useRef<HTMLDivElement>(null)
  const [hover, setHover] = useState<EmaCandle | null>(null)

  useChart(ref, (chart, c) => {
    const intraday = candles[0]?.time?.includes('T')
    chart.applyOptions({ timeScale: { timeVisible: intraday, secondsVisible: false } })
    const series = chart.addSeries(CandlestickSeries, {
      upColor: c.up, downColor: c.down, wickUpColor: c.up, wickDownColor: c.down, borderVisible: false,
    })
    const ef = chart.addSeries(LineSeries, { color: c.warn, lineWidth: 2, title: `EMA ${fast}`, priceLineVisible: false })
    const es = chart.addSeries(LineSeries, { color: c.accent, lineWidth: 2, title: `EMA ${slow}`, priceLineVisible: false })
    series.setData(candles.map((k) => ({ time: chartTime(k.time), open: k.open, high: k.high, low: k.low, close: k.close })))
    ef.setData(candles.map((k) => ({ time: chartTime(k.time), value: k.ema_fast })))
    es.setData(candles.map((k) => ({ time: chartTime(k.time), value: k.ema_slow })))

    const known = new Set(candles.map((k) => k.time))
    let markers: SeriesMarker<Time>[]
    if (trades) {
      markers = trades.flatMap((t) => {
        const long = t.side === 'LONG'
        const out: SeriesMarker<Time>[] = []
        if (known.has(t.entry_time)) {
          out.push({ time: chartTime(t.entry_time), position: long ? 'belowBar' : 'aboveBar', shape: long ? 'arrowUp' : 'arrowDown',
            color: long ? c.up : c.down, text: long ? 'L' : 'S' })
        }
        if (t.exit_time && known.has(t.exit_time)) {
          out.push({ time: chartTime(t.exit_time), position: long ? 'aboveBar' : 'belowBar', shape: 'circle',
            color: t.net_pnl >= 0 ? c.up : c.down, text: '' })
        }
        return out
      })
    } else {
      markers = candles.filter((k) => k.cross).map((k) => ({
        time: chartTime(k.time), position: k.cross > 0 ? 'belowBar' : 'aboveBar', shape: k.cross > 0 ? 'arrowUp' : 'arrowDown',
        color: k.cross > 0 ? c.up : c.down, text: k.cross > 0 ? 'Bull' : 'Bear',
      }))
    }
    markers.sort((a, b) => (String(a.time) > String(b.time) ? 1 : String(a.time) < String(b.time) ? -1 : 0))
    createSeriesMarkers(series, markers)
    chart.timeScale().fitContent()

    const byTime = new Map<string | number, EmaCandle>(candles.map((k) => [chartTime(k.time) as string | number, k]))
    const onMove = (param: MouseEventParams<Time>) => {
      if (!param.time) return setHover(null)
      const key = typeof param.time === 'object'
        ? `${param.time.year}-${String(param.time.month).padStart(2, '0')}-${String(param.time.day).padStart(2, '0')}`
        : param.time
      setHover(byTime.get(key as string | number) || null)
    }
    chart.subscribeCrosshairMove(onMove)
    return () => chart.unsubscribeCrosshairMove(onMove)
  }, [candles, trades, fast, slow])

  const k = hover || candles[candles.length - 1]
  return (
    <div className="space-y-2">
      {k && (
        <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs tabular-nums">
          <span className="text-muted-foreground">{k.time.replace('T', ' ')}</span>
          <span>O {num(k.open)} H {num(k.high)} L {num(k.low)} C {num(k.close)}</span>
          <span className="flex items-center gap-1.5"><i className="h-0.5 w-3 bg-amber-400" /> EMA {fast} {num(k.ema_fast)}</span>
          <span className="flex items-center gap-1.5"><i className="h-0.5 w-3 bg-blue-400" /> EMA {slow} {num(k.ema_slow)}</span>
        </div>
      )}
      <div ref={ref} className={`w-full ${height}`} />
    </div>
  )
}
