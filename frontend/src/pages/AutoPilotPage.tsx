import { useEffect, useMemo, useState, type ReactNode } from 'react'
import {
  LuBan, LuBot, LuCircleCheck, LuLoaderCircle, LuPause, LuPlay, LuRefreshCw, LuSquare, LuTriangleAlert,
} from 'react-icons/lu'
import type { AutoPilotStatus, DayPlan, PlanConfig, PlanEvent, PlanForm } from '@/types/api'
import type { OptionOrderRequest } from '../api/queries'
import type { Tone } from '../components/badges'
import { ACTIVE_PLAN, PlanStatus } from '@/constants'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { toast } from '@/lib/toast'
import { cn } from '@/lib/utils'
import { useAutoPilot, useAutoPilotActions } from '../api/queries'
import ConfirmDialog, { type ConfirmRequest } from '../components/ConfirmDialog'
import OptionOrderDialog from '../components/OptionOrderDialog'
import Section from '../components/Section'
import Stat from '../components/Stat'
import { StockMultiPicker } from '../components/StockPicker'
import { UpstoxError } from '../components/UpstoxConnect'
import { ToneBadge } from '../components/badges'
import { dateTime, inr, tone } from '../format'
import { PositionCard, isActive } from './EmaPositionsPage'

const STORE = 'autopilot-plan'
const PLAN_TONE: Record<string, Tone> = { armed: 'warning', running: 'success', paused: 'warning', stopped: 'danger', done: 'muted' }
const PLAN_LABEL: Record<string, string> = { armed: 'Waiting for the start time', running: 'Running', paused: 'Paused', stopped: 'Stopped', done: 'Finished' }
const EVENT_TONE: Record<string, string> = { trade: 'text-foreground font-medium', warn: 'text-warning', error: 'text-destructive', info: 'text-muted-foreground' }

/** The plan form, kept in this browser between days. */
function usePlanForm(defaults: PlanConfig | undefined) {
  const [saved, setSaved] = useState<Partial<PlanForm>>(() => {
    try { return JSON.parse(localStorage.getItem(STORE) || '{}') || {} } catch { return {} }
  })
  useEffect(() => { localStorage.setItem(STORE, JSON.stringify(saved)) }, [saved])
  const form = useMemo<PlanForm | null>(() => (defaults ? { ...defaults, ...saved } as PlanForm : null), [defaults, saved])
  return { form, update: (patch: Partial<PlanForm>) => setSaved((s) => ({ ...s, ...patch })), reset: () => setSaved({}) }
}

function Field({ label, hint, children }: { label: ReactNode; hint?: ReactNode; children: ReactNode }) {
  return (
    <div className="grid gap-1.5">
      <Label className="text-xs text-muted-foreground">{label}</Label>
      {children}
      {hint && <p className="text-[11px] text-muted-foreground">{hint}</p>}
    </div>
  )
}

function Num({ value, onChange, step = 1, min = 0 }: { value: number | ''; onChange: (v: number | '') => void; step?: number; min?: number }) {
  return <Input type="number" inputMode="decimal" step={step} min={min} value={value ?? ''} onChange={(e) => onChange(e.target.value === '' ? '' : Number(e.target.value))} />
}

