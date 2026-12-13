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
// ── time: the whole app shows India Standard Time (IST), whatever the phone's own time zone is ──────────────────
export const IST = 'Asia/Kolkata'
const istFmt = new Intl.DateTimeFormat('en-CA', { timeZone: IST, year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
const istParts = (d: Date): Record<string, string> => Object.fromEntries(istFmt.formatToParts(d).map((p) => [p.type, p.value]))
const HAS_ZONE = /(Z|[+-]\d{2}:?\d{2})$/

/** A Date -> its IST calendar date, "2026-12-13" (never the UTC date: 00:00-05:30 IST is still "yesterday" in UTC). */
export const istDate = (d: Date = new Date()): string => { const p = istParts(d); return `${p.year}-${p.month}-${p.day}` }
/** Today's date in IST. */
export const istToday = (): string => istDate(new Date())
/** The hour of day (0-23) in IST. */
export const istHour = (d: Date = new Date()): number => Number(istParts(d).hour)
/**
 * "2026-12-13T05:00:00+00:00" (UTC) or "...+05:30" -> "2026-12-13 10:30" in IST. A timestamp without a zone
 * ("2026-12-05T14:01:26") is already IST (the server stamps IST); a bare date stays as it is.
 */
export const dateTime = (v: string | null | undefined): string => {
  const s = String(v || '')
  if (s.length > 10 && HAS_ZONE.test(s)) {
    const d = new Date(s)
    if (!Number.isNaN(d.getTime())) { const p = istParts(d); return `${p.year}-${p.month}-${p.day} ${p.hour}:${p.minute}` }
  }
  return s.replace('T', ' ').slice(0, 16)
}
/** "13 Dec 2026, 10:30 am" in IST (empty -> "—"). */
export const istStamp = (v: string | null | undefined): string => {
  if (!v) return '—'
  const s = String(v)
  const d = new Date(HAS_ZONE.test(s) || s.length <= 10 ? s : `${s}+05:30`)
  return Number.isNaN(d.getTime()) ? s : d.toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short', timeZone: IST })
}

/** "13 Dec, 10:31 am" in IST — compact, for list rows. */
export const istShort = (v: string | null | undefined): string => {
  if (!v) return '—'
  const s = String(v)
  const d = new Date(HAS_ZONE.test(s) || s.length <= 10 ? s : `${s}+05:30`)
  return Number.isNaN(d.getTime()) ? s : d.toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', timeZone: IST })
}
