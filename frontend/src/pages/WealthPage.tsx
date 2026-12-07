import { useState, type FormEvent } from 'react'
import { LuLandmark, LuLoaderCircle, LuPencil, LuPiggyBank, LuPlus, LuSettings2, LuTrash2, LuTrendingUp, LuUsers, LuWallet } from 'react-icons/lu'
import type { NewWealthItem, Wealth, WealthCategory, WealthItem, WealthTotals } from '@/types/api'
import type { ConfirmRequest } from '../components/ConfirmDialog'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Table, TableBody, TableCell, TableFooter, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { toast } from '@/lib/toast'
import { cn } from '@/lib/utils'
import { useWealth, useWealthActions } from '../api/queries'
import { href } from '../app/nav'
import ConfirmDialog from '../components/ConfirmDialog'
import Section from '../components/Section'
import Stat from '../components/Stat'
import Tabs from '../components/Tabs'
import { inr, pct, tone } from '../format'

export const CATS: WealthCategory[] = ['equity', 'debt', 'mf']
const CAT_LABEL: Record<WealthCategory, string> = { equity: 'Equity', debt: 'Debt', mf: 'Mutual funds' }
const CAT_ICON = { equity: LuTrendingUp, debt: LuLandmark, mf: LuPiggyBank }
const CAT_BAR: Record<WealthCategory, string> = { equity: 'bg-sky-500', debt: 'bg-emerald-500', mf: 'bg-violet-500' }
const CAT_TEXT: Record<WealthCategory, string> = { equity: 'text-sky-600 dark:text-sky-400', debt: 'text-emerald-600 dark:text-emerald-400', mf: 'text-violet-600 dark:text-violet-400' }
const UPSTOX_ROW = -1

/** Share of a total, 0–100 (0 when the total is 0). */
export const share = (part: number, whole: number): number => (whole > 0 ? (part / whole) * 100 : 0)
/** Gain on what was put in, in % (null when nothing is known to be invested). */
export const gainPct = (t: Pick<WealthTotals, 'total' | 'invested'>): number | null => (t.invested > 0 ? (t.total / t.invested - 1) * 100 : null)

/** Equity / debt / MF as one stacked bar. */
function AllocationBar({ t, className }: { t: WealthTotals; className?: string }) {
  return (
    <div className={cn('flex h-2.5 w-full overflow-hidden rounded-full bg-muted', className)} role="img"
      aria-label={CATS.map((c) => `${CAT_LABEL[c]} ${Math.round(share(t[c], t.total))}%`).join(', ')}>
      {CATS.map((c) => t[c] > 0 && <div key={c} className={CAT_BAR[c]} style={{ width: `${share(t[c], t.total)}%` }} />)}
    </div>
  )
}

function PersonCard({ name, t, family, upstox }: { name: string; t: WealthTotals; family: number; upstox: boolean }) {
  const g = gainPct(t)
  return (
    <div className="space-y-3 rounded-xl border p-4">
      <div className="flex items-baseline justify-between gap-2">
        <div>
          <div className="text-sm text-muted-foreground">{name}</div>
          <div className="text-2xl font-semibold tabular-nums">{inr(t.total)}</div>
        </div>
        <div className="text-right text-xs text-muted-foreground">
          <div>{Math.round(share(t.total, family))}% of family</div>
          {g != null && <div className={tone(g)}>{pct(Math.round(g * 10) / 10)} on {inr(t.invested)}</div>}
        </div>
      </div>
      <AllocationBar t={t} />
      <dl className="grid grid-cols-3 gap-2 text-sm">
        {CATS.map((c) => (
          <div key={c}>
            <dt className={cn('flex items-center gap-1 text-xs', CAT_TEXT[c])}><span className={cn('size-2 rounded-full', CAT_BAR[c])} />{CAT_LABEL[c]}</dt>
            <dd className="font-medium tabular-nums">{inr(t[c])}</dd>
            <dd className="text-xs text-muted-foreground">{Math.round(share(t[c], t.total))}%</dd>
          </div>
        ))}
      </dl>
      {upstox && <p className="text-xs text-muted-foreground">Equity includes the live Upstox holdings.</p>}
    </div>
  )
}

