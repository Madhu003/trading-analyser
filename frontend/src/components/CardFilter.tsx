import { useMemo, useState, type ReactNode } from 'react'
import { LuSearch, LuX } from 'react-icons/lu'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'

/** One filter group: chips the user can combine. Chips of one group are OR-ed, groups are AND-ed. */
export interface Facet<T> {
  key: string
  label: string
  options: { value: string; label: string }[]
  /** the value(s) this item has for the facet */
  get: (item: T) => string | string[] | null | undefined
}

/** Facet over the distinct values found in the items (e.g. coins); empty when there are more than `max` (use the search box instead). */
export const distinctFacet = <T,>(key: string, label: string, items: T[], get: (i: T) => string | null | undefined, max = 12, pretty: (v: string) => string = (v) => v): Facet<T> => {
  const vals = [...new Set(items.map(get).filter((v): v is string => !!v))].sort()
  return { key, label, options: vals.length <= max ? vals.map((v) => ({ value: v, label: pretty(v) })) : [], get: (i) => get(i) }
}

/**
 * Free-text search + multi-attribute chip filters for a list of cards.
 * Returns the matching items and the filter bar to render above the list.
 */
export function useCardFilter<T>(items: T[], facets: Facet<T>[], text: (item: T) => string, placeholder = 'Search…') {
  const [query, setQuery] = useState('')
  const [picked, setPicked] = useState<Record<string, string[]>>({})
  const words = query.toLowerCase().split(/\s+/).filter(Boolean)
  const active = words.length > 0 || Object.values(picked).some((v) => v.length)
  const shown = useMemo(() => items.filter((it) => {
    if (words.length) { const t = text(it).toLowerCase(); if (!words.every((w) => t.includes(w))) return false }
    return facets.every((f) => {
      const sel = picked[f.key]
      if (!sel?.length) return true
      const v = f.get(it)
      const have = Array.isArray(v) ? v : v ? [v] : []
      return have.some((x) => sel.includes(x))
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }), [items, query, picked])
  const toggle = (k: string, v: string) => setPicked((p) => ({ ...p, [k]: p[k]?.includes(v) ? p[k].filter((x) => x !== v) : [...(p[k] || []), v] }))
  const clear = () => { setQuery(''); setPicked({}) }
  const live = facets.filter((f) => f.options.length > 1)
  const bar: ReactNode = items.length < 2 && !active ? null : (
    <div className="space-y-2">
      <div className="relative">
        <LuSearch className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
        <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder={placeholder} aria-label={placeholder} className="pl-8 pr-8" />
        {query && <button type="button" aria-label="Clear search" onClick={() => setQuery('')}
          className="absolute right-1.5 top-1/2 grid size-7 -translate-y-1/2 place-items-center rounded-md text-muted-foreground hover:bg-muted"><LuX className="size-4" /></button>}
      </div>
      {live.map((f) => (
        <div key={f.key} className="flex flex-wrap items-center gap-1.5">
          <span className="w-12 shrink-0 text-xs text-muted-foreground">{f.label}</span>
          {f.options.map((o) => {
            const on = picked[f.key]?.includes(o.value)
            return (
              <button key={o.value} type="button" aria-pressed={!!on} onClick={() => toggle(f.key, o.value)}
                className={cn('rounded-full border px-2.5 py-0.5 text-xs font-medium transition-colors pointer-coarse:py-1.5',
                  on ? 'border-primary bg-primary text-primary-foreground' : 'text-muted-foreground hover:bg-muted')}>{o.label}</button>
            )
          })}
        </div>
      ))}
      <div className="flex items-center justify-between text-xs text-muted-foreground">
        <span>{active ? `${shown.length} of ${items.length}` : `${items.length} total`}</span>
        {active && <button type="button" onClick={clear} className="font-medium text-primary underline underline-offset-2">Clear filters</button>}
      </div>
    </div>
  )
  return { shown, bar, active }
}

export const NoMatch = () => <p className="py-3 text-center text-sm text-muted-foreground">Nothing matches these filters.</p>
