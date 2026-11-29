import { useMemo, useState } from 'react'
import { inr } from '../format'

const W = 900, H = 280, PAD = { l: 70, r: 16, t: 12, b: 28 }

export default function EquityChart({ curve }) {
  const [hover, setHover] = useState(null)
  const pts = useMemo(() => {
    const step = Math.max(1, Math.floor(curve.length / 600))
    return curve.filter((_, i) => i % step === 0 || i === curve.length - 1)
  }, [curve])

  if (!pts.length) return null
  const vals = pts.flatMap((p) => [p.equity, p.benchmark]).filter((v) => v != null)
  const lo = Math.min(...vals), hi = Math.max(...vals)
  const x = (i) => PAD.l + (i / (pts.length - 1 || 1)) * (W - PAD.l - PAD.r)
  const y = (v) => PAD.t + (1 - (v - lo) / (hi - lo || 1)) * (H - PAD.t - PAD.b)
  const line = (k) => pts.map((p, i) => (p[k] == null ? '' : `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(p[k]).toFixed(1)}`)).join('')
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((t) => lo + t * (hi - lo))
  const years = pts.reduce((acc, p, i) => {
    const yr = p.date.slice(0, 4)
    if (!acc.length || acc[acc.length - 1].yr !== yr) acc.push({ yr, i })
    return acc
  }, [])

  const onMove = (e) => {
    const rect = e.currentTarget.getBoundingClientRect()
    const px = ((e.clientX - rect.left) / rect.width) * W
    const i = Math.round(((px - PAD.l) / (W - PAD.l - PAD.r)) * (pts.length - 1))
    setHover(i >= 0 && i < pts.length ? i : null)
  }
  const h = hover != null ? pts[hover] : null

  return (
    <div className="chart">
      <div className="legend">
        <span><i className="sw strat" /> Strategy</span>
        <span><i className="sw bench" /> Equal-weight buy &amp; hold</span>
        {h && (
          <span className="muted">
            {h.date} · Strategy {inr(h.equity)} · Buy &amp; hold {inr(h.benchmark)} · {h.open_positions} open
          </span>
        )}
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} onMouseMove={onMove} onMouseLeave={() => setHover(null)} role="img" aria-label="Equity curve">
        {ticks.map((t) => (
          <g key={t}>
            <line x1={PAD.l} x2={W - PAD.r} y1={y(t)} y2={y(t)} className="grid" />
            <text x={PAD.l - 8} y={y(t) + 4} textAnchor="end" className="axis">{inr(t)}</text>
          </g>
        ))}
        {years.map(({ yr, i }) => (
          <text key={yr} x={x(i)} y={H - 8} className="axis" textAnchor="middle">{yr}</text>
        ))}
        <path d={line('benchmark')} className="l-bench" />
        <path d={line('equity')} className="l-strat" />
        {h && (
          <g>
            <line x1={x(hover)} x2={x(hover)} y1={PAD.t} y2={H - PAD.b} className="cross" />
            <circle cx={x(hover)} cy={y(h.equity)} r="4" className="dot-strat" />
            {h.benchmark != null && <circle cx={x(hover)} cy={y(h.benchmark)} r="4" className="dot-bench" />}
          </g>
        )}
      </svg>
    </div>
  )
}
