import { Badge } from '@/components/ui/badge'
import { cn } from '@/lib/utils'

const TONES = {
  success: 'border-success/40 bg-success/10 text-success',
  warning: 'border-warning/40 bg-warning/10 text-warning',
  danger: 'border-destructive/40 bg-destructive/10 text-destructive',
  muted: '',
}

/** Outline badge in a semantic colour: success | warning | danger | muted */
export function ToneBadge({ tone = 'muted', className, children, ...props }) {
  return <Badge variant="outline" className={cn('gap-1 font-medium', TONES[tone], className)} {...props}>{children}</Badge>
}

const REMARK_TONE = { 'TGT Hit': 'success', 'TSL Hit': 'success', 'SL Hit': 'danger', 'Time Stop': 'warning', Open: 'muted' }
export function RemarkBadge({ remark }) {
  return <ToneBadge tone={REMARK_TONE[String(remark).replace(' (gap)', '')] || 'muted'}>{remark}</ToneBadge>
}
