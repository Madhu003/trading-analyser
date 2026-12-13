/**
 * 52-week breakout — Autopilot: a weekly plan you confirm once. Every week it scans NIFTY 100 and buys the
 * fresh breakouts by itself (paper or real money, fixed when you confirm), with a stop-loss and target on each.
 */
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { LuBot, LuCircleCheck, LuCirclePause, LuCirclePlay, LuCircleStop, LuLoaderCircle, LuShieldCheck, LuTriangleAlert } from 'react-icons/lu'
import type { WeeklyPlanConfig, WeeklyPlanPreview, WeeklyPlanStatus } from '@/types/api'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/responsive-dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { toast } from '@/lib/toast'
import { cn } from '@/lib/utils'
import { api } from '../api/client'
import Section from '../components/Section'
import Stat from '../components/Stat'
import { ToneBadge } from '../components/badges'
import { dateTime, inr, pnlInr, tone } from '../format'

const KEY = ['weeklyPlan']
const FIELDS: { key: keyof WeeklyPlanConfig; label: string; hint: string; step: number }[] = [
  { key: 'per_stock', label: '₹ per stock', hint: 'invested in each new breakout', step: 500 },
  { key: 'max_stocks', label: 'Max stocks', hint: 'held at once', step: 1 },
  { key: 'budget', label: 'Budget (₹)', hint: 'most invested at once', step: 5000 },
  { key: 'max_loss', label: 'Loss limit (₹)', hint: 'stop buying after this loss', step: 1000 },
]

function useWeeklyPlan() {
  return useQuery({ queryKey: KEY, queryFn: api.weeklyPlan.status, refetchInterval: 30_000 })
}

export default function WeeklyPlanPage() {
  const q = useWeeklyPlan()
  const st = q.data
  if (!st) return <div className="flex justify-center p-8 text-muted-foreground"><LuLoaderCircle className="size-6 animate-spin" /></div>
  const running = st.plan && st.plan.status !== 'stopped'
  return (
    <div className="mx-auto max-w-4xl space-y-4">
      {running ? <PlanView st={st} /> : <PlanForm mode={st.mode} />}
      {st.plan?.status === 'stopped' && <PlanView st={st} />}
    </div>
  )
}

function ModeBadge({ mode }: { mode: 'live' | 'paper' }) {
  return mode === 'paper'
    ? <ToneBadge tone="warning">PAPER — virtual money</ToneBadge>
    : <ToneBadge tone="danger">REAL money — Upstox</ToneBadge>
}

