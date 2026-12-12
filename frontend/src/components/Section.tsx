import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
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
}

export default function Section({ title, term, info, description, actions, children, className, contentClassName }: SectionProps) {
  return (
    <Card className={className}>
      {(title || actions) && (
        <CardHeader>
          {title && <CardTitle className="flex items-center">{title}<Info term={term} text={info} /></CardTitle>}
          {description && <CardDescription>{description}</CardDescription>}
          {actions && <CardAction className="flex flex-wrap justify-end gap-2">{actions}</CardAction>}
        </CardHeader>
      )}
      <CardContent className={contentClassName}>{children}</CardContent>
    </Card>
  )
}
