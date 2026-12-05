import type * as React from 'react'
import { Badge } from '@/components/ui/badge'
import { cn } from '@/lib/utils'

export type Tone = 'success' | 'warning' | 'danger' | 'muted'

const TONES: Record<Tone, string> = {
  success: 'border-success/40 bg-success/10 text-success',
  warning: 'border-warning/40 bg-warning/10 text-warning',
  danger: 'border-destructive/40 bg-destructive/10 text-destructive',
  muted: '',
}

/** Outline badge in a semantic colour: success | warning | danger | muted */
export function ToneBadge({ tone = 'muted', className, children, ...props }: React.ComponentProps<typeof Badge> & { tone?: Tone }) {
  return <Badge variant="outline" className={cn('gap-1 font-medium', TONES[tone], className)} {...props}>{children}</Badge>
}

const REMARK_TONE: Record<string, Tone> = { 'TGT Hit': 'success', 'TSL Hit': 'success', 'SL Hit': 'danger', 'Time Stop': 'warning', Open: 'muted' }
export function RemarkBadge({ remark }: { remark: string }) {
  return <ToneBadge tone={REMARK_TONE[String(remark).replace(' (gap)', '')] || 'muted'}>{remark}</ToneBadge>
}
