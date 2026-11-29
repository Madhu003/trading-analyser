import { useEffect } from 'react'
import { useTheme } from 'next-themes'
import { createChart, ColorType, CrosshairMode, LineStyle } from 'lightweight-charts'

const PALETTE = {
  dark: { text: '#a1a1aa', grid: 'rgba(63,63,70,0.45)', border: '#3f3f46', up: '#34d399', down: '#f87171',
    accent: '#60a5fa', bench: '#a78bfa', warn: '#fbbf24', trail: '#fb923c' },
  light: { text: '#52525b', grid: 'rgba(212,212,216,0.7)', border: '#d4d4d8', up: '#059669', down: '#dc2626',
    accent: '#2563eb', bench: '#7c3aed', warn: '#d97706', trail: '#ea580c' },
}

/** Colours for the current theme (charts can't read CSS oklch variables directly). */
export function useChartColors() {
  const { resolvedTheme } = useTheme()
  return PALETTE[resolvedTheme === 'light' ? 'light' : 'dark']
}

/**
 * Tutorial pattern (tradingview.github.io/lightweight-charts/tutorials/react/simple):
 * create the chart in an effect, build series, remove the chart on cleanup.
 * Re-created when data or theme changes. `build(chart, colors)` may return a cleanup.
 */
export function useChart(containerRef, build, deps) {
  const colors = useChartColors()
  useEffect(() => {
    if (!containerRef.current) return undefined
    const chart = createChart(containerRef.current, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: 'transparent' },
        textColor: colors.text,
        fontFamily: "'Geist Variable', system-ui, sans-serif",
        panes: { separatorColor: colors.border },
      },
      grid: { vertLines: { color: colors.grid }, horzLines: { color: colors.grid } },
      rightPriceScale: { borderColor: colors.border },
      timeScale: { borderColor: colors.border },
      crosshair: { mode: CrosshairMode.Normal, vertLine: { style: LineStyle.Dashed }, horzLine: { style: LineStyle.Dashed } },
      localization: { locale: 'en-IN' },
    })
    const extra = build(chart, colors)
    return () => {
      if (typeof extra === 'function') extra()
      chart.remove()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, colors])
}

export const inrPrice = (v) => `₹${Math.round(v).toLocaleString('en-IN')}`
