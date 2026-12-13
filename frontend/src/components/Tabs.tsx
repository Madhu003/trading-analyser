import { Badge } from '@/components/ui/badge'
import { Tabs as UITabs, TabsList, TabsTrigger } from '@/components/ui/tabs'

/** Filter / section switcher: items = [{ id, label, count? }] */
import type { ReactNode } from 'react'

export interface TabItem<T extends string = string> { id: T; label: ReactNode; count?: number | null }
interface TabsProps<T extends string> { items: TabItem<T>[]; value: T; onChange: (value: T) => void; className?: string }

export default function Tabs<T extends string>({ items, value, onChange, className }: TabsProps<T>) {
  return (
    <UITabs value={value} onValueChange={(v) => onChange(v as T)} className={className}>
      {/* each tab is as wide as its own text (flex-none, not equal shares) with real padding; wraps on narrow screens */}
      <TabsList className="max-w-full flex-wrap justify-start gap-0.5 group-data-horizontal/tabs:h-auto group-data-horizontal/tabs:min-h-8">
        {items.map((t) => (
          <TabsTrigger key={t.id} value={t.id} className="h-7 pointer-coarse:h-9 flex-none gap-1.5 px-2.5 sm:px-3">
            {t.label}
            {t.count != null && <Badge variant="secondary" className="h-4 min-w-4 px-1 text-[10px] tabular-nums">{t.count}</Badge>}
          </TabsTrigger>
        ))}
      </TabsList>
    </UITabs>
  )
}
