import { useState, type FormEvent } from 'react'
import type { IconType } from 'react-icons'
import {
  LuBanknote, LuChevronDown, LuCoins, LuFileText, LuLandmark, LuLoaderCircle, LuPencil, LuPiggyBank, LuPlus, LuRadio,
  LuSettings2, LuTrash2, LuTrendingUp, LuUsers, LuWallet,
} from 'react-icons/lu'
import type { NewWealthItem, Wealth, WealthCategory, WealthItem, WealthTotals, WealthUpstoxPart } from '@/types/api'
import type { ConfirmRequest } from '../components/ConfirmDialog'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Table, TableBody, TableCell, TableFooter, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { toast } from '@/lib/toast'
import { cn } from '@/lib/utils'
import { useWealth, useWealthActions } from '../api/queries'
import ConfirmDialog from '../components/ConfirmDialog'
import Section from '../components/Section'
import Tabs from '../components/Tabs'
import { inr, pct, pnlInr, tone } from '../format'

export const CATS: WealthCategory[] = ['equity', 'mf', 'gold', 'bonds', 'bank', 'debt']
const CAT: Record<WealthCategory, { label: string; short: string; icon: IconType; color: string; text: string; hint: string }> = {
  equity: { label: 'Equity', short: 'Equity', icon: LuTrendingUp, color: '#0ea5e9', text: 'text-sky-600 dark:text-sky-400', hint: 'shares in another demat' },
  mf: { label: 'Mutual funds', short: 'MF', icon: LuPiggyBank, color: '#8b5cf6', text: 'text-violet-600 dark:text-violet-400', hint: 'e.g. Parag Parikh Flexi Cap' },
  gold: { label: 'Gold bonds', short: 'Gold', icon: LuCoins, color: '#f59e0b', text: 'text-amber-600 dark:text-amber-400', hint: 'e.g. SGB 2028, physical gold' },
  bonds: { label: 'Corporate bonds', short: 'Bonds', icon: LuFileText, color: '#f43f5e', text: 'text-rose-600 dark:text-rose-400', hint: 'e.g. Tata Capital NCD 2027' },
  bank: { label: 'Bank accounts', short: 'Bank', icon: LuBanknote, color: '#10b981', text: 'text-emerald-600 dark:text-emerald-400', hint: 'e.g. HDFC savings' },
  debt: { label: 'FD / PPF / other', short: 'FD/PPF', icon: LuLandmark, color: '#94a3b8', text: 'text-slate-500 dark:text-slate-300', hint: 'e.g. SBI FD, PPF, EPF' },
}

/** Share of a total, 0–100 (0 when the total is 0). */
export const share = (part: number, whole: number): number => (whole > 0 ? (part / whole) * 100 : 0)
/** Gain on what was put in, in % (null when nothing is known to be invested). */
export const gainPct = (t: Pick<WealthTotals, 'total' | 'invested'>): number | null => (t.invested > 0 ? (t.total / t.invested - 1) * 100 : null)
/** ₹ in lakh / crore for the big numbers: 1234567 -> "₹12.35 L" */
export function compact(v: number): string {
  if (Math.abs(v) >= 1e7) return `₹${(v / 1e7).toFixed(2)} Cr`
  if (Math.abs(v) >= 1e5) return `₹${(v / 1e5).toFixed(2)} L`
  return inr(Math.round(v))
}

/** Allocation ring (SVG): one arc per type. */
function Donut({ t, size = 168, label }: { t: WealthTotals; size?: number; label?: string }) {
  const r = 42, c = 2 * Math.PI * r
  let offset = 0
  return (
    <svg viewBox="0 0 100 100" width={size} height={size} role="img" className="shrink-0"
      aria-label={CATS.filter((k) => t[k] > 0).map((k) => `${CAT[k].label} ${Math.round(share(t[k], t.total))}%`).join(', ') || 'Nothing yet'}>
      <circle cx="50" cy="50" r={r} fill="none" stroke="currentColor" strokeWidth="12" className="text-muted" />
      {CATS.map((k) => {
        const len = (share(t[k], t.total) / 100) * c
        if (len <= 0) return null
        const el = <circle key={k} cx="50" cy="50" r={r} fill="none" stroke={CAT[k].color} strokeWidth="12"
          strokeDasharray={`${Math.max(0, len - 0.6)} ${c}`} strokeDashoffset={-offset} transform="rotate(-90 50 50)" />
        offset += len
        return el
      })}
      <text x="50" y="47" textAnchor="middle" className="fill-muted-foreground" fontSize="7">{label || 'total'}</text>
      <text x="50" y="58" textAnchor="middle" className="fill-foreground font-semibold" fontSize="10">{compact(t.total)}</text>
    </svg>
  )
}

