import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { useState } from 'react'
import { LuChevronDown } from 'react-icons/lu'
import { cn } from '@/lib/utils'
import Info from './Info'

/** Card with a title (+ⓘ), optional description and right-aligned actions. */
import type { ReactNode } from 'react'

interface SectionProps {
  title?: ReactNode
  /** glossary key for an ⓘ next to the title */
  term?: string
  /** free text for the ⓘ */
  info?: ReactNode
  description?: ReactNode
  actions?: ReactNode
  children?: ReactNode
  className?: string
  contentClassName?: string
  /** accordion: the header toggles the body */
  collapsible?: boolean
  defaultOpen?: boolean
}

export default function Section({ title, term, info, description, actions, children, className, contentClassName, collapsible = true, defaultOpen = true }: SectionProps) {
  const [open, setOpen] = useState(defaultOpen)
  const canFold = collapsible && !!title
  const shown = !canFold || open
  return (
    <Card className={className}>
      {(title || actions) && (
        <CardHeader>
          {title && <CardTitle className="flex items-center">
            {canFold
              ? <button type="button" aria-expanded={open} onClick={() => setOpen((o) => !o)} className="flex min-w-0 items-center gap-1.5 text-left">
                  <LuChevronDown className={cn('size-4 shrink-0 transition-transform', !open && '-rotate-90')} aria-hidden />{title}</button>
              : title}
            <Info term={term} text={info} /></CardTitle>}
          {description && shown && <CardDescription>{description}</CardDescription>}
          {actions && <CardAction className="flex flex-wrap justify-end gap-2">{actions}</CardAction>}
        </CardHeader>
      )}
      {shown && <CardContent className={contentClassName}>{children}</CardContent>}
    </Card>
  )
}
