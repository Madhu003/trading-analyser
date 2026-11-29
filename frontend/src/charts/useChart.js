import { useEffect } from 'react'
import { createChart, ColorType, CrosshairMode, LineStyle } from 'lightweight-charts'

export const COLORS = {
  text: '#94a3b8',
  grid: 'rgba(51, 65, 85, 0.5)',
  border: '#334155',
  up: '#4ade80',
  down: '#f87171',
  accent: '#38bdf8',
  bench: '#a78bfa',
  warn: '#facc15',
}

const BASE = {
  autoSize: true,
  layout: {
    background: { type: ColorType.Solid, color: 'transparent' },
    textColor: COLORS.text,
    fontFamily: 'system-ui, -apple-system, sans-serif',
    panes: { separatorColor: COLORS.border },
  },
  grid: { vertLines: { color: COLORS.grid }, horzLines: { color: COLORS.grid } },
  rightPriceScale: { borderColor: COLORS.border },
  timeScale: { borderColor: COLORS.border },
  crosshair: { mode: CrosshairMode.Normal, vertLine: { style: LineStyle.Dashed }, horzLine: { style: LineStyle.Dashed } },
  localization: { locale: 'en-IN' },
}

/**
 * Tutorial pattern (tradingview.github.io/lightweight-charts/tutorials/react/simple):
 * create the chart in an effect, build series, remove the chart on cleanup.
 * `build(chart)` may return an extra cleanup function.
 */
export function useChart(containerRef, build, deps, options = {}) {
  useEffect(() => {
    if (!containerRef.current) return undefined
    const chart = createChart(containerRef.current, {
      ...BASE,
      ...options,
      layout: { ...BASE.layout, ...(options.layout || {}) },
    })
    const extra = build(chart)
    return () => {
      if (typeof extra === 'function') extra()
      chart.remove()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)
}

export const inrPrice = (v) => `₹${Math.round(v).toLocaleString('en-IN')}`