/** People × equity / debt / MF, with row and column totals. */
function TotalsTable({ w }: { w: Wealth }) {
  return (
    <Table className="text-xs sm:text-sm [&_td]:px-1.5 [&_th]:px-1.5 sm:[&_td]:px-2 sm:[&_th]:px-2">
      <TableHeader>
        <TableRow>
          <TableHead>Person</TableHead>
          {CATS.map((c) => <TableHead key={c} className="text-right">{c === 'mf' ? <><span className="sm:hidden">MF</span><span className="hidden sm:inline">{CAT_LABEL[c]}</span></> : CAT_LABEL[c]}</TableHead>)}
          <TableHead className="text-right">Total</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {w.people.map((p) => (
          <TableRow key={p}>
            <TableCell className="font-medium">{p}</TableCell>
            {CATS.map((c) => <TableCell key={c} className="text-right tabular-nums">{inr(w.by_person[p]?.[c] ?? 0)}</TableCell>)}
            <TableCell className="text-right font-semibold tabular-nums">{inr(w.by_person[p]?.total ?? 0)}</TableCell>
          </TableRow>
        ))}
      </TableBody>
      <TableFooter>
        <TableRow>
          <TableCell className="font-semibold">Total</TableCell>
          {CATS.map((c) => <TableCell key={c} className="text-right font-semibold tabular-nums">{inr(w.overall[c])}</TableCell>)}
          <TableCell className="text-right font-bold tabular-nums sm:text-base">{inr(w.overall.total)}</TableCell>
        </TableRow>
      </TableFooter>
    </Table>
  )
}

type ItemForm = { id?: number; owner: string; category: WealthCategory; name: string; value: string; invested: string; note: string }

