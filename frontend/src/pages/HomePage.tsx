import { LuArrowRight, LuArrowDownRight, LuArrowUpRight, LuBell, LuCircleCheck, LuCircleDashed, LuListChecks, LuPlugZap } from 'react-icons/lu'
import { CryptoSummary } from './CryptoPages'
import { DcaSummary } from './DcaPages'
import { UsSummary } from './UsPages'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { useBooks, useEmaLatest, useAutoPilot, useEmaSignal, usePushInfo, useTracker, useUpstoxStatus } from '../api/queries'
import { href, systemHref } from '../app/nav'
import { useEmaSettings } from '../components/EmaSettingsForm'
import { useThisDevicePush } from '../components/NotificationsCard'
import { ConnectButton } from '../components/UpstoxConnect'
import { HORIZON_LABEL, STRATEGIES } from '../strategies'
import { useBreakout } from '../strategies/breakout/BreakoutContext'
import { IST, istHour, istToday, num, pct, pnlInr, tone } from '../format'

const today = () => istToday()
const monthStart = () => `${today().slice(0, 7)}-01`

function greeting() {
  const h = istHour()
  return h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening'
}

import type { ComponentType, ReactNode } from 'react'
import type { Strategy } from '../strategies'
import type { EmaSignalRequest } from '@/types/api'

function Step({ done, title, detail, action }: { done: boolean; title: ReactNode; detail?: ReactNode; action?: ReactNode }) {
  return (
    <li className="flex items-center gap-3 py-3 first:pt-0 last:pb-0">
      {done ? <LuCircleCheck className="size-5 shrink-0 text-success" /> : <LuCircleDashed className="size-5 shrink-0 text-muted-foreground" />}
      <div className="min-w-0 flex-1">
        <div className={cn('text-sm font-medium', done && 'text-muted-foreground')}>{title}</div>
        {detail && <div className="truncate text-xs text-muted-foreground">{detail}</div>}
      </div>
      {action}
    </li>
  )
}

function StartOfDay() {
  const upstox = useUpstoxStatus().data
  const push = usePushInfo().data
  const device = useThisDevicePush()
  const tracker = useTracker().data
  const pushOn = !!device.endpoint && !!push?.devices.some((d) => d.endpoint === device.endpoint)
  const active = tracker?.counts.active || 0
  return (
    <Card>
      <CardHeader>
        <CardTitle>Start of day</CardTitle>
        <CardDescription>Three things to check before the market opens at 9:15.</CardDescription>
      </CardHeader>
      <CardContent>
        <ul className="divide-y">
          <Step done={!!upstox?.connected} title={upstox?.connected ? `Upstox connected · ${upstox.user_name}` : 'Connect Upstox for today'}
            detail={upstox?.connected ? 'Prices and orders work until 3:30 AM tomorrow.' : 'The login expires every night — needed for prices and orders.'}
            action={!upstox?.connected && <ConnectButton />} />
          <Step done={pushOn} title={pushOn ? 'Morning reminder is on for this device' : 'Turn on the morning reminder'}
            detail={pushOn ? `Arrives at ${push?.reminder_times?.join(', ') || '09:00'} IST if Upstox isn’t connected.` : 'Get a notification each trading morning to connect Upstox.'}
            action={!pushOn && <Button size="sm" variant="outline" asChild><a href={href('settings')}><LuBell /> Set up</a></Button>} />
          <Step done={active === 0} title={active ? `${active} order${active === 1 ? '' : 's'} in progress` : 'No orders waiting'}
            detail={active ? 'Waiting for entry, holding with stop-loss, or being sold.' : 'Everything placed from the app has finished.'}
            action={<Button size="sm" variant="outline" asChild><a href={href('orders')}><LuListChecks /> Track</a></Button>} />
        </ul>
      </CardContent>
    </Card>
  )
}

function Line({ label, value, className }: { label: ReactNode; value: ReactNode; className?: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3 text-sm">
      <span className="text-muted-foreground">{label}</span>
      <span className={cn('text-right font-medium tabular-nums', className)}>{value}</span>
    </div>
  )
}

function BreakoutSummary() {
  const { result: r, loading } = useBreakout()
  if (loading) return <Skeleton className="h-16" />
  if (!r) return <p className="text-sm text-muted-foreground">No scan yet — open it and press Run.</p>
  const affordable = r.signals.filter((x) => x.qty > 0).length
  const m = r.backtest.summary
  return (
    <div className="space-y-1.5">
      <Line label="Buy candidates" value={`${r.signals.length} (${affordable} affordable)`} />
      <Line label="Last scan" value={String(r.run_at).replace('T', ' ').slice(0, 16)} />
      <Line label="Backtest CAGR" value={`${pct(m.cagr_pct)} vs ${pct(m.benchmark_cagr_pct)}`} className={tone(m.cagr_pct - m.benchmark_cagr_pct)} />
    </div>
  )
}

