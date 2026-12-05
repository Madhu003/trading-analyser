import { useRef, useState } from 'react'
import { CandlestickSeries, HistogramSeries, LineSeries, LineStyle, LineType, createSeriesMarkers, type SeriesMarker, type Time } from 'lightweight-charts'
import type { LedgerRow, Signal } from '@/types/api'
import { LuX } from 'react-icons/lu'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useChart } from './useChart'
import { useChart as useChartData } from '../api/queries'
import { num, pct } from '../format'

/**
 * Candles for one stock: dashed 52-week high, stepped trailing stop, volume, ▲ buy / ▼ sell markers
 * for every backtest trade, and entry / SL / TSL / target lines for the selected trade or signal.
 */
interface StockChartProps {
  symbol: string
  /** a backtest trade to zoom to and draw entry / SL / target lines for */
  trade?: LedgerRow | null
  /** or today's signal (its planned entry / SL / target) */
  signal?: Signal | null
  onClose?: () => void
  defaultTf?: 'weekly' | 'daily'
}

export default function StockChart({ symbol, trade, signal, onClose, defaultTf = 'weekly' }: StockChartProps) {
  const [tf, setTf] = useState<string>(defaultTf)
  const { data, error, isLoading } = useChartData(symbol, tf)
  const ref = useRef<HTMLDivElement>(null)

  useChart(ref, (chart, c) => {
    if (!data) return undefined
    const candles = chart.addSeries(CandlestickSeries, {
      upColor: c.up, downColor: c.down, borderVisible: false, wickUpColor: c.up, wickDownColor: c.down,
    })
    candles.setData(data.candles.map(({ volume, ...k }) => k))
    const quiet = { lastValueVisible: false, priceLineVisible: false, crosshairMarkerVisible: false }
    chart.addSeries(LineSeries, { color: c.warn, lineWidth: 1, lineStyle: LineStyle.Dashed, title: '52W high', ...quiet }).setData(data.high52)
    if (data.trail?.length) {
      chart.addSeries(LineSeries, { color: c.trail, lineWidth: 1, lineType: LineType.WithSteps, title: `${data.trail_bars}-bar low (TSL)`, ...quiet })
        .setData(data.trail)
    }
    const vol = chart.addSeries(HistogramSeries, { priceScaleId: 'vol', priceFormat: { type: 'volume' }, lastValueVisible: false, priceLineVisible: false })
    vol.priceScale().applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } })
    vol.setData(data.candles.map((k) => ({ time: k.time, value: k.volume, color: k.close >= k.open ? `${c.up}55` : `${c.down}55` })))

    // markers must sit on an existing bar: snap each date to the bar that contains it
    const times = data.candles.map((k) => k.time)
    const snap = (d: string): string => {
      let lo = 0, hi = times.length - 1
      while (lo < hi) { const mid = (lo + hi) >> 1; if (times[mid] < d) lo = mid + 1; else hi = mid }
      return times[lo]
    }
    const markers: SeriesMarker<Time>[] = []
    data.trades.forEach((t) => {
      if (!t.entry_date) return
      markers.push({ time: snap(t.entry_date), position: 'belowBar', color: c.accent, shape: 'arrowUp', text: `B ${t.qty}` })
      if (t.exit_date) markers.push({ time: snap(t.exit_date), position: 'aboveBar', shape: 'arrowDown', color: (t.pnl ?? 0) >= 0 ? c.up : c.down, text: `${t.remarks} ${pct(t.ret_pct)}` })
    })
    markers.sort((a, b) => (a.time < b.time ? -1 : a.time > b.time ? 1 : 0))
    createSeriesMarkers(candles, markers)

    const plan: { entry_price?: number | null; initial_sl?: number | null; tsl?: number | null; target?: number | null } | null =
      (trade as typeof plan) || (signal ? { entry_price: signal.price, initial_sl: signal.initial_sl, tsl: signal.tsl, target: signal.target } : null)
    if (plan) {
      const line = (price: number | null | undefined, color: string, title: string, style: LineStyle = LineStyle.Solid) =>
        price != null && candles.createPriceLine({ price, color, title, lineWidth: 1, lineStyle: style, axisLabelVisible: true })
      line(plan.entry_price, c.accent, 'Entry')
      line(plan.initial_sl, c.down, 'Initial SL', LineStyle.Dotted)
      if (plan.tsl != null) line(plan.tsl, c.warn, 'TSL')
      line(plan.target, c.up, 'Target', LineStyle.Dotted)
    }
    const ts = chart.timeScale()
    if (trade) {
      const idx = (d: string) => data.candles.findIndex((k) => k.time >= d)
      const end = trade.exit_date || data.candles[data.candles.length - 1].time
      const from = Math.max(0, idx(trade.entry_date || '') - 60)
      const to = Math.min(data.candles.length - 1, (idx(end) === -1 ? data.candles.length - 1 : idx(end)) + 40)
      ts.setVisibleLogicalRange({ from, to })
    } else {
      const span = data.timeframe === 'weekly' ? 156 : 260
      ts.setVisibleLogicalRange({ from: data.candles.length - span, to: data.candles.length + 5 })
    }
    return undefined
  }, [data, trade, signal])

  return (
    <Card>
      <CardHeader>
        <CardTitle>{symbol} {data && <span className="font-normal text-muted-foreground">· {data.name}</span>}</CardTitle>
        <CardDescription>
          {trade
            ? `Trade #${trade.sr}: bought ${trade.qty} @ ${num(trade.entry_price)} on ${trade.entry_date}${trade.exit_date ? `, sold @ ${num(trade.exit_price)} on ${trade.exit_date}` : ', still open'} · ${trade.remarks} · PNL ${num(trade.pnl)} (${pct(trade.ret_pct)})`
            : `${tf === 'weekly' ? 'Weekly' : 'Daily'} candles · dashed = prior 52-week high · steps = trailing stop (lowest low of ${data?.trail_bars ?? 10} bars) · ▲ buy ▼ sell`}
        </CardDescription>
        <CardAction className="flex items-center gap-2">
          <Tabs value={tf} onValueChange={setTf}>
            <TabsList><TabsTrigger value="weekly">Weekly</TabsTrigger><TabsTrigger value="daily">Daily</TabsTrigger></TabsList>
          </Tabs>
          {onClose && <Button variant="ghost" size="icon-sm" onClick={onClose} aria-label="Close chart"><LuX /></Button>}
        </CardAction>
      </CardHeader>
      <CardContent>
        {error && <Alert variant="destructive"><AlertDescription>{error.message}</AlertDescription></Alert>}
        {isLoading && <Skeleton className="h-[460px] w-full" />}
        <div ref={ref} className={`h-[460px] w-full ${data ? '' : 'hidden'}`} />
      </CardContent>
    </Card>
  )
}