function ItemDialog({ form, people, onClose }: { form: ItemForm | null; people: string[]; onClose: () => void }) {
  const a = useWealthActions()
  const [f, setF] = useState<ItemForm | null>(form)
  const [error, setError] = useState('')
  const busy = a.add.isPending || a.update.isPending
  const set = (k: keyof ItemForm, v: string) => setF((x) => (x ? { ...x, [k]: v } : x))

  const save = async (e: FormEvent) => {
    e.preventDefault()
    if (!f) return
    setError('')
    const body: NewWealthItem = { owner: f.owner, category: f.category, name: f.name, value: f.value, invested: f.invested || null, note: f.note }
    try {
      if (f.id) await a.update.mutateAsync({ ...body, id: f.id })
      else await a.add.mutateAsync(body)
      toast.success(f.id ? 'Entry updated' : 'Entry added')
      onClose()
    } catch (err) { setError((err as Error).message) }
  }

  return (
    <Dialog open={!!form} onOpenChange={(o) => !o && !busy && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{f?.id ? 'Edit entry' : 'Add an entry'}</DialogTitle>
          <DialogDescription>An FD, PPF, a mutual fund, shares in another demat … Use today’s value; the invested amount is optional.</DialogDescription>
        </DialogHeader>
        {f && (
          <form id="wealth-item" onSubmit={save} className="grid gap-3">
            {error && <Alert variant="destructive"><AlertDescription>{error}</AlertDescription></Alert>}
            <div className="grid grid-cols-2 gap-3">
              <div className="grid gap-1.5">
                <Label>Whose</Label>
                <Select value={f.owner} onValueChange={(v) => set('owner', v)}>
                  <SelectTrigger className="w-full" aria-label="Whose"><SelectValue /></SelectTrigger>
                  <SelectContent>{people.map((p) => <SelectItem key={p} value={p}>{p}</SelectItem>)}</SelectContent>
                </Select>
              </div>
              <div className="grid gap-1.5">
                <Label>Type</Label>
                <Select value={f.category} onValueChange={(v) => set('category', v)}>
                  <SelectTrigger className="w-full" aria-label="Type"><SelectValue /></SelectTrigger>
                  <SelectContent>{CATS.map((c) => <SelectItem key={c} value={c}>{CAT_LABEL[c]}</SelectItem>)}</SelectContent>
                </Select>
              </div>
            </div>
            <div className="grid gap-1.5">
              <Label htmlFor="w-name">Name</Label>
              <Input id="w-name" value={f.name} onChange={(e) => set('name', e.target.value)} placeholder="e.g. SBI FD, PPF, Parag Parikh Flexi Cap" required />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="grid gap-1.5">
                <Label htmlFor="w-value">Current value (₹)</Label>
                <Input id="w-value" type="number" inputMode="decimal" min={0} step="any" value={f.value} onChange={(e) => set('value', e.target.value)} required />
              </div>
              <div className="grid gap-1.5">
                <Label htmlFor="w-invested">Invested (₹, optional)</Label>
                <Input id="w-invested" type="number" inputMode="decimal" min={0} step="any" value={f.invested} onChange={(e) => set('invested', e.target.value)} />
              </div>
            </div>
            <div className="grid gap-1.5">
              <Label htmlFor="w-note">Note</Label>
              <Input id="w-note" value={f.note} onChange={(e) => set('note', e.target.value)} placeholder="matures Mar 2028, folio no. …" />
            </div>
          </form>
        )}
        <DialogFooter className="gap-2">
          <Button variant="outline" onClick={onClose} disabled={busy}>Cancel</Button>
          <Button type="submit" form="wealth-item" disabled={busy}>{busy && <LuLoaderCircle className="animate-spin" />} Save</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function SettingsDialog({ w, open, onClose }: { w: Wealth; open: boolean; onClose: () => void }) {
  const a = useWealthActions()
  const [people, setPeople] = useState(w.people.join(', '))
  const [owner, setOwner] = useState(w.upstox_owner || 'none')
  const [error, setError] = useState('')
  const names = people.split(',').map((x) => x.trim()).filter(Boolean)

  const save = async () => {
    setError('')
    try {
      await a.settings.mutateAsync({ people: names, upstox_owner: owner === 'none' || !names.includes(owner) ? null : owner })
      toast.success('Saved'); onClose()
    } catch (err) { setError((err as Error).message) }
  }
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader><DialogTitle>People</DialogTitle><DialogDescription>Who is on the dashboard, and whose equity includes this app’s Upstox holdings.</DialogDescription></DialogHeader>
        <div className="grid gap-3">
          {error && <Alert variant="destructive"><AlertDescription>{error}</AlertDescription></Alert>}
          <div className="grid gap-1.5">
            <Label htmlFor="w-people">People (comma separated)</Label>
            <Input id="w-people" value={people} onChange={(e) => setPeople(e.target.value)} />
          </div>
          <div className="grid gap-1.5">
            <Label>Upstox demat account belongs to</Label>
            <Select value={names.includes(owner) ? owner : 'none'} onValueChange={setOwner}>
              <SelectTrigger className="w-full" aria-label="Upstox owner"><SelectValue /></SelectTrigger>
              <SelectContent>
                {names.map((p) => <SelectItem key={p} value={p}>{p}</SelectItem>)}
                <SelectItem value="none">Don’t include Upstox</SelectItem>
              </SelectContent>
            </Select>
          </div>
        </div>
        <DialogFooter className="gap-2">
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button onClick={save} disabled={a.settings.isPending || !names.length}>{a.settings.isPending && <LuLoaderCircle className="animate-spin" />} Save</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function ItemRow({ it, onEdit, onDelete }: { it: WealthItem; onEdit?: () => void; onDelete?: () => void }) {
  const gain = it.invested != null && it.invested > 0 ? it.value - it.invested : null
  const Icon = CAT_ICON[it.category]
  return (
    <li className="flex items-center gap-3 py-2.5">
      <span className={cn('flex size-8 shrink-0 items-center justify-center rounded-lg bg-muted', CAT_TEXT[it.category])}><Icon className="size-4" /></span>
      <div className="min-w-0 flex-1">
        <div className="truncate text-sm font-medium">{it.name}</div>
        <div className="truncate text-xs text-muted-foreground">
          {it.owner} · {CAT_LABEL[it.category]}{it.invested != null ? ` · invested ${inr(it.invested)}` : ''}{it.note ? ` · ${it.note}` : ''}
        </div>
      </div>
      <div className="text-right">
        <div className="text-sm font-semibold tabular-nums">{inr(it.value)}</div>
        {gain != null && <div className={cn('text-xs tabular-nums', tone(gain))}>{gain >= 0 ? '+' : ''}{inr(gain)}</div>}
      </div>
      {onEdit ? (
        <div className="flex shrink-0">
          <Button variant="ghost" size="icon" className="size-8" aria-label={`Edit ${it.name}`} onClick={onEdit}><LuPencil /></Button>
          <Button variant="ghost" size="icon" className="size-8" aria-label={`Delete ${it.name}`} onClick={onDelete}><LuTrash2 /></Button>
        </div>
      ) : <a href={href('holdings')} className="w-16 shrink-0 text-right text-xs text-primary underline-offset-4 hover:underline">details</a>}
    </li>
  )
}

/** Family wealth: Madhu, Meena … × equity, debt, mutual funds, with totals. */
export default function WealthPage() {
  const q = useWealth()
  const a = useWealthActions()
  const [form, setForm] = useState<ItemForm | null>(null)
  const [settings, setSettings] = useState(false)
  const [who, setWho] = useState('all')
  const [confirm, setConfirm] = useState<ConfirmRequest | null>(null)
  const w = q.data

  if (q.error) return <Alert variant="destructive"><AlertDescription>{q.error.message}</AlertDescription></Alert>
  if (!w) return <div className="flex justify-center p-10 text-muted-foreground"><LuLoaderCircle className="size-6 animate-spin" /></div>

  const o = w.overall
  const g = gainPct(o)
  const up = w.upstox
  const upstoxItem: WealthItem | null = up?.ok && w.upstox_owner
    ? { id: UPSTOX_ROW, owner: w.upstox_owner, category: 'equity', name: `Upstox demat (${up.count} stock${up.count === 1 ? '' : 's'}, live)`, invested: up.invested, value: up.value, note: null, updated_at: null }
    : null
  const items = [...(upstoxItem ? [upstoxItem] : []), ...w.items].filter((it) => who === 'all' || it.owner === who)
  const newItem = (): ItemForm => ({ owner: who !== 'all' ? who : w.people[0], category: 'equity', name: '', value: '', invested: '', note: '' })
  const edit = (it: WealthItem): ItemForm => ({ id: it.id, owner: it.owner, category: it.category, name: it.name, value: String(it.value), invested: it.invested == null ? '' : String(it.invested), note: it.note || '' })
  const askDelete = (it: WealthItem) => setConfirm({
    title: `Delete ${it.name}?`, description: `${it.owner} · ${CAT_LABEL[it.category]} · ${inr(it.value)}`, confirm: 'Delete',
    onConfirm: () => a.remove.mutate(it.id, { onSuccess: () => { toast.success('Entry deleted'); setConfirm(null) }, onError: (e) => toast.error(e.message) }),
  })

  return (
    <div className="space-y-4">
      <div className="grid gap-3 xl:grid-cols-4">
        <Stat icon={LuWallet} label="Family total" value={inr(o.total)} valueClass="text-3xl"
          note={g != null ? <span className={tone(g)}>{pct(Math.round(g * 10) / 10)} on {inr(o.invested)} invested</span> : `${w.people.join(' + ')}`} />
        <div className="grid grid-cols-3 gap-2 sm:gap-3 xl:col-span-3">
          {CATS.map((c) => {
            const Icon = CAT_ICON[c]
            return <Stat key={c} icon={Icon} label={CAT_LABEL[c]} value={inr(o[c])} valueClass={cn('text-base sm:text-2xl', CAT_TEXT[c])}
              note={`${Math.round(share(o[c], o.total))}% of total`} className="[&_[data-slot=card-header]]:px-3 sm:[&_[data-slot=card-header]]:px-6 [&_[data-slot=card-content]]:px-3 sm:[&_[data-slot=card-content]]:px-6" />
          })}
        </div>
      </div>

      {up && !up.ok && (
        <Alert><AlertDescription>
          Upstox holdings aren’t included right now ({up.error}). {w.upstox_owner}’s equity shows only the entries below — connect Upstox to add them.
        </AlertDescription></Alert>
      )}

      <div className="grid gap-3 md:grid-cols-2">
        {w.people.map((p) => <PersonCard key={p} name={p} t={w.by_person[p]} family={o.total} upstox={!!up?.ok && w.upstox_owner === p} />)}
      </div>

      <Section title={<span className="flex items-center gap-2"><LuUsers /> Totals</span>} description="Today’s value of everything, by person and type."
        actions={<Button size="sm" variant="ghost" onClick={() => setSettings(true)}><LuSettings2 /> People</Button>}>
        <TotalsTable w={w} />
      </Section>

      <Section title="Entries" description="Typed in by hand — update the values now and then (FD interest, MF statements). The Upstox line is live."
        actions={<Button size="sm" onClick={() => setForm(newItem())}><LuPlus /> Add</Button>}>
        <Tabs value={who} onChange={setWho} items={[{ id: 'all', label: 'All' }, ...w.people.map((p) => ({ id: p, label: p }))]} />
        {items.length === 0
          ? <p className="py-8 text-center text-sm text-muted-foreground">Nothing yet. Add {who === 'all' ? 'Madhu’s and Meena’s' : `${who}’s`} equity, debt and mutual funds with <b>Add</b>.</p>
          : <ul className="mt-2 divide-y">{items.map((it) => it.id === UPSTOX_ROW
            ? <ItemRow key="upstox" it={it} />
            : <ItemRow key={it.id} it={it} onEdit={() => setForm(edit(it))} onDelete={() => askDelete(it)} />)}</ul>}
      </Section>

      {form && <ItemDialog key={form.id ?? 'new'} form={form} people={w.people} onClose={() => setForm(null)} />}
      {settings && <SettingsDialog w={w} open onClose={() => setSettings(false)} />}
      <ConfirmDialog open={confirm} onClose={() => setConfirm(null)} busy={a.remove.isPending} />
    </div>
  )
}