function EmaSummary() {
  const upstox = useUpstoxStatus().data
  const { settings } = useEmaSettings()
  const req: EmaSignalRequest | null = settings && settings.timeframe && settings.mode && settings.instrument_key !== 'ALL'
    ? { instrument_key: String(settings.instrument_key), symbol: String(settings.symbol), timeframe: settings.timeframe,
        fast: Number(settings.fast), slow: Number(settings.slow), mode: settings.mode }
    : null
  const sig = useEmaSignal(req, !!upstox?.connected).data
  const bt = useEmaLatest().data
  const pilot = useAutoPilot().data
  const bull = sig?.trend === 'bullish'
  const plan = pilot?.plan
  return (
    <div className="space-y-1.5">
      <Line label="Autopilot today" value={plan ? `${plan.status}${plan.mode === 'paper' ? ' (paper)' : ''} · P&L ${pnlInr(pilot?.pnl?.total)}` : 'not started'}
        className={plan ? tone(pilot?.pnl?.total) : ''} />
      {sig ? (
        <div className="flex items-center gap-2 text-sm">
          {bull ? <LuArrowUpRight className="text-success" /> : <LuArrowDownRight className="text-destructive" />}
          <span className="font-medium">{sig.action}</span>
          <span className="text-muted-foreground">· {sig.symbol} {sig.timeframe} · {num(sig.last_price)}</span>
        </div>
      ) : <Line label="Live signal" value={upstox?.connected ? 'loading…' : 'connect Upstox'} />}
      {bt ? <Line label={`Last backtest (${bt.settings.symbol} ${bt.settings.timeframe})`} value={pnlInr(bt.summary.net_pnl)} className={tone(bt.summary.net_pnl)} />
        : <Line label="Last backtest" value="none yet" />}
      {bt && <Line label="Win rate · profit factor" value={`${bt.summary.win_rate_pct ?? '—'}% · ${bt.summary.profit_factor ?? '—'}`} />}
    </div>
  )
}

/** The status block of each system's Home card (a new system adds its own here). */
const SUMMARY: Record<string, ComponentType> = { '52w': BreakoutSummary, ema: EmaSummary, crypto: CryptoSummary, crypto_dca: DcaSummary, us: UsSummary }

function SystemCard({ s }: { s: Strategy }) {
  const Icon = s.icon
  const Summary = SUMMARY[s.id]
  return (
    <Card className="gap-4">
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2"><Icon className="size-4" /> {s.name}
          <span className={`rounded-md border px-1.5 py-0.5 text-[11px] font-medium ${s.badge}`}>{HORIZON_LABEL[s.horizon]}</span>
        </CardTitle>
        <CardDescription>{s.blurb}</CardDescription>
      </CardHeader>
      <CardContent className="flex-1">{Summary ? <Summary /> : null}</CardContent>
      <CardFooter className="flex flex-wrap gap-2">
        {s.pages.slice(0, 3).map((p, i) => (
          <Button key={p.id} size="sm" variant={i === 0 ? 'default' : 'outline'} asChild>
            <a href={systemHref(s.id, p.id)}>{p.label}{i === 0 && <LuArrowRight />}</a>
          </Button>
        ))}
      </CardFooter>
    </Card>
  )
}

function BooksSnapshot() {
  const month = useBooks(monthStart()).data?.summary
  const all = useBooks().data?.summary
  return (
    <Card>
      <CardHeader>
        <CardTitle>Books</CardTitle>
        <CardDescription>Realised profit & loss from closed trades, after charges.</CardDescription>
      </CardHeader>
      <CardContent className="grid grid-cols-2 gap-4">
        <div>
          <div className="text-xs text-muted-foreground">This month</div>
          <div className={cn('text-2xl font-semibold tabular-nums', tone(month?.realised_pnl))}>{month ? pnlInr(month.realised_pnl) : '—'}</div>
          <div className="text-xs text-muted-foreground">{month?.trades ?? 0} trades</div>
        </div>
        <div>
          <div className="text-xs text-muted-foreground">All time</div>
          <div className={cn('text-2xl font-semibold tabular-nums', tone(all?.realised_pnl))}>{all ? pnlInr(all.realised_pnl) : '—'}</div>
          <div className="text-xs text-muted-foreground">win rate {all?.win_rate_pct ?? '—'}%</div>
        </div>
      </CardContent>
      <CardFooter><Button size="sm" variant="outline" asChild><a href={href('books')}>Open books <LuArrowRight /></a></Button></CardFooter>
    </Card>
  )
}

export default function HomePage() {
  const upstox = useUpstoxStatus().data
  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-xl font-semibold sm:text-2xl">{greeting()}</h2>
        <p className="text-sm text-muted-foreground">
          {new Date().toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long', timeZone: IST })}
          {upstox?.connected ? ' · Upstox connected' : ''}
        </p>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <StartOfDay />
        <BooksSnapshot />
      </div>
      <h3 className="pt-2 text-sm font-medium text-muted-foreground">Your systems</h3>
      <div className="grid gap-4 lg:grid-cols-2">
        {STRATEGIES.map((s) => <SystemCard key={s.id} s={s} />)}
      </div>
      {!upstox?.connected && upstox && (
        <p className="flex items-center gap-2 text-xs text-muted-foreground"><LuPlugZap /> Live prices, signals and orders need Upstox connected.</p>
      )}
    </div>
  )
}