// ─────────────────────────────────────────────────────────────── plan builder
function PlanBuilder({ st }: { st: AutoPilotStatus }) {
  const { form, update, reset } = usePlanForm(st.defaults)
  const { preview } = useAutoPilotActions()
  const [reviewing, setReviewing] = useState(false)
  if (!form) return null
  const set = <K extends keyof PlanForm>(k: K) => (v: PlanForm[K]) => update({ [k]: v } as Partial<PlanForm>)
  const per = Number(form.budget) && Number(form.max_positions) ? Number(form.budget) / Number(form.max_positions) : null
  const review = () => {
    setReviewing(true)
    preview.mutate(form, { onError: (e) => { toast.error('Plan not valid', { description: e.message }); setReviewing(false) } })
  }

  return (
    <div className="space-y-4">
      <Section title="1 · What to trade" description={`Pick ${st.limits.max_stocks > 0 ? `up to ${st.limits.max_stocks}` : 'any number of'} stocks from any NSE index list — or select a whole list — (bought as intraday shares) and/or indices (traded with options). The budget, positions-at-once and loss limits still cap the money used.`}>
        <StockMultiPicker value={form.instruments || []} onChange={(v) => update({ instruments: v })} max={st.limits.max_stocks} />
      </Section>

      <Section title="2 · Money and limits" description="The autopilot never uses more than the budget, and stops for the day at the loss limit.">
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          <Field label="Budget (₹)" hint={`most money in trades at once · cap ${inr(st.limits.max_budget)}`}><Num value={form.budget} onChange={set('budget')} step={5000} min={1} /></Field>
          <Field label="Positions at once" hint={per ? `≈ ${inr(per)} each` : undefined}><Num value={form.max_positions} onChange={set('max_positions')} min={1} /></Field>
          <Field label="Trades per day" hint="entries, whole day"><Num value={form.max_trades} onChange={set('max_trades')} min={1} /></Field>
          <Field label="Day loss limit (₹)" hint="sell all + stop when reached"><Num value={form.max_loss} onChange={set('max_loss')} step={100} min={1} /></Field>
        </div>
      </Section>

      <Section title="3 · Exits" description="Watched on the live price every 30 seconds. A bearish crossover also sells shares; for indices it flips the option.">
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          <Field label="Shares: stop-loss %"><Num value={form.stop_loss_pct} onChange={set('stop_loss_pct')} step={0.1} /></Field>
          <Field label="Shares: target % (0 = off)"><Num value={form.target_pct} onChange={set('target_pct')} step={0.1} /></Field>
          <Field label="Options: stop-loss % of premium"><Num value={form.option_stop_pct} onChange={set('option_stop_pct')} step={5} /></Field>
          <Field label="Options: target % of premium"><Num value={form.option_target_pct} onChange={set('option_target_pct')} step={5} /></Field>
        </div>
      </Section>

      <Section title="4 · Signal and times" description="IST. The first minutes after 9:15 are the most volatile — starting at 9:30 skips them.">
        <div className="grid grid-cols-2 gap-3 md:grid-cols-6">
          <Field label="Candles">
            <Select value={String(form.timeframe)} onValueChange={(v) => update({ timeframe: v as PlanConfig['timeframe'] })}>
              <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
              <SelectContent>{st.limits.timeframes.map((t) => <SelectItem key={t} value={t}>{t.replace('m', ' min')}</SelectItem>)}</SelectContent>
            </Select>
          </Field>
          <Field label="Fast EMA"><Num value={form.fast} onChange={set('fast')} min={1} /></Field>
          <Field label="Slow EMA"><Num value={form.slow} onChange={set('slow')} min={2} /></Field>
          <Field label="Start"><Input type="time" value={String(form.start_time)} onChange={(e) => update({ start_time: e.target.value })} /></Field>
          <Field label="Last new trade"><Input type="time" value={String(form.last_entry_time)} onChange={(e) => update({ last_entry_time: e.target.value })} /></Field>
          <Field label="Square-off (sell all)"><Input type="time" value={String(form.squareoff_time)} onChange={(e) => update({ squareoff_time: e.target.value })} /></Field>
        </div>
      </Section>

      <div className="flex flex-wrap items-center gap-2">
        <Button size="lg" onClick={review} disabled={preview.isPending || !(form.instruments || []).length}>
          {preview.isPending ? <LuLoaderCircle className="animate-spin" /> : <LuBot />} Review plan for today
        </Button>
        <Button variant="ghost" onClick={reset}>Reset to defaults</Button>
        <span className="text-xs text-muted-foreground">Nothing starts until you confirm the plan.</span>
      </div>
      {reviewing && preview.data && <ArmDialog pv={preview.data} onClose={() => { setReviewing(false); preview.reset() }} onRecheck={review} />}
    </div>
  )
}

