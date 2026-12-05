import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { cn } from '@/lib/utils'
import Info from './Info'

/** KPI card: label (+ⓘ), big value, small note. Optional href makes it a link. */
import type { ComponentType, ReactNode } from 'react'

interface StatProps {
  label: ReactNode
  value: ReactNode
  note?: ReactNode
  term?: string
  icon?: ComponentType<{ className?: string; 'aria-hidden'?: boolean }>
  className?: string
  valueClass?: string
  href?: string
}

export default function Stat({ label, value, note, term, icon: Icon, className, valueClass, href }: StatProps) {
  const body = (
    <Card className={cn('gap-2 h-full', href && 'transition-colors hover:border-foreground/20', className)}>
      <CardHeader className="pb-0">
        <CardDescription className="flex items-center gap-1.5">
          {Icon && <Icon className="size-4" aria-hidden />}{label}{term && <Info term={term} />}
        </CardDescription>
        <CardTitle className={cn('text-2xl font-semibold tabular-nums', valueClass)}>{value}</CardTitle>
      </CardHeader>
      {note && <CardContent className="text-xs text-muted-foreground">{note}</CardContent>}
    </Card>
  )
  return href ? <a href={href} className="block">{body}</a> : body
}