function Legend({ t }: { t: WealthTotals }) {
  return (
    <ul className="grid flex-1 grid-cols-2 gap-x-4 gap-y-2 text-sm">
      {CATS.map((k) => (
        <li key={k} className={cn('min-w-0', t[k] <= 0 && 'opacity-50')}>
          <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <span className="size-2.5 shrink-0 rounded-full" style={{ background: CAT[k].color }} />{CAT[k].label}
          </div>
          <div className="font-medium tabular-nums">{inr(t[k])} <span className="text-xs text-muted-foreground">{Math.round(share(t[k], t.total))}%</span></div>
        </li>
      ))}
    </ul>
  )
}

function StackBar({ t }: { t: WealthTotals }) {
  return (
    <div className="flex h-2 w-full overflow-hidden rounded-full bg-muted">
      {CATS.map((k) => t[k] > 0 && <div key={k} style={{ width: `${share(t[k], t.total)}%`, background: CAT[k].color }} />)}
    </div>
  )
}

function GainNote({ t }: { t: WealthTotals }) {
  const g = gainPct(t)
  return g == null ? null : <span className={tone(g)}>{pct(Math.round(g * 10) / 10)} on {inr(t.invested)} invested</span>
}

function PersonCard({ name, t, family, live }: { name: string; t: WealthTotals; family: number; live: boolean }) {
  return (
    <Card className="gap-3">
      <CardContent className="space-y-3">
        <div className="flex items-start justify-between gap-2">
          <div>
            <div className="flex items-center gap-2 text-sm text-muted-foreground">{name}
              {live && <Badge variant="secondary" className="gap-1 text-[10px]"><LuRadio className="size-3" /> Upstox live</Badge>}</div>
            <div className="text-2xl font-semibold tabular-nums">{inr(t.total)}</div>
            <div className="text-xs"><GainNote t={t} /></div>
          </div>
          <div className="text-right">
            <div className="text-2xl font-semibold tabular-nums text-muted-foreground">{Math.round(share(t.total, family))}%</div>
            <div className="text-xs text-muted-foreground">of family</div>
          </div>
        </div>
        <StackBar t={t} />
        <ul className="grid grid-cols-2 gap-x-4 gap-y-1.5 text-sm sm:grid-cols-3">
          {CATS.map((k) => (
            <li key={k} className={cn(t[k] <= 0 && 'opacity-40')}>
              <div className="flex items-center gap-1 text-xs text-muted-foreground"><span className="size-2 rounded-full" style={{ background: CAT[k].color }} />{CAT[k].short}</div>
              <div className="font-medium tabular-nums">{inr(t[k])}</div>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  )
}

/** Types down the side, people across, totals on both. */
function TotalsTable({ w }: { w: Wealth }) {
  return (
    <Table className="text-xs sm:text-sm [&_td]:px-1.5 [&_th]:px-1.5 sm:[&_td]:px-2 sm:[&_th]:px-2">
      <TableHeader>
        <TableRow>
          <TableHead>Type</TableHead>
          {w.people.map((p) => <TableHead key={p} className="text-right">{p}</TableHead>)}
          <TableHead className="text-right">Total</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {CATS.map((k) => (
          <TableRow key={k}>
            <TableCell><span className="flex items-center gap-1.5"><span className="size-2 shrink-0 rounded-full" style={{ background: CAT[k].color }} />
              <span className="sm:hidden">{CAT[k].short}</span><span className="hidden sm:inline">{CAT[k].label}</span></span></TableCell>
            {w.people.map((p) => <TableCell key={p} className="text-right tabular-nums">{inr(w.by_person[p]?.[k] ?? 0)}</TableCell>)}
            <TableCell className="text-right font-medium tabular-nums">{inr(w.overall[k])}</TableCell>
          </TableRow>
        ))}
      </TableBody>
      <TableFooter>
        <TableRow>
          <TableCell className="font-semibold">Total</TableCell>
          {w.people.map((p) => <TableCell key={p} className="text-right font-semibold tabular-nums">{inr(w.by_person[p]?.total ?? 0)}</TableCell>)}
          <TableCell className="text-right font-bold tabular-nums sm:text-base">{inr(w.overall.total)}</TableCell>
        </TableRow>
      </TableFooter>
    </Table>
  )
}

type ItemForm = { id?: number; owner: string; category: WealthCategory; name: string; value: string; invested: string; note: string }

function ItemDialog({ form, w, onClose }: { form: ItemForm; w: Wealth; onClose: () => void }) {
  const a = useWealthActions()
  const [f, setF] = useState<ItemForm>(form)
  const [error, setError] = useState('')
  const busy = a.add.isPending || a.update.isPending
  const set = (k: keyof ItemForm, v: string) => setF((x) => ({ ...x, [k]: v }))
  const fromUpstox = f.owner === w.upstox_owner && w.upstox_categories.includes(f.category)

  const save = async (e: FormEvent) => {
    e.preventDefault()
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
    <Dialog open onOpenChange={(o) => !o && !busy && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{f.id ? 'Edit entry' : 'Add an entry'}</DialogTitle>
          <DialogDescription>Type any name and today’s value. The invested amount is optional (it shows the gain).</DialogDescription>
        </DialogHeader>
        <form id="wealth-item" onSubmit={save} className="grid gap-3">
          {error && <Alert variant="destructive"><AlertDescription>{error}</AlertDescription></Alert>}
          <div className="grid grid-cols-2 gap-3">
            <div className="grid gap-1.5">
              <Label>Whose</Label>
              <Select value={f.owner} onValueChange={(v) => set('owner', v)}>
                <SelectTrigger className="w-full" aria-label="Whose"><SelectValue /></SelectTrigger>
                <SelectContent>{w.people.map((p) => <SelectItem key={p} value={p}>{p}</SelectItem>)}</SelectContent>
              </Select>
            </div>
            <div className="grid gap-1.5">
              <Label>Type</Label>
              <Select value={f.category} onValueChange={(v) => set('category', v)}>
                <SelectTrigger className="w-full" aria-label="Type"><SelectValue /></SelectTrigger>
                <SelectContent>{CATS.map((k) => <SelectItem key={k} value={k}>{CAT[k].label}</SelectItem>)}</SelectContent>
              </Select>
            </div>
          </div>
          {fromUpstox && !f.id && (
            <Alert><AlertDescription>{f.owner}’s {CAT[f.category].label.toLowerCase()} in Upstox are added automatically — only add ones held elsewhere.</AlertDescription></Alert>
          )}
          <div className="grid gap-1.5">
            <Label htmlFor="w-name">Name</Label>
            <Input id="w-name" value={f.name} onChange={(e) => set('name', e.target.value)} placeholder={CAT[f.category].hint} required />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div className="grid gap-1.5">
              <Label htmlFor="w-value">{f.category === 'bank' ? 'Balance (₹)' : 'Current value (₹)'}</Label>
              <Input id="w-value" type="number" inputMode="decimal" min={0} step="any" value={f.value} onChange={(e) => set('value', e.target.value)} required />
            </div>
            <div className="grid gap-1.5">
              <Label htmlFor="w-invested">Invested (₹, optional)</Label>
              <Input id="w-invested" type="number" inputMode="decimal" min={0} step="any" value={f.invested} onChange={(e) => set('invested', e.target.value)} />
            </div>
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="w-note">Note</Label>
            <Input id="w-note" value={f.note} onChange={(e) => set('note', e.target.value)} placeholder="account no. last 4, matures Mar 2028, coupon 9% …" />
          </div>
        </form>
        <DialogFooter className="gap-2">
          <Button variant="outline" onClick={onClose} disabled={busy}>Cancel</Button>
          <Button type="submit" form="wealth-item" disabled={busy}>{busy && <LuLoaderCircle className="animate-spin" />} Save</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function SettingsDialog({ w, onClose }: { w: Wealth; onClose: () => void }) {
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
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader><DialogTitle>People</DialogTitle><DialogDescription>Who is on the dashboard, and whose equity, mutual funds and gold bonds come from this app’s Upstox account.</DialogDescription></DialogHeader>
        <div className="grid gap-3">
          {error && <Alert variant="destructive"><AlertDescription>{error}</AlertDescription></Alert>}
          <div className="grid gap-1.5">
            <Label htmlFor="w-people">People (comma separated)</Label>
            <Input id="w-people" value={people} onChange={(e) => setPeople(e.target.value)} />
          </div>
          <div className="grid gap-1.5">
            <Label>Upstox account belongs to</Label>
            <Select value={names.includes(owner) ? owner : 'none'} onValueChange={setOwner}>
              <SelectTrigger className="w-full" aria-label="Upstox owner"><SelectValue /></SelectTrigger>
              <SelectContent>
                {names.map((p) => <SelectItem key={p} value={p}>{p}</SelectItem>)}
                <SelectItem value="none">Don’t use Upstox</SelectItem>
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

function Money({ value, invested }: { value: number; invested: number | null }) {
  const gain = invested != null && invested > 0 ? value - invested : null
  return (
    <div className="shrink-0 text-right">
      <div className="text-sm font-semibold tabular-nums">{inr(value)}</div>
      {gain != null && <div className={cn('text-xs tabular-nums', tone(gain))}>{gain >= 0 ? '+' : ''}{pnlInr(gain)}</div>}
    </div>
  )
}

function ItemRow({ it, onEdit, onDelete }: { it: WealthItem; onEdit: () => void; onDelete: () => void }) {
  return (
    <li className="flex items-center gap-3 py-2.5">
      <div className="min-w-0 flex-1">
        <div className="truncate text-sm font-medium">{it.name}</div>
        <div className="truncate text-xs text-muted-foreground">{it.owner}{it.invested != null ? ` · invested ${inr(it.invested)}` : ''}{it.note ? ` · ${it.note}` : ''}</div>
      </div>
      <Money value={it.value} invested={it.invested} />
      <div className="flex shrink-0">
        <Button variant="ghost" size="icon" className="size-8" aria-label={`Edit ${it.name}`} onClick={onEdit}><LuPencil /></Button>
        <Button variant="ghost" size="icon" className="size-8" aria-label={`Delete ${it.name}`} onClick={onDelete}><LuTrash2 /></Button>
      </div>
    </li>
  )
}

/** One Upstox line per type (live, read-only), opening to the holdings in it. */
function UpstoxRow({ owner, part, cat }: { owner: string; part: WealthUpstoxPart; cat: WealthCategory }) {
  const [open, setOpen] = useState(false)
  const noun = cat === 'mf' ? 'fund' : cat === 'gold' ? 'holding' : 'stock'
  return (
    <li className="py-2.5">
      <button type="button" className="flex w-full items-center gap-3 text-left" onClick={() => setOpen(!open)} disabled={!part.ok || !part.count} aria-expanded={open}>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2 text-sm font-medium">Upstox <Badge variant="secondary" className="gap-1 text-[10px]"><LuRadio className="size-3" /> live</Badge></div>
          <div className="truncate text-xs text-muted-foreground">
            {owner} · {part.ok ? `${part.count} ${noun}${part.count === 1 ? '' : 's'}` : `not read: ${part.error}`}
          </div>
        </div>
        {part.ok && <Money value={part.value} invested={part.invested || null} />}
        <span className="flex w-16 shrink-0 justify-end">{part.ok && part.count > 0 && <LuChevronDown className={cn('size-4 transition-transform', open && 'rotate-180')} />}</span>
      </button>
      {open && (
        <ul className="mt-2 space-y-1.5 rounded-lg bg-muted/40 p-2">
          {part.items.map((x, i) => (
            <li key={`${x.name}-${i}`} className="flex items-center gap-3 text-xs">
              <div className="min-w-0 flex-1"><div className="truncate font-medium">{x.name}</div>
                <div className="truncate text-muted-foreground">{[x.detail, x.qty != null ? `${x.qty} qty` : null].filter(Boolean).join(' · ')}</div></div>
              <Money value={x.value} invested={x.invested || null} />
            </li>
          ))}
        </ul>
      )}
    </li>
  )
}

/** Family wealth: Madhu, Meena … × equity, mutual funds, gold, bonds, bank, FD/PPF — with totals and charts. */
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
  const up = w.upstox
  const shown = (owner: string) => who === 'all' || who === owner
  const newItem = (category: WealthCategory = 'bank'): ItemForm => ({ owner: who !== 'all' ? who : w.people[0], category, name: '', value: '', invested: '', note: '' })
  const edit = (it: WealthItem): ItemForm => ({ id: it.id, owner: it.owner, category: it.category, name: it.name, value: String(it.value), invested: it.invested == null ? '' : String(it.invested), note: it.note || '' })
  const askDelete = (it: WealthItem) => setConfirm({
    title: `Delete ${it.name}?`, description: `${it.owner} · ${CAT[it.category].label} · ${inr(it.value)}`, confirm: 'Delete',
    onConfirm: () => a.remove.mutate(it.id, { onSuccess: () => { toast.success('Entry deleted'); setConfirm(null) }, onError: (e) => toast.error(e.message) }),
  })
  const upstoxShown = !!up && !!w.upstox_owner && shown(w.upstox_owner)
  const failed = up ? Object.entries(up.parts).filter(([, p]) => p && !p.ok) : []

  return (
    <div className="space-y-4">
      {/* overview: total + allocation ring */}
      <Card>
        <CardContent className="flex flex-col gap-5 lg:flex-row lg:items-center">
          <div className="space-y-1 lg:w-64">
            <div className="flex items-center gap-1.5 text-sm text-muted-foreground"><LuWallet className="size-4" /> Family total</div>
            <div className="text-4xl font-bold tracking-tight tabular-nums">{inr(o.total)}</div>
            <div className="text-sm"><GainNote t={o} /></div>
            <div className="pt-2 text-sm text-muted-foreground">
              {w.people.map((p) => <div key={p} className="flex justify-between gap-3"><span>{p}</span><span className="tabular-nums text-foreground">{inr(w.by_person[p]?.total ?? 0)}</span></div>)}
            </div>
          </div>
          <div className="flex flex-1 flex-col items-center gap-5 sm:flex-row">
            <Donut t={o} />
            <Legend t={o} />
          </div>
        </CardContent>
      </Card>

      {failed.length > 0 && (
        <Alert><AlertDescription>
          From Upstox, {failed.map(([k]) => CAT[k as WealthCategory].label.toLowerCase()).join(' and ')} couldn’t be read right now ({failed[0][1]?.error}).
          {' '}{w.upstox_owner}’s totals show only what’s typed in for those — connect Upstox to add them.
        </AlertDescription></Alert>
      )}

      <div className="grid gap-3 md:grid-cols-2">
        {w.people.map((p) => <PersonCard key={p} name={p} t={w.by_person[p]} family={o.total} live={!!up?.ok && w.upstox_owner === p} />)}
      </div>

      <Section title={<span className="flex items-center gap-2"><LuUsers /> Totals</span>} description="Today’s value by type and person."
        actions={<Button size="sm" variant="ghost" onClick={() => setSettings(true)}><LuSettings2 /> People</Button>}>
        <TotalsTable w={w} />
      </Section>

      <Section title="Entries"
        description={w.upstox_owner
          ? `${w.upstox_owner}’s equity, mutual funds and gold bonds come live from Upstox. Everything else is typed in — update the values now and then.`
          : 'Everything is typed in — update the values now and then.'}
        actions={<Button size="sm" onClick={() => setForm(newItem())}><LuPlus /> Add</Button>}>
        <Tabs value={who} onChange={setWho} items={[{ id: 'all', label: 'All' }, ...w.people.map((p) => ({ id: p, label: p }))]} />
        <div className="mt-3 space-y-4">
          {CATS.map((k) => {
            const items = w.items.filter((it) => it.category === k && shown(it.owner))
            const part = upstoxShown && w.upstox_categories.includes(k) ? up?.parts[k] : undefined
            const sum = items.reduce((s, it) => s + it.value, 0) + (part?.ok ? part.value : 0)
            const Icon = CAT[k].icon
            return (
              <div key={k} className="rounded-xl border">
                <div className="flex items-center gap-2 border-b px-3 py-2">
                  <span className={cn('flex size-7 items-center justify-center rounded-lg bg-muted', CAT[k].text)}><Icon className="size-4" /></span>
                  <span className="text-sm font-medium">{CAT[k].label}</span>
                  <span className="ml-auto text-sm font-semibold tabular-nums">{inr(sum)}</span>
                  <Button variant="ghost" size="icon" className="size-7" aria-label={`Add ${CAT[k].label}`} onClick={() => setForm(newItem(k))}><LuPlus /></Button>
                </div>
                <ul className="divide-y px-3">
                  {part && <UpstoxRow owner={w.upstox_owner as string} part={part} cat={k} />}
                  {items.map((it) => <ItemRow key={it.id} it={it} onEdit={() => setForm(edit(it))} onDelete={() => askDelete(it)} />)}
                  {!part && items.length === 0 && <li className="py-2.5 text-xs text-muted-foreground">Nothing yet — tap + to add ({CAT[k].hint}).</li>}
                </ul>
              </div>
            )
          })}
        </div>
      </Section>

      {form && <ItemDialog key={form.id ?? `new-${form.category}`} form={form} w={w} onClose={() => setForm(null)} />}
      {settings && <SettingsDialog w={w} onClose={() => setSettings(false)} />}
      <ConfirmDialog open={confirm} onClose={() => setConfirm(null)} busy={a.remove.isPending} />
    </div>
  )
}
