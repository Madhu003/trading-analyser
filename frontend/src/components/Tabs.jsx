import { Badge } from '@/components/ui/badge'
import { Tabs as UITabs, TabsList, TabsTrigger } from '@/components/ui/tabs'

/** Filter / section switcher: items = [{ id, label, count? }] */
export default function Tabs({ items, value, onChange, className }) {
  return (
    <UITabs value={value} onValueChange={onChange} className={className}>
      <TabsList className="flex-wrap h-auto">
        {items.map((t) => (
          <TabsTrigger key={t.id} value={t.id} className="gap-1.5">
            {t.label}
            {t.count != null && <Badge variant="secondary" className="h-4 min-w-4 px-1 text-[10px] tabular-nums">{t.count}</Badge>}
          </TabsTrigger>
        ))}
      </TabsList>
    </UITabs>
  )
}
