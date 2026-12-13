import { useEffect, useMemo, useRef, useState } from 'react'
import { LuChevronDown, LuLoaderCircle, LuSearch, LuX } from 'react-icons/lu'
import type { Instrument, PlanInstrument } from '@/types/api'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectGroup, SelectItem, SelectLabel, SelectSeparator, SelectTrigger, SelectValue } from '@/components/ui/select'
import { cn } from '@/lib/utils'
import { useIndexCatalogue, useIndexMembers } from '../api/queries'

/** "indices" = NIFTY 50 / Bank / Fin indices themselves (traded with options); anything else = an NSE index's stocks. */
export const INDICES_LIST = 'indices'
const STORE = 'stock-list'
/** Pseudo-instrument: every stock of the chosen list. */
export const ALL_KEY = 'ALL'
export const isAllKey = (key: string): boolean => key === ALL_KEY

export const isIndexKey = (key: string): boolean => key.startsWith('NSE_INDEX')

/** The index list you picked last (shared by every picker). */
export function useListChoice(initial?: string): [string, (id: string) => void] {
  const [list, setList] = useState<string>(() => {
    try { return initial || localStorage.getItem(STORE) || 'nifty50' } catch { return initial || 'nifty50' }
  })
  const set = (id: string) => { setList(id); try { localStorage.setItem(STORE, id) } catch { /* private mode */ } }
  return [list, set]
}

/** Instruments of the chosen list: the indices, or the stocks of an index. */
export function useListInstruments(list: string) {
  const cat = useIndexCatalogue()
  const members = useIndexMembers(list === INDICES_LIST ? null : list)
  const items: Instrument[] = list === INDICES_LIST ? (cat.data?.indices || []) : (members.data?.stocks || [])
  return { catalogue: cat.data, items, loading: cat.isLoading || members.isLoading, error: cat.error || members.error }
}

function ListSelect({ list, onChange }: { list: string; onChange: (id: string) => void }) {
  const cat = useIndexCatalogue().data
  return (
    <Select value={list} onValueChange={onChange}>
      <SelectTrigger className="w-full"><SelectValue placeholder="Index list" /></SelectTrigger>
      <SelectContent className="max-h-80">
        <SelectGroup>
          <SelectLabel>Indices (traded with options)</SelectLabel>
          <SelectItem value={INDICES_LIST}>NIFTY 50 · Bank · Fin (options)</SelectItem>
        </SelectGroup>
        <SelectSeparator />
        <SelectGroup>
          <SelectLabel>Stocks of an index (intraday shares)</SelectLabel>
          {(cat?.lists || [{ id: 'nifty50', name: 'NIFTY 50' }]).map((x) => <SelectItem key={x.id} value={x.id}>{x.name}</SelectItem>)}
        </SelectGroup>
      </SelectContent>
    </Select>
  )
}

/** One instrument: pick an index list, then a stock (or an index) from it. */
export function InstrumentSelect({ value, symbol, onChange, allowAll }: { value: string; symbol: string; onChange: (key: string, symbol: string) => void; allowAll?: boolean }) {
  const [list, setList] = useListChoice(isIndexKey(value) ? INDICES_LIST : undefined)
  const cat = useIndexCatalogue().data
  const listName = (cat?.lists || []).find((x) => x.id === list)?.name || 'this list'
  const canAll = !!allowAll && list !== INDICES_LIST
  const { items, loading, error } = useListInstruments(list)
  const known = items.some((x) => x.key === value)
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <div className="grid gap-1.5">
        <Label className="text-xs text-muted-foreground">List</Label>
        <ListSelect list={list} onChange={setList} />
      </div>
      <div className="grid gap-1.5">
        <Label className="text-xs text-muted-foreground">{list === INDICES_LIST ? 'Index' : 'Stock'}</Label>
        <Select value={value} onValueChange={(k) => onChange(k, k === ALL_KEY ? 'All stocks' : items.find((x) => x.key === k)?.symbol || k)}>
          <SelectTrigger className="w-full">
            {loading ? <span className="flex items-center gap-2 text-muted-foreground"><LuLoaderCircle className="animate-spin" /> Loading…</span>
              : <SelectValue>{isAllKey(value) ? `All ${list === INDICES_LIST ? '' : listName} stocks` : symbol}</SelectValue>}
          </SelectTrigger>
          <SelectContent className="max-h-80">
            {canAll && <SelectItem value={ALL_KEY}>★ All {listName} stocks ({items.length})</SelectItem>}
            {!known && value && !isAllKey(value) && <SelectItem value={value}>{symbol}</SelectItem>}
            {items.map((x) => <SelectItem key={x.key} value={x.key}>{x.symbol} <span className="text-muted-foreground">· {x.name}</span></SelectItem>)}
          </SelectContent>
        </Select>
        {error && <p className="text-xs text-destructive">{error.message}</p>}
      </div>
    </div>
  )
}

