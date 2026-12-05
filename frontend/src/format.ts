/** Number / date formatting for the UI (Indian grouping: ₹1,00,000). Every function accepts null / undefined -> "—". */
type Num = number | null | undefined

const inrFmt = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 })
const numFmt = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 })

/** ₹ amount, no decimals: 123456.7 -> "₹1,23,457" */
export const inr = (v: Num): string => (v == null ? '—' : `₹${inrFmt.format(v)}`)
/** Plain number, up to 2 decimals. */
export const num = (v: Num): string => (v == null ? '—' : numFmt.format(v))
/** Signed percent: 3.5 -> "+3.5%" */
export const pct = (v: Num): string => (v == null ? '—' : `${v > 0 ? '+' : ''}${numFmt.format(v)}%`)
/** Tailwind text colour for a signed value. */
export const tone = (v: Num): string => (v == null || v === 0 ? '' : v > 0 ? 'text-success' : 'text-destructive')
/** "2026-12-05T14:01:26+05:30" -> "2026-12-05 14:01" */
export const dateTime = (v: string | null | undefined): string => String(v || '').replace('T', ' ').slice(0, 16)