function PlanForm({ mode }: { mode: 'live' | 'paper' }) {
  const qc = useQueryClient()
  const [cfg, setCfg] = useState<WeeklyPlanConfig>({ per_stock: 5000, max_stocks: 10, budget: 50000, max_loss: 10000 })
  const [pv, setPv] = useState<WeeklyPlanPreview | null>(null)
  const preview = useMutation({ mutationFn: api.weeklyPlan.preview, onSuccess: setPv })
  const arm = useMutation({
    mutationFn: api.weeklyPlan.arm,
    onSuccess: (st) => { qc.setQueryData(KEY, st); setPv(null); toast.success('Weekly plan started') },
  })
  return (
    <Section title="Autopilot — weekly plan" description="Confirm once. Every week it scans NIFTY 100 and buys the fresh 52-week breakouts by itself."
      actions={<ModeBadge mode={mode} />}>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {FIELDS.map((f) => (
          <div key={f.key} className="grid gap-1">
            <Label htmlFor={`wp-${f.key}`}>{f.label}</Label>
            <Input id={`wp-${f.key}`} type="number" inputMode="numeric" step={f.step} min={0} value={cfg[f.key]}
              onChange={(e) => setCfg({ ...cfg, [f.key]: Number(e.target.value) })} />
            <span className="text-xs text-muted-foreground">{f.hint}</span>
          </div>
        ))}
      </div>
      <ul className="mt-4 space-y-1 text-sm text-muted-foreground">
        <li className="flex gap-2"><LuShieldCheck className="mt-0.5 shrink-0 text-success" />Each buy gets the system's stop-loss and target{mode === 'live' ? ' as an Upstox GTT' : ''}.</li>
        <li className="flex gap-2"><LuShieldCheck className="mt-0.5 shrink-0 text-success" />Same checks as a manual order; stops at the budget, max stocks or loss limit.</li>
        <li className="flex gap-2"><LuShieldCheck className="mt-0.5 shrink-0 text-success" />Pause, or stop & sell everything it bought, any time. Switch paper / real in Settings.</li>
      </ul>
      {preview.error && <p className="mt-3 text-sm text-destructive">{preview.error.message}</p>}
      <Button className="mt-4 w-full sm:w-auto" onClick={() => preview.mutate(cfg)} disabled={preview.isPending}>
        {preview.isPending ? <LuLoaderCircle className="animate-spin" /> : <LuBot />} Review plan
      </Button>

      <Dialog open={!!pv} onOpenChange={(o) => !o && !arm.isPending && setPv(null)}>
        <DialogContent className="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle className="flex flex-wrap items-center gap-2"><LuBot /> Start the weekly plan? {pv && <ModeBadge mode={pv.mode} />}</DialogTitle>
            <DialogDescription>Nothing starts until you press the button below.</DialogDescription>
          </DialogHeader>
          {pv && <>
            <ul className="space-y-1.5 text-sm">{pv.summary.map((s) => <li key={s} className="flex gap-2"><LuCircleCheck className="mt-0.5 shrink-0 text-primary" />{s}</li>)}</ul>
            <ul className="space-y-1 text-sm">
              {pv.checks.map((c) => (
                <li key={c.check} className="flex gap-2">
                  {c.ok ? <LuCircleCheck className="mt-0.5 shrink-0 text-success" /> : <LuTriangleAlert className={cn('mt-0.5 shrink-0', c.blocking ? 'text-destructive' : 'text-warning')} />}
                  <span className="min-w-0"><b>{c.check}</b> — {c.detail}</span>
                </li>
              ))}
            </ul>
            {pv.mode === 'live' && !pv.blocked_by.length && (
              <Alert variant="destructive"><LuTriangleAlert /><AlertTitle>Real money</AlertTitle>
                <AlertDescription>Orders go to your Upstox account every week without asking again.</AlertDescription></Alert>
            )}
            {arm.error && <p className="text-sm text-destructive">{arm.error.message}</p>}
          </>}
          <DialogFooter className="gap-2">
            <Button variant="outline" onClick={() => setPv(null)} disabled={arm.isPending}>Cancel</Button>
            <Button onClick={() => pv?.confirm_token && arm.mutate(pv.confirm_token)} disabled={!pv?.confirm_token || arm.isPending}
              variant={pv?.mode === 'live' ? 'destructive' : 'default'}>
              {arm.isPending ? <LuLoaderCircle className="animate-spin" /> : <LuCirclePlay />}
              {pv?.blocked_by.length ? `Blocked: ${pv.blocked_by.join(', ')}` : pv?.mode === 'live' ? 'Start with real money' : 'Start paper plan'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Section>
  )
}

function PlanView({ st }: { st: WeeklyPlanStatus }) {
  const qc = useQueryClient()
  const [confirmStop, setConfirmStop] = useState(false)
  const done = (s: WeeklyPlanStatus) => { qc.setQueryData(KEY, s); qc.invalidateQueries({ queryKey: ['tool'] }) }
  const pause = useMutation({ mutationFn: api.weeklyPlan.pause, onSuccess: done })
  const stop = useMutation({ mutationFn: api.weeklyPlan.stop, onSuccess: (s) => { done(s); setConfirmStop(false); toast.success('Weekly plan stopped') } })
  const plan = st.plan!
  const m = st.money
  const active = plan.status !== 'stopped'
  return (
    <>
      <Section title={active ? 'Weekly plan running' : 'Last weekly plan (stopped)'}
        description={`Confirmed ${dateTime(plan.armed_at)} · last scan ${plan.last_scan_week || 'not yet — on the next market tick from 09:30'}`}
        actions={<><ModeBadge mode={plan.mode} />
          <ToneBadge tone={plan.status === 'active' ? 'success' : plan.status === 'paused' ? 'warning' : 'muted'}>{plan.status}</ToneBadge></>}>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Stat label="Open stocks" value={`${m?.open ?? 0} / ${plan.config.max_stocks}`} note={m?.open_symbols.join(', ') || 'none yet'} />
          <Stat label="Invested" value={inr(m?.invested ?? 0)} note={`budget ${inr(plan.config.budget)}`} />
          <Stat label="Realised P&L" value={pnlInr(m?.realised ?? 0)} valueClass={tone(m?.realised ?? 0)} note={`loss limit ${inr(plan.config.max_loss)}`} />
          <Stat label="Per stock" value={inr(plan.config.per_stock)} />
        </div>
        {active && (
          <div className="mt-4 flex flex-wrap gap-2">
            <Button variant="outline" onClick={() => pause.mutate(plan.status === 'active')} disabled={pause.isPending}>
              {plan.status === 'active' ? <><LuCirclePause /> Pause buying</> : <><LuCirclePlay /> Resume</>}
            </Button>
            <Button variant="destructive" onClick={() => setConfirmStop(true)}><LuCircleStop /> Stop & sell all</Button>
            <Button variant="ghost" onClick={() => stop.mutate(false)} disabled={stop.isPending}>Stop, keep shares</Button>
          </div>
        )}
        {(pause.error || stop.error) && <p className="mt-2 text-sm text-destructive">{(pause.error || stop.error)?.message}</p>}
      </Section>

      <Section title="Activity" description="What the plan did, newest first">
        {st.events?.length ? (
          <ul className="space-y-2 text-sm">
            {st.events.map((e, i) => (
              <li key={`${e.time}-${i}`} className="flex gap-2">
                <span className="w-24 shrink-0 text-xs text-muted-foreground">{dateTime(e.time)}</span>
                <span className={cn('min-w-0', e.level === 'error' && 'text-destructive', e.level === 'trade' && 'font-medium')}>{e.message}</span>
              </li>
            ))}
          </ul>
        ) : <p className="text-sm text-muted-foreground">Nothing yet.</p>}
      </Section>

      <Dialog open={confirmStop} onOpenChange={(o) => !o && !stop.isPending && setConfirmStop(false)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Stop and sell everything this plan bought?</DialogTitle>
            <DialogDescription>
              {plan.mode === 'live' ? 'Market SELL orders go to Upstox for ' : 'Paper positions are sold at the last price: '}
              {m?.open_symbols.join(', ') || 'nothing open'}. Shares you bought yourself are not touched.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter className="gap-2">
            <Button variant="outline" onClick={() => setConfirmStop(false)} disabled={stop.isPending}>Cancel</Button>
            <Button variant="destructive" onClick={() => stop.mutate(true)} disabled={stop.isPending}>
              {stop.isPending ? <LuLoaderCircle className="animate-spin" /> : <LuCircleStop />} Stop & sell all
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}
