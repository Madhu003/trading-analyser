import { useState } from 'react'
import { LuBookmark, LuBookmarkPlus, LuCheck, LuTrash2 } from 'react-icons/lu'
import type { PlanForm, SaveEmaConfigRequest, SavedEmaConfig } from '@/types/api'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { toast } from '@/lib/toast'
import { useEmaConfigActions, useEmaConfigs } from '../api/queries'
import Section from './Section'
import { useIndexCatalogue } from '../api/queries'
import { useListChoice } from './StockPicker'
import { istShort, istToday, num, pct, pnlInr, tone } from '../format'

/** "NIFTY 100 · 9/21 · 30m · SL 0.5% · TGT 5% · 14 Dec" — what the user can accept or change. */
export function suggestName(b: Omit<SaveEmaConfigRequest, 'name'>, listName?: string): string {
  const s = b.settings
  const what = b.stocks.length === 1 ? b.stocks[0].symbol : listName ? `${listName} (${b.stocks.length})` : `${b.stocks.length} stocks`
  const [, mm, dd] = istToday().split('-')
  const day = `${Number(dd)} ${['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][Number(mm) - 1]}`
  return [what, `${s.fast}/${s.slow}`, String(s.timeframe), s.stop_loss_pct ? `SL ${s.stop_loss_pct}%` : '', s.target_pct ? `TGT ${s.target_pct}%` : '', day]
    .filter(Boolean).join(' · ').slice(0, 60)
}

/** Backtest page: keep this backtest's settings + stocks + results under a name. */
export function SaveConfig({ build }: { build: () => Omit<SaveEmaConfigRequest, 'name'> | null }) {
  const { save } = useEmaConfigActions()
  const [name, setName] = useState('')
  const [open, setOpen] = useState(false)
  const [list] = useListChoice()
  const listName = (useIndexCatalogue().data?.lists || []).find((x) => x.id === list)?.name
  const openForm = () => {
    const b = build()
    setName(b ? suggestName(b, b.stocks.length > 1 ? listName : undefined) : '')
    setOpen(true)
  }
  const submit = () => {
    const b = build()
    if (!b || !name.trim()) return
    save.mutate({ ...b, name: name.trim() }, {
      onSuccess: () => { toast.success('Configuration saved', { description: `“${name.trim()}” can be used when you set up the Autopilot.` }); setOpen(false); setName('') },
      onError: (e) => toast.error('Couldn’t save', { description: e.message }),
    })
  }
  if (!open) return <Button size="sm" variant="outline" onClick={openForm}><LuBookmarkPlus /> Save configuration</Button>
  return (
    <form className="flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); submit() }}>
      <Input autoFocus onFocus={(e) => e.currentTarget.select()} value={name} onChange={(e) => setName(e.target.value)} placeholder="Name this configuration" maxLength={60} className="w-full sm:w-96" />
      <Button size="sm" type="submit" disabled={!name.trim() || save.isPending}><LuCheck /> Save</Button>
      <Button size="sm" type="button" variant="ghost" onClick={() => setOpen(false)}>Cancel</Button>
    </form>
  )
}

/** What the autopilot takes from a saved configuration (money and loss limits stay as you set them). */
export function configToPlan(c: SavedEmaConfig, max: number): Partial<PlanForm> {
  const s = c.settings
  return {
    instruments: max > 0 ? c.stocks.slice(0, max) : c.stocks,
    timeframe: s.timeframe, fast: s.fast, slow: s.slow,
    stop_loss_pct: s.stop_loss_pct, target_pct: s.target_pct, squareoff_time: s.squareoff_time,
  }
}

function ConfigCard({ c, max, onUse, onDelete }: { c: SavedEmaConfig; max: number; onUse: (p: Partial<PlanForm>) => void; onDelete: () => void }) {
  const s = c.settings, r = c.results
  const cut = max > 0 && c.stocks.length > max
  return (
    <div className="space-y-2 rounded-xl border p-3">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="truncate font-medium">{c.name}</div>
          <div className="text-xs text-muted-foreground">saved {istShort(c.saved_at)}{r.from && r.to ? ` · tested ${r.from.slice(0, 10)} → ${r.to.slice(0, 10)}` : ''}</div>
        </div>
        <div className="flex shrink-0 gap-1">
          <Button size="sm" onClick={() => onUse(configToPlan(c, max))}><LuBookmark /> Use</Button>
          <Button size="icon-sm" variant="ghost" aria-label={`Delete ${c.name}`} onClick={onDelete}><LuTrash2 /></Button>
        </div>
      </div>
      <div className="flex flex-wrap gap-1.5 text-xs">
        <Badge variant="secondary">{s.fast}/{s.slow} EMA</Badge><Badge variant="secondary">{s.timeframe}</Badge>
        <Badge variant="secondary">SL {s.stop_loss_pct ? `${s.stop_loss_pct}%` : 'off'}</Badge><Badge variant="secondary">target {s.target_pct ? `${s.target_pct}%` : 'off'}</Badge>
        <Badge variant="secondary">{c.stocks.length === 1 ? c.stocks[0].symbol : `${c.stocks.length} stocks`}</Badge>
        {cut && <Badge variant="secondary">first {max} used</Badge>}
      </div>
      <div className="grid grid-cols-2 gap-x-4 gap-y-1 text-sm sm:grid-cols-4">
        <span className="text-muted-foreground">Backtest P&L <b className={tone(r.net_pnl ?? 0)}>{r.net_pnl == null ? '—' : pnlInr(r.net_pnl)}</b></span>
        <span className="text-muted-foreground">Win rate <b className="text-foreground">{r.win_rate_pct == null ? '—' : `${num(r.win_rate_pct)}%`}</b></span>
        <span className="text-muted-foreground">Trades <b className="text-foreground">{r.trades ?? '—'}</b></span>
        <span className="text-muted-foreground">Max drawdown <b className="text-destructive">{r.max_drawdown_pct == null ? '—' : pct(r.max_drawdown_pct)}</b></span>
        {r.profitable != null && <span className="text-muted-foreground">In profit <b className="text-foreground">{r.profitable} / {r.stocks}</b></span>}
        {r.return_pct != null && <span className="text-muted-foreground">Return <b className={tone(r.return_pct)}>{pct(r.return_pct)}</b></span>}
      </div>
    </div>
  )
}

/** Autopilot: fill the plan from a configuration saved on the Backtest page, shown with its backtest results. */
export function SavedConfigsPicker({ max, onUse }: { max: number; onUse: (p: Partial<PlanForm>) => void }) {
  const q = useEmaConfigs()
  const { remove } = useEmaConfigActions()
  const items = q.data || []
  if (!items.length) return null
  return (
    <Section title="Use a saved backtest configuration" defaultOpen={false}
      description="Fills the stocks, EMAs, timeframe, stop-loss, target and square-off below. Budget and loss limits stay as you set them; you still confirm the plan.">
      <div className="grid max-h-[28rem] gap-3 overflow-y-auto overscroll-contain pr-1 lg:grid-cols-2">
        {items.map((c) => (
          <ConfigCard key={c.id} c={c} max={max}
            onUse={(p) => { onUse(p); toast.success(`Filled from “${c.name}”`, { description: 'Check the numbers below, then review the plan.' }) }}
            onDelete={() => remove.mutate(c.id)} />
        ))}
      </div>
    </Section>
  )
}
