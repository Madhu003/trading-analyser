import { useEffect, useRef, useState } from 'react'
import { CandlestickSeries, HistogramSeries, LineSeries, LineStyle, LineType, createSeriesMarkers } from 'lightweight-charts'
import { COLORS, useChart } from './useChart'
import { num, pct } from '../format'

/**
 * Daily candles for one stock with:
 *  - dashed 52-week-high line (the breakout level)
 *  - volume bars
 *  - ▲ buy / ▼ sell markers for every backtest trade
 *  - for the selected trade (or today's signal): entry, initial SL, stop/TSL and target lines
 */
export default function StockChart({ symbol, trade, signal, onClose, defaultTf = 'weekly' }) {
  const [tf, setTf] = useState(defaultTf)
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const ref = useRef(null)

  useEffect(() => {
    let alive = true
    setData(null)
    setError('')
    fetch(`/api/chart/${encodeURIComponent(symbol)}?tf=${tf}`)
      .then(async (r) => {
        const body = await r.json()
        if (!r.ok) throw new Error(body.detail || `HTTP ${r.status}`)
        return body
      })
      .then((d) => alive && setData(d))
      .catch((e) => alive && setError(e.message))
    return () => { alive = false }
  }, [symbol, tf])

  useChart(ref, (chart) => {
    if (!data) return undefined
    const candles = chart.addSeries(CandlestickSeries, {
      upColor: COLORS.up, downColor: COLORS.down, borderVisible: false,
      wickUpColor: COLORS.up, wickDownColor: COLORS.down,
    })
    candles.setData(data.candles.map(({ volume, ...c }) => c))

    const high = chart.addSeries(LineSeries, {
      color: COLORS.warn, lineWidth: 1, lineStyle: LineStyle.Dashed, title: '52W high',
      lastValueVisible: false, priceLineVisible: false, crosshairMarkerVisible: false,
    })
    high.setData(data.high52)

    if (data.trail?.length) {
      const trail = chart.addSeries(LineSeries, {
        color: '#fb923c', lineWidth: 1, lineType: LineType.WithSteps, title: `${data.trail_bars}-bar low (TSL)`,
        lastValueVisible: false, priceLineVisible: false, crosshairMarkerVisible: false,
      })
      trail.setData(data.trail)
    }

    const vol = chart.addSeries(HistogramSeries, { priceScaleId: 'vol', priceFormat: { type: 'volume' }, lastValueVisible: false, priceLineVisible: false })
    vol.priceScale().applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } })
    vol.setData(data.candles.map((c) => ({
      time: c.time, value: c.volume,
      color: c.close >= c.open ? 'rgba(74,222,128,0.35)' : 'rgba(248,113,113,0.35)',
    })))

    // markers must sit on an existing bar: snap each date to the bar that contains it
    const times = data.candles.map((c) => c.time)
    const snap = (d) => {
      let lo = 0, hi = times.length - 1
      while (lo < hi) {
        const mid = (lo + hi) >> 1
        if (times[mid] < d) lo = mid + 1
        else hi = mid
      }
      return times[lo]
    }
    const markers = []
    data.trades.forEach((t) => {
      markers.push({ time: snap(t.entry_date), position: 'belowBar', color: COLORS.accent, shape: 'arrowUp', text: `B ${t.qty}` })
      if (t.exit_date) {
        markers.push({
          time: snap(t.exit_date), position: 'aboveBar', shape: 'arrowDown',
          color: t.pnl >= 0 ? COLORS.up : COLORS.down, text: `${t.remarks} ${pct(t.ret_pct)}`,
        })
      }
    })
    markers.sort((a, b) => (a.time < b.time ? -1 : a.time > b.time ? 1 : 0))
    createSeriesMarkers(candles, markers)

    const plan = trade || (signal && {
      entry_price: signal.price, initial_sl: signal.initial_sl, tsl: signal.tsl, target: signal.target,
    })
    if (plan) {
      const line = (price, color, title, style = LineStyle.Solid) =>
        price != null && candles.createPriceLine({ price, color, title, lineWidth: 1, lineStyle: style, axisLabelVisible: true })
      line(plan.entry_price, COLORS.accent, 'Entry')
      line(plan.initial_sl, COLORS.down, 'Initial SL', LineStyle.Dotted)
      if (plan.tsl != null) line(plan.tsl, COLORS.warn, 'TSL')
      line(plan.target, COLORS.up, 'Target', LineStyle.Dotted)
    }

    const ts = chart.timeScale()
    if (trade) {
      const end = trade.exit_date || data.candles[data.candles.length - 1].time
      const idx = (d) => data.candles.findIndex((c) => c.time >= d)
      const from = Math.max(0, idx(trade.entry_date) - 60)
      const to = Math.min(data.candles.length - 1, (idx(end) === -1 ? data.candles.length - 1 : idx(end)) + 40)
      ts.setVisibleLogicalRange({ from, to })
    } else {
      const span = data.timeframe === 'weekly' ? 156 : 260
      ts.setVisibleLogicalRange({ from: data.candles.length - span, to: data.candles.length + 5 })
    }
    return undefined
  }, [data, trade, signal])

  const tfButtons = (
    <div className="seg">
      {['weekly', 'daily'].map((x) => (
        <button key={x} className={tf === x ? 'active' : ''} onClick={() => setTf(x)}>{x === 'weekly' ? 'Weekly' : 'Daily'}</button>
      ))}
    </div>
  )

  return (
    <section className="panel">
      <div className="chart-head">
        <div>
          <h2>{symbol} {data && <span className="muted">· {data.name}</span>}</h2>
          {trade ? (
            <p className="muted small">
              Trade #{trade.sr}: bought {trade.qty} @ {num(trade.entry_price)} on {trade.entry_date}
              {trade.exit_date ? `, exited @ ${num(trade.exit_price)} on ${trade.exit_date}` : ', still open'}
              {' '}· {trade.remarks} · PNL {num(trade.pnl)} ({pct(trade.ret_pct)})
            </p>
          ) : (
            <p className="muted small">
              {tf === 'weekly' ? 'Weekly' : 'Daily'} candles · dashed yellow = prior 52-week high · orange steps = trailing stop
              (lowest low of {data?.trail_bars ?? 10} bars) · ▲ buy / ▼ sell from the backtest
            </p>
          )}
        </div>
        <div className="status">
          {tfButtons}
          {onClose && <button onClick={onClose}>Close</button>}
        </div>
      </div>
      {error && <div className="alert neg">{error}</div>}
      {!data && !error && <p className="muted">Loading chart…</p>}
      <div ref={ref} className="lw lw-tall" style={{ display: data ? 'block' : 'none' }} />
    </section>
  )
}
