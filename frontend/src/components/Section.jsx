import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import Info from './Info'

/** Card with a title (+ⓘ), optional description and right-aligned actions. */
export default function Section({ title, term, info, description, actions, children, className, contentClassName }) {
  return (
    <Card className={className}>
      {(title || actions) && (
        <CardHeader>
          {title && <CardTitle className="flex items-center">{title}<Info term={term} text={info} /></CardTitle>}
          {description && <CardDescription>{description}</CardDescription>}
          {actions && <CardAction className="flex gap-2">{actions}</CardAction>}
        </CardHeader>
      )}
      <CardContent className={contentClassName}>{children}</CardContent>
    </Card>
  )
}