/** Many instruments (the autopilot's watch list): pick a list, search, tick stocks or select them all. max 0 = no limit. */
export function StockMultiPicker({ value, onChange, max }: { value: PlanInstrument[]; onChange: (v: PlanInstrument[]) => void; max: number }) {
  const [list, setList] = useListChoice()
  const [q, setQ] = useState('')
  const [showAll, setShowAll] = useState(false)
  const CHIPS = 8   // with more picked, show a few chips and a "+N more" toggle so the list stays in reach
  const { items, loading, error } = useListInstruments(list)
  const chosen = useMemo(() => new Set(value.map((x) => x.key)), [value])
  const shown = items.filter((x) => !q || `${x.symbol} ${x.name}`.toLowerCase().includes(q.toLowerCase()))
  const limited = max > 0
  const full = limited && value.length >= max
  const toggle = (x: Instrument) => onChange(chosen.has(x.key) ? value.filter((v) => v.key !== x.key)
    : full ? value : [...value, { key: x.key, symbol: x.symbol }])
  const notPicked = shown.filter((x) => !chosen.has(x.key))
  const allShownPicked = shown.length > 0 && notPicked.length === 0
  // adds every stock in the list (or the search result), up to the limit if there is one
  const selectAll = () => {
    const add = notPicked.slice(0, limited ? Math.max(0, max - value.length) : undefined)
    onChange([...value, ...add.map((x) => ({ key: x.key, symbol: x.symbol }))])
  }
  const unselectShown = () => { const drop = new Set(shown.map((x) => x.key)); onChange(value.filter((v) => !drop.has(v.key))) }

  return (
    <div className="space-y-3">
      <div className="flex min-h-8 flex-wrap items-center gap-1.5">
        {value.length === 0 && <span className="text-sm text-muted-foreground">Nothing picked yet — tick stocks below{limited ? ` (up to ${max})` : ' or select them all'}.</span>}
        {(showAll ? value : value.slice(0, CHIPS)).map((x) => (
          <Badge key={x.key} variant="secondary" className={cn('gap-1 pr-1', isIndexKey(x.key) && 'border-amber-500/40')}>
            {x.symbol}{isIndexKey(x.key) && <span className="text-[10px] text-muted-foreground">options</span>}
            <button type="button" aria-label={`Remove ${x.symbol}`} onClick={() => onChange(value.filter((v) => v.key !== x.key))}
              className="rounded-full p-0.5 hover:bg-background"><LuX className="size-3" /></button>
          </Badge>
        ))}
        {value.length > CHIPS && (
          <Button variant="outline" size="sm" className="h-6 px-2 text-xs" onClick={() => setShowAll((v) => !v)}>
            {showAll ? 'Show less' : `+${value.length - CHIPS} more`}
          </Button>
        )}
        {value.length > 0 && <Button variant="ghost" size="sm" className="h-6 px-2 text-xs" onClick={() => onChange([])}>Clear</Button>}
      </div>
      <div className="grid gap-2 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <ListSelect list={list} onChange={setList} />
        <div className="relative">
          <LuSearch className="absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search" className="pl-8" />
        </div>
      </div>
      {shown.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          {allShownPicked
            ? <Button variant="outline" size="sm" onClick={unselectShown}>Unselect all {shown.length}{q ? ' shown' : ''}</Button>
            : <Button variant="outline" size="sm" onClick={selectAll} disabled={full}>
                Select all {shown.length}{q ? ' shown' : ''}{limited ? ` (up to ${max})` : ''}
              </Button>}
        </div>
      )}
      <div className="max-h-64 overflow-y-auto rounded-lg border">
        {loading && <div className="flex justify-center p-4 text-muted-foreground"><LuLoaderCircle className="animate-spin" /></div>}
        {error && <p className="p-3 text-sm text-destructive">{error.message}</p>}
        <ul className="divide-y">
          {shown.map((x) => (
            <li key={x.key}>
              <label className={cn('flex cursor-pointer items-center gap-3 px-3 py-2 text-sm hover:bg-muted/50', full && !chosen.has(x.key) && 'opacity-50')}>
                <Checkbox checked={chosen.has(x.key)} onCheckedChange={() => toggle(x)} disabled={full && !chosen.has(x.key)} />
                <span className="font-medium">{x.symbol}</span>
                <span className="truncate text-muted-foreground">{x.name}</span>
              </label>
            </li>
          ))}
        </ul>
      </div>
      <p className="text-xs text-muted-foreground">{limited ? `${value.length} of ${max} picked` : `${value.length} picked`} · stocks are bought as intraday shares (long only), indices with options (call on bullish, put on bearish).</p>
    </div>
  )
}

