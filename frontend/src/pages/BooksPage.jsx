import { useMemo, useState } from 'react'
import { LuDownload, LuLoaderCircle, LuPlus, LuTrash2 } from 'react-icons/lu'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { toast } from '@/lib/toast'
import { cn } from '@/lib/utils'
import { useBookEntry, useBooks } from '../api/queries'
import ConfirmDialog from '../components/ConfirmDialog'
import DataTable from '../components/DataTable'
import Section from '../components/Section'
import Stat from '../components/Stat'
import StrategyBadge from '../components/StrategyBadge'
import Tabs from '../components/Tabs'
import { ToneBadge } from '../components/badges'
import { STRATEGIES, strategyName } from '../strategies'
import { inr, num, tone } from '../format'

const iso = (d) => d.toISOString().slice(0, 10)
function period(id) {
  const now = new Date()
  const y = now.getFullYear(), m = now.getMonth()
  if (id === 'month') return [iso(new Date(Date.UTC(y, m, 1))), null]
  if (id === 'last') return [iso(new Date(Date.UTC(y, m - 1, 1))), iso(new Date(Date.UTC(y, m, 0)))]
  if (id === 'fy') { const fy = m >= 3 ? y : y - 1; return [`${fy}-04-01`, `${fy + 1}-03-31`] }   // Indian financial year
  return [null, null]
}
const KIND_TONE = { trade: 'muted', charge: 'danger', income: 'success', deposit: 'success', withdrawal: 'warning' }
const blank = () => ({ kind: 'trade', date: iso(new Date()), strategy: STRATEGIES[0].id, side: 'LONG', symbol: '', qty: '',
  entry_price: '', exit_price: '', charges: '', amount: '', note: '' })

function Field({ label, children, className }) {
  return <div className={cn('grid gap-1.5', className)}><Label className="text-xs text-muted-foreground">{label}</Label>{children}</div>
}

