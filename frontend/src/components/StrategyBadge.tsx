import { Badge } from '@/components/ui/badge'
import { cn } from '@/lib/utils'
import { strategyById } from '../strategies'

/** Small coloured tag naming the system an order / entry belongs to. */
export default function StrategyBadge({ id, className }: { id: string | null | undefined; className?: string }) {
  const s = strategyById(id)
  return (
    <Badge variant="outline" className={cn('font-medium', s?.badge, className)}>
      {s?.short || (id && id !== 'other' ? id : 'Other')}
    </Badge>
  )
}
