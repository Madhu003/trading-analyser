const inrFmt = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 })
const numFmt = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 })

export const inr = (v) => (v == null ? '—' : `₹${inrFmt.format(v)}`)
export const num = (v) => (v == null ? '—' : numFmt.format(v))
export const pct = (v) => (v == null ? '—' : `${v > 0 ? '+' : ''}${numFmt.format(v)}%`)
export const tone = (v) => (v == null || v === 0 ? '' : v > 0 ? 'pos' : 'neg')
