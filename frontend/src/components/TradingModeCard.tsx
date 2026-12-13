import { useState } from 'react'
import { LuFlaskConical, LuRotateCcw, LuShieldCheck } from 'react-icons/lu'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { TradingMode } from '@/constants'
import { toast } from '@/lib/toast'
import { useTradingActions, useTradingState } from '../api/queries'
import ConfirmDialog, { type ConfirmRequest } from './ConfirmDialog'
import Section from './Section'
import { ToneBadge } from './badges'
import { dateTime, inr, pnlInr, tone } from '../format'

/** Settings card: switch between real orders and paper trading, and manage the paper account. */
export default function TradingModeCard() {
  const q = useTradingState()
  const { setMode, resetPaper } = useTradingActions()
  const [confirm, setConfirm] = useState<ConfirmRequest | null>(null)
  const [cash, setCash] = useState('500000')
  const st = q.data
  const paper = st?.mode === TradingMode.Paper
  const a = st?.paper

  const switchTo = (mode: TradingMode) => setConfirm({
    title: mode === TradingMode.Paper ? 'Switch to paper trading?' : 'Switch back to REAL orders?',
    description: mode === TradingMode.Paper
      ? 'Every order you confirm will be simulated with virtual money and filled at the live price. Nothing is sent to Upstox until you switch back.'
      : 'Orders you confirm from now on are real Upstox orders with real money. Paper positions stay in the paper books.',
    confirm: mode === TradingMode.Paper ? 'Use paper trading' : 'Use real orders',
    onConfirm: () => setMode.mutate(mode, {
      onSuccess: () => { toast.success(mode === TradingMode.Paper ? 'Paper trading on' : 'Real orders on'); setConfirm(null) },
      onError: (e) => toast.error('Couldn’t switch', { description: e.message }),
    }),
  })

  const reset = () => setConfirm({
    title: 'Reset the paper account?',
    description: `Deletes every paper order and position and starts again with ${inr(Number(cash))} of virtual money. Real orders are not touched.`,
    confirm: 'Reset paper account',
    onConfirm: () => resetPaper.mutate(Number(cash), {
      onSuccess: () => { toast.success('Paper account reset'); setConfirm(null) },
      onError: (e) => toast.error('Reset failed', { description: e.message }),
    }),
  })

  return (
    <Section title={<span className="flex items-center gap-2">{paper ? <LuFlaskConical /> : <LuShieldCheck />} Trading mode</span>}
      description="Real orders go to your Upstox account. Paper trading runs the same flow — previews, checks, confirmation, tracker, books — with virtual money and never contacts Upstox’s order API.">
      {q.error && <p className="text-sm text-destructive">{q.error.message}</p>}
      {st && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-3">
            <span className="text-sm">Now:</span>
            {paper ? <ToneBadge tone="warning">PAPER — virtual money</ToneBadge> : <ToneBadge tone="success">REAL — Upstox orders</ToneBadge>}
            <Button size="sm" variant={paper ? 'default' : 'outline'} disabled={setMode.isPending}
              onClick={() => switchTo(paper ? TradingMode.Live : TradingMode.Paper)}>
              {paper ? 'Switch to real orders' : 'Switch to paper trading'}
            </Button>
          </div>
          {a && (
            <div className="rounded-xl border p-3">
              <div className="mb-2 text-sm font-medium">Paper account {a.since && <span className="font-normal text-muted-foreground">· since {dateTime(a.since)}</span>}</div>
              <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1 text-sm sm:grid-cols-3">
                <dt className="text-muted-foreground">Cash</dt><dd className="tabular-nums sm:col-span-2">{inr(a.cash)} of {inr(a.starting_cash)}</dd>
                <dt className="text-muted-foreground">In open positions</dt><dd className="tabular-nums sm:col-span-2">{inr(a.invested)} · {a.open_positions} open</dd>
                <dt className="text-muted-foreground">Realised P&L</dt><dd className={`tabular-nums sm:col-span-2 ${tone(a.realised_pnl)}`}>{pnlInr(a.realised_pnl)} · {a.closed_trades} closed</dd>
              </dl>
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <Input type="number" inputMode="numeric" min={1000} step={10000} value={cash} onChange={(e) => setCash(e.target.value)} className="h-8 w-36" aria-label="Starting cash" />
                <Button size="sm" variant="outline" onClick={reset} disabled={resetPaper.isPending || !(Number(cash) > 0)}><LuRotateCcw /> Reset paper account</Button>
              </div>
            </div>
          )}
        </div>
      )}
      <ConfirmDialog open={confirm} onClose={() => setConfirm(null)} busy={setMode.isPending || resetPaper.isPending} />
    </Section>
  )
}