// ─────────────────────────────────────────────────────────────── confirmation
function ArmDialog({ pv, onClose, onRecheck }: { pv: NonNullable<ReturnType<typeof useAutoPilotActions>['preview']['data']>; onClose: () => void; onRecheck: () => void }) {
  const { arm } = useAutoPilotActions()
  const [ack, setAck] = useState(false)
  const [typed, setTyped] = useState('')
  const [left, setLeft] = useState(pv.expires_in || 0)
  const live = pv.mode === 'live'
  useEffect(() => { setLeft(pv.expires_in || 0); setAck(false); setTyped('') }, [pv])
  useEffect(() => {
    if (!left) return undefined
    const t = setTimeout(() => setLeft((v) => v - 1), 1000)
    return () => clearTimeout(t)
  }, [left])
  const can = pv.confirm_token && ack && left > 0 && !arm.isPending && (!live || typed.trim().toUpperCase() === 'START')
  const start = () => pv.confirm_token && arm.mutate(pv.confirm_token, {
    onSuccess: () => { toast.success(`Autopilot armed${live ? '' : ' (paper)'}`, { description: `Starts at ${pv.plan.start_time}` }); onClose() },
    onError: (e) => toast.error('Couldn’t start the plan', { description: e.message }),
  })

  return (
    <Dialog open onOpenChange={(o) => !o && !arm.isPending && onClose()}>
      <DialogContent className="max-h-[92svh] overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2"><LuBot /> Start today’s autopilot {live ? <ToneBadge tone="danger">REAL money</ToneBadge> : <ToneBadge tone="warning">paper</ToneBadge>}</DialogTitle>
          <DialogDescription>
            {live ? 'Once started it places real Upstox orders by itself, without asking again, inside these limits.'
              : 'Paper trading: every fill is simulated with virtual money. Nothing is sent to Upstox.'}
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <ol className="ml-5 list-decimal space-y-1 text-sm">{pv.steps.map((s) => <li key={s}>{s}</li>)}</ol>
          <ul className="space-y-1.5 text-sm">
            {pv.checks.map((c) => {
              const Icon = c.ok ? LuCircleCheck : c.blocking ? LuBan : LuTriangleAlert
              return (
                <li key={c.check} className="flex gap-2">
                  <Icon className={cn('mt-0.5 size-4 shrink-0', c.ok ? 'text-success' : c.blocking ? 'text-destructive' : 'text-warning')} />
                  <span><b>{c.check}</b> <span className="text-muted-foreground">— {c.detail}</span></span>
                </li>
              )
            })}
          </ul>
          {!!pv.blocked_by.length && (
            <Alert variant="destructive"><AlertTitle>Can’t start this plan</AlertTitle><AlertDescription>Fix: {pv.blocked_by.join(', ')}</AlertDescription></Alert>
          )}
          {pv.confirm_token && (
            <div className={cn('space-y-3 rounded-lg border p-3 text-sm', live ? 'border-destructive/40 bg-destructive/5' : 'border-warning/40 bg-warning/5')}>
              <label className="flex items-start gap-2">
                <Checkbox checked={ack} onCheckedChange={(v) => setAck(!!v)} className="mt-0.5" />
                <span>I understand the autopilot will <b>buy and sell by itself</b> today with {live ? <b>my real money</b> : 'virtual money'} — up to {inr(pv.plan.budget)} in trades,
                  stopping after a loss of {inr(pv.plan.max_loss)} — and that I can pause or stop it at any time.</span>
              </label>
              {live && (
                <div className="grid gap-1">
                  <Label htmlFor="start-word" className="text-xs text-muted-foreground">Type <b className="text-foreground">START</b> to confirm</Label>
                  <Input id="start-word" value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" className="h-8" />
                </div>
              )}
            </div>
          )}
        </div>
        <DialogFooter className="gap-2">
          {pv.confirm_token && (left > 0 ? <span className="mr-auto self-center text-xs text-muted-foreground">confirm within {left}s</span>
            : <Button variant="ghost" size="sm" className="mr-auto" onClick={onRecheck}><LuRefreshCw /> Check again</Button>)}
          <Button variant="outline" onClick={onClose} disabled={arm.isPending}>Cancel</Button>
          <Button variant={live ? 'destructive' : 'default'} onClick={start} disabled={!can}>
            {arm.isPending ? <LuLoaderCircle className="animate-spin" /> : <LuPlay />} Start {live ? 'real' : 'paper'} autopilot
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

// ─────────────────────────────────────────────────────────────── a running plan
function ActivityLog({ events }: { events: PlanEvent[] }) {
  if (!events.length) return <p className="text-sm text-muted-foreground">Nothing yet.</p>
  return (
    <ul className="max-h-96 space-y-1.5 overflow-y-auto text-sm">
      {events.map((e) => (
        <li key={e.id} className="flex gap-3">
          <span className="w-12 shrink-0 tabular-nums text-muted-foreground">{e.time.slice(11, 16)}</span>
          <span className={EVENT_TONE[e.level]}>{e.symbol && <b className="mr-1">{e.symbol}</b>}{e.message}</span>
        </li>
      ))}
    </ul>
  )
}

function RunningPlan({ st, plan }: { st: AutoPilotStatus; plan: DayPlan }) {
  const { pause, stop } = useAutoPilotActions()
  const [confirm, setConfirm] = useState<ConfirmRequest | null>(null)
  const [order, setOrder] = useState<OptionOrderRequest | null>(null)
  const c = plan.config
  const pnl = st.pnl
  const active = ACTIVE_PLAN.includes(plan.status)
  const open = st.positions.filter(isActive)
  const closed = st.positions.filter((p) => !isActive(p))
  const busy = pause.isPending || stop.isPending

  const askStop = () => setConfirm({
    title: 'Stop the autopilot and sell everything?',
    description: `${open.length} open position(s) will be sold now${plan.mode === 'live' ? ' with real orders' : ''}. The plan ends for today.`,
    confirm: 'Stop and sell all',
    onConfirm: () => stop.mutate(plan.id, {
      onSuccess: () => { toast.success('Autopilot stopped'); setConfirm(null) },
      onError: (e) => toast.error('Stop failed', { description: e.message }),
    }),
  })

  return (
    <div className="space-y-4">
      <div className={cn('flex flex-col gap-3 rounded-xl border p-4 sm:flex-row sm:items-center',
        plan.status === 'running' ? 'border-success/40 bg-success/5' : active ? 'border-warning/40 bg-warning/5' : '')}>
        <span className="flex size-12 shrink-0 items-center justify-center rounded-full bg-primary/10 text-primary"><LuBot className="size-6" /></span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-lg font-semibold">Plan #{plan.id}</span>
            <ToneBadge tone={PLAN_TONE[plan.status]}>{PLAN_LABEL[plan.status]}</ToneBadge>
            {plan.mode === 'paper' ? <ToneBadge tone="warning">paper</ToneBadge> : <ToneBadge tone="danger">real money</ToneBadge>}
          </div>
          <p className="text-sm text-muted-foreground">
            {c.instruments.map((i) => i.symbol).join(', ')} · {c.timeframe} candles · {c.fast}/{c.slow} EMA · {c.start_time}–{c.squareoff_time}
          </p>
          {plan.end_reason && <p className="text-sm">{plan.end_reason}</p>}
        </div>
        {active && (
          <div className="flex flex-wrap gap-2">
            {plan.status === PlanStatus.Paused
              ? <Button variant="outline" disabled={busy || !!plan.state?.ending} onClick={() => pause.mutate({ id: plan.id, paused: false })}><LuPlay /> Resume</Button>
              : <Button variant="outline" disabled={busy} onClick={() => pause.mutate({ id: plan.id, paused: true })}><LuPause /> Pause</Button>}
            <Button variant="destructive" disabled={busy} onClick={askStop}><LuSquare /> Stop &amp; sell all</Button>
          </div>
        )}
      </div>

      {pnl && (
        <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
          <Stat label="Day P&L" value={inr(pnl.total)} valueClass={tone(pnl.total)} note={`booked ${inr(pnl.realised)} · open ${inr(pnl.unrealised)}`} />
          <Stat label="Loss limit left" value={inr(c.max_loss + Math.min(0, pnl.total))} note={`of ${inr(c.max_loss)}`}
            valueClass={pnl.total < -c.max_loss * 0.7 ? 'text-destructive' : ''} />
          <Stat label="Money in trades" value={inr(pnl.in_use)} note={`budget ${inr(c.budget)} · ${pnl.open} of ${c.max_positions} positions`} />
          <Stat label="Trades used" value={`${pnl.entries} / ${c.max_trades}`} note={`stop-loss ${c.stop_loss_pct}% · target ${c.target_pct}% (shares)`} />
        </div>
      )}

      <div className="grid gap-4 xl:grid-cols-2">
        <Section title="Positions" description="Exit one by hand any time (asks for confirmation).">
          <div className="space-y-2">
            {!st.positions.length && <p className="text-sm text-muted-foreground">No trades yet — waiting for a fresh crossover.</p>}
            {open.map((p) => <PositionCard key={p.id} p={p} onExit={active ? (id) => setOrder({ exitId: id }) : undefined} />)}
            {closed.map((p) => <PositionCard key={p.id} p={p} />)}
          </div>
        </Section>
        <Section title="Activity" description="Everything the autopilot saw and did, newest first.">
          <ActivityLog events={st.events} />
        </Section>
      </div>

      <ConfirmDialog open={confirm} onClose={() => setConfirm(null)} busy={stop.isPending} />
      {order && <OptionOrderDialog request={order} onClose={() => setOrder(null)} />}
    </div>
  )
}

function History({ st }: { st: AutoPilotStatus }) {
  const rows = st.history.filter((h) => h.id !== st.plan?.id)
  if (!rows.length) return null
  return (
    <Section title="Past day plans">
      <ul className="divide-y text-sm">
        {rows.map((h) => (
          <li key={h.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
            <span className="min-w-0">
              <b>{h.date}</b> <span className="text-muted-foreground">#{h.id} · {h.stocks.join(', ')} · budget {inr(h.budget)}</span>
              {h.end_reason && <span className="block text-xs text-muted-foreground">{h.end_reason}</span>}
            </span>
            <span className="flex items-center gap-2">
              {h.mode === 'paper' && <ToneBadge tone="warning">paper</ToneBadge>}
              <ToneBadge tone={PLAN_TONE[h.status]}>{h.status}</ToneBadge>
              <span className="text-muted-foreground">{h.trades} trades</span>
              <span className={cn('font-medium tabular-nums', tone(h.pnl))}>{inr(h.pnl)}</span>
            </span>
          </li>
        ))}
      </ul>
    </Section>
  )
}

export default function AutoPilotPage() {
  const q = useAutoPilot()
  const st = q.data
  if (q.error) return <UpstoxError error={q.error} />
  if (!st) return <div className="flex justify-center p-8 text-muted-foreground"><LuLoaderCircle className="size-6 animate-spin" /></div>
  const plan = st.plan
  const showPlan = plan && ACTIVE_PLAN.includes(plan.status)
  return (
    <div className="space-y-4">
      {!plan && (
        <Alert>
          <LuBot />
          <AlertTitle>Let the system trade today for you</AlertTitle>
          <AlertDescription>
            Pick stocks, set a budget and limits, and confirm once. On every new candle it checks the {st.defaults.fast}/{st.defaults.slow} EMA
            crossover of each stock, buys on bullish ones, sells on bearish ones or at the stop-loss / target, and sells everything at
            the square-off time. {st.mode === 'paper' ? 'You are in PAPER mode: it uses virtual money.' : 'You are in LIVE mode: it uses real money — try it in paper mode first (Settings).'}
          </AlertDescription>
        </Alert>
      )}
      {plan && <RunningPlan st={st} plan={plan} />}
      {plan && !showPlan && (
        <h2 className="pt-2 text-base font-semibold">Today’s plan ended {dateTime(plan.ended_at).slice(11)} — start another one</h2>
      )}
      {!showPlan && <PlanBuilder st={st} />}
      <History st={st} />
    </div>
  )
}