/** Stock dropdown with tick boxes: pick one, several or the whole list (backtest). */
export function InstrumentMultiSelect({ picked, onChange }: { picked: PlanInstrument[]; onChange: (v: PlanInstrument[]) => void }) {
  const [list, setList] = useListChoice()
  const cat = useIndexCatalogue().data
  const { items, loading, error } = useListInstruments(list)
  const [open, setOpen] = useState(false)
  const [q, setQ] = useState('')
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const away = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false) }
    document.addEventListener('mousedown', away)
    return () => document.removeEventListener('mousedown', away)
  }, [open])
  const chosen = useMemo(() => new Set(picked.map((x) => x.key)), [picked])
  const shown = items.filter((x) => !q || `${x.symbol} ${x.name}`.toLowerCase().includes(q.toLowerCase()))
  const listName = (cat?.lists || []).find((x) => x.id === list)?.name || 'list'
  const toggle = (x: Instrument) => onChange(chosen.has(x.key) ? picked.filter((v) => v.key !== x.key) : [...picked, { key: x.key, symbol: x.symbol }])
  const allShown = shown.length > 0 && shown.every((x) => chosen.has(x.key))
  const label = picked.length === 0 ? 'Pick stocks' : picked.length === 1 ? picked[0].symbol
    : list !== INDICES_LIST && picked.length === items.length ? `All ${listName} (${picked.length})` : `${picked.length} stocks`
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <div className="grid gap-1.5">
        <Label className="text-xs text-muted-foreground">List</Label>
        <ListSelect list={list} onChange={(id) => { setList(id); onChange([]) }} />
      </div>
      <div className="grid gap-1.5" ref={box}>
        <Label className="text-xs text-muted-foreground">{list === INDICES_LIST ? 'Indices' : 'Stocks'} (pick one or more)</Label>
        <div className="relative">
          <button type="button" aria-expanded={open} onClick={() => setOpen((o) => !o)}
            className="flex h-9 w-full items-center justify-between gap-2 rounded-md border border-input bg-transparent px-3 text-sm pointer-coarse:h-10">
            <span className="truncate">{loading ? 'Loading…' : label}</span>
            <LuChevronDown className="size-4 shrink-0 opacity-50" />
          </button>
          {open && (
            <div className="absolute z-50 mt-1 w-full min-w-64 rounded-md border bg-popover p-2 shadow-md">
              <div className="relative mb-2">
                <LuSearch className="absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
                <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search" className="pl-8" autoFocus />
              </div>
              <div className="mb-2 flex items-center justify-between gap-2 text-xs">
                <Button type="button" variant="outline" size="sm" disabled={!shown.length}
                  onClick={() => onChange(allShown ? picked.filter((v) => !shown.some((x) => x.key === v.key))
                    : [...picked, ...shown.filter((x) => !chosen.has(x.key)).map((x) => ({ key: x.key, symbol: x.symbol }))])}>
                  {allShown ? 'Unselect' : 'Select all'} {shown.length}{q ? ' shown' : ''}
                </Button>
                <span className="text-muted-foreground">{picked.length} picked</span>
                {picked.length > 0 && <Button type="button" variant="ghost" size="sm" onClick={() => onChange([])}>Clear</Button>}
              </div>
              <ul className="max-h-64 divide-y overflow-y-auto rounded border">
                {shown.map((x) => (
                  <li key={x.key}>
                    <label className="flex cursor-pointer items-center gap-3 px-3 py-2 text-sm hover:bg-muted/50">
                      <Checkbox checked={chosen.has(x.key)} onCheckedChange={() => toggle(x)} />
                      <span className="font-medium">{x.symbol}</span>
                      <span className="truncate text-muted-foreground">{x.name}</span>
                    </label>
                  </li>
                ))}
                {!shown.length && <li className="p-3 text-sm text-muted-foreground">No match</li>}
              </ul>
            </div>
          )}
        </div>
        {error && <p className="text-xs text-destructive">{error.message}</p>}
      </div>
    </div>
  )
}