function AddEntryDialog({ open, onClose, kinds }) {
  const [f, setF] = useState(blank)
  const { add } = useBookEntry()
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e?.target ? e.target.value : e }))
  const trade = f.kind === 'trade'
  const preview = trade && f.qty && f.entry_price && f.exit_price
    ? (Number(f.exit_price) - Number(f.entry_price)) * Number(f.qty) * (f.side === 'LONG' ? 1 : -1) - Number(f.charges || 0) : null
  const save = (e) => {
    e.preventDefault()
    add.mutate(f, {
      onSuccess: () => { toast.success('Entry added'); setF(blank()); onClose() },
      onError: (err) => toast.error('Couldn’t add the entry', { description: err.message }),
    })
  }
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-h-[90svh] overflow-y-auto sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Add to the books</DialogTitle>
          <DialogDescription>For trades you made outside the app (e.g. EMA option trades), charges, income and money you add or take out.</DialogDescription>
        </DialogHeader>
        <form onSubmit={save} className="grid grid-cols-2 gap-3">
          <Field label="Type" className="col-span-2 sm:col-span-1">
            <Select value={f.kind} onValueChange={set('kind')}>
              <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
              <SelectContent>{Object.entries(kinds || {}).map(([k, v]) => <SelectItem key={k} value={k}>{v}</SelectItem>)}</SelectContent>
            </Select>
          </Field>
          <Field label="Date" className="col-span-2 sm:col-span-1"><Input type="date" required value={f.date} onChange={set('date')} /></Field>
          {['trade', 'charge', 'income'].includes(f.kind) && (
            <Field label="System" className="col-span-2">
              <Select value={f.strategy || 'other'} onValueChange={(v) => setF((x) => ({ ...x, strategy: v === 'other' ? '' : v }))}>
                <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {STRATEGIES.map((s) => <SelectItem key={s.id} value={s.id}>{s.name}</SelectItem>)}
                  <SelectItem value="other">Other / not a system</SelectItem>
                </SelectContent>
              </Select>
            </Field>
          )}
          {trade ? (
            <>
              <Field label="Symbol" className="col-span-2 sm:col-span-1"><Input required placeholder="NIFTY 25000 CE" value={f.symbol} onChange={set('symbol')} /></Field>
              <Field label="Direction" className="col-span-2 sm:col-span-1">
                <Select value={f.side} onValueChange={set('side')}>
                  <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
                  <SelectContent><SelectItem value="LONG">Long (bought first)</SelectItem><SelectItem value="SHORT">Short (sold first)</SelectItem></SelectContent>
                </Select>
              </Field>
              <Field label="Quantity"><Input type="number" inputMode="decimal" required min="0" step="any" value={f.qty} onChange={set('qty')} /></Field>
              <Field label="Charges (₹)"><Input type="number" inputMode="decimal" min="0" step="any" value={f.charges} onChange={set('charges')} /></Field>
              <Field label={f.side === 'LONG' ? 'Buy price' : 'Sell price (entry)'}><Input type="number" inputMode="decimal" required min="0" step="any" value={f.entry_price} onChange={set('entry_price')} /></Field>
              <Field label={f.side === 'LONG' ? 'Sell price' : 'Buy-back price (exit)'}><Input type="number" inputMode="decimal" required min="0" step="any" value={f.exit_price} onChange={set('exit_price')} /></Field>
              {preview != null && <p className={cn('col-span-2 text-sm', tone(preview))}>Net P&L: {inr(preview)}</p>}
            </>
          ) : (
            <Field label="Amount (₹)" className="col-span-2"><Input type="number" inputMode="decimal" required min="0" step="any" value={f.amount} onChange={set('amount')} /></Field>
          )}
          <Field label="Note" className="col-span-2"><Input placeholder="optional" value={f.note} onChange={set('note')} /></Field>
          <DialogFooter className="col-span-2 gap-2 pt-2">
            <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>
            <Button type="submit" disabled={add.isPending}>{add.isPending && <LuLoaderCircle className="animate-spin" />} Add entry</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function exportCsv(rows) {
  const cols = ['date', 'kind', 'strategy', 'symbol', 'side', 'qty', 'entry_price', 'exit_price', 'charges', 'amount', 'source', 'note']
  const esc = (v) => (v == null ? '' : /[",\n]/.test(String(v)) ? `"${String(v).replace(/"/g, '""')}"` : String(v))
  const csv = [cols.join(','), ...rows.map((r) => cols.map((c) => esc(r[c])).join(','))].join('\n')
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }))
  a.download = `books-${iso(new Date())}.csv`
  a.click()
  URL.revokeObjectURL(a.href)
}

function Bars({ rows, labelKey, label }) {
  const max = Math.max(1, ...rows.map((r) => Math.abs(r.pnl)))
  if (!rows.length) return <p className="text-sm text-muted-foreground">Nothing in this period.</p>
  return (
    <ul className="space-y-2">
      {rows.map((r) => (
        <li key={r[labelKey]} className="grid grid-cols-[minmax(0,7rem)_1fr_auto] items-center gap-3 text-sm">
          <span className="truncate text-muted-foreground">{label(r)}</span>
          <div className="h-2 rounded-full bg-muted">
            <div className={cn('h-2 rounded-full', r.pnl >= 0 ? 'bg-success' : 'bg-destructive')} style={{ width: `${(Math.abs(r.pnl) / max) * 100}%` }} />
          </div>
          <span className={cn('w-24 text-right tabular-nums', tone(r.pnl))}>{inr(r.pnl)}</span>
        </li>
      ))}
    </ul>
  )
}

export default function BooksPage() {
  const [range, setRange] = useState('month')
  const [start, end] = useMemo(() => period(range), [range])
  const q = useBooks(start, end)
  const { remove } = useBookEntry()
  const [adding, setAdding] = useState(false)
  const [confirm, setConfirm] = useState(null)
  const m = q.data?.summary
  const rows = q.data?.entries || []

  const askDelete = (r) => setConfirm({
    title: 'Delete this entry?', description: `${r.date} · ${r.symbol || q.data.kinds[r.kind]} · ${inr(r.amount)}`,
    onConfirm: () => remove.mutate(r.entry_id, {
      onSuccess: () => { toast.success('Entry deleted'); setConfirm(null) },
      onError: (e) => toast.error('Delete failed', { description: e.message }),
    }),
  })

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Tabs value={range} onChange={setRange} items={[
          { id: 'month', label: 'This month' }, { id: 'last', label: 'Last month' }, { id: 'fy', label: 'This FY' }, { id: 'all', label: 'All time' },
        ]} />
        <div className="flex gap-2">
          <Button size="sm" variant="outline" onClick={() => exportCsv(rows)} disabled={!rows.length}><LuDownload /> CSV</Button>
          <Button size="sm" onClick={() => setAdding(true)}><LuPlus /> Add entry</Button>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <Stat label="Realised P&L" value={m ? inr(m.realised_pnl) : '—'} valueClass={tone(m?.realised_pnl)} note="trades + income − charges" />
        <Stat label="Trades" value={m?.trades ?? '—'} note={m?.win_rate_pct != null ? `${m.win_rate_pct}% winners · profit factor ${m.profit_factor ?? '—'}` : 'no closed trades'} />
        <Stat label="Charges & fees" value={m ? inr(m.charges) : '—'} note="brokerage, taxes, AMC …" />
        <Stat label="Money added" value={m ? inr(m.net_added) : '—'} note={m ? `${inr(m.deposits)} in · ${inr(m.withdrawals)} out` : ''} />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Section title="By system"><Bars rows={(m?.by_strategy || []).filter((r) => r.pnl || r.trades)} labelKey="strategy" label={(r) => strategyName(r.strategy)} /></Section>
        <Section title="By month"><Bars rows={[...(m?.by_month || [])].reverse()} labelKey="month" label={(r) => r.month} /></Section>
      </div>

      <Section title={`Entries (${rows.length})`} description="Closed trades from the app are added automatically. Add anything else with “Add entry”.">
        <DataTable rows={rows} pageSize={20} empty={q.isLoading ? 'Loading…' : q.error ? q.error.message : 'No entries in this period.'}
          initialSort={{ key: 'date', dir: 'desc' }} columns={[
            { key: 'date', label: 'Date', align: 'left' },
            { key: 'kind', label: 'Type', align: 'left', render: (r) => <ToneBadge tone={KIND_TONE[r.kind]}>{q.data?.kinds[r.kind] || r.kind}</ToneBadge> },
            { key: 'strategy', label: 'System', align: 'left', render: (r) => (r.strategy ? <StrategyBadge id={r.strategy} /> : '—') },
            { key: 'symbol', label: 'Symbol', align: 'left', render: (r) => <span className="font-medium">{r.symbol || '—'}</span> },
            { key: 'side', label: 'Side', render: (r) => r.side || '—' },
            { key: 'qty', label: 'Qty', render: (r) => (r.qty == null ? '—' : num(r.qty)) },
            { key: 'entry_price', label: 'Entry', render: (r) => num(r.entry_price) },
            { key: 'exit_price', label: 'Exit', render: (r) => num(r.exit_price) },
            { key: 'charges', label: 'Charges', render: (r) => (r.charges == null ? '—' : inr(r.charges)) },
            { key: 'amount', label: 'Amount', render: (r) => <span className={cn('font-medium', tone(r.amount))}>{inr(r.amount)}</span> },
            { key: 'note', label: 'Note', align: 'left', sortable: false, render: (r) => <span className="text-xs text-muted-foreground">{r.source === 'app' ? `app · ${r.note}` : r.note}</span> },
            { key: 'del', label: '', sortable: false, render: (r) => (r.source === 'manual'
              ? <Button size="xs" variant="ghost" className="text-destructive" aria-label="Delete entry" onClick={() => askDelete(r)}><LuTrash2 /></Button> : null) },
          ]} />
      </Section>

      <AddEntryDialog open={adding} onClose={() => setAdding(false)} kinds={q.data?.kinds} />
      <ConfirmDialog open={confirm} onClose={() => setConfirm(null)} busy={remove.isPending} />
    </div>
  )
}
