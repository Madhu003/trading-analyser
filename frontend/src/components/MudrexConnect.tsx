/**
 * Mudrex login, like Connect Upstox: a header button + popup, and a card for Settings.
 * Mudrex has no OAuth sign-in — the "login" is the API secret from Mudrex → API keys. It is checked with Mudrex,
 * stored encrypted on the server and never shown again (only its last 4 characters).
 */
import { useState } from 'react'
import {
  LuArrowRightLeft, LuBitcoin, LuCircleCheck, LuExternalLink, LuKeyRound, LuLoaderCircle, LuRefreshCw, LuTriangleAlert, LuUnplug,
} from 'react-icons/lu'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/responsive-dialog'
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useCryptoActions, useMudrexConnection } from '@/api/queries'
import { toast } from '@/lib/toast'
import { cn } from '@/lib/utils'
import type { MudrexConnection } from '@/types/api'
import { systemHref } from '../app/nav'
import ConfirmDialog, { type ConfirmRequest } from './ConfirmDialog'
import { inr } from '../format'
import BrandIcon, { StatusDot } from './BrandIcon'

const MUDREX_API_KEYS = 'https://mudrex.com'
const local = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' }) : '')

/** The popup: paste the API secret → checked with Mudrex → saved encrypted. */
export function MudrexConnectDialog({ open, onClose, replacing }: { open: boolean; onClose: () => void; replacing?: boolean }) {
  const { connect } = useCryptoActions()
  const [secret, setSecret] = useState('')
  const close = () => { if (!connect.isPending) { setSecret(''); connect.reset(); onClose() } }
  const save = () => connect.mutate(secret.trim(), {
    onSuccess: (c) => {
      toast.success('Connected to Mudrex', { description: c.balance != null ? `Futures balance ${inr(c.balance)}` : undefined })
      setSecret(''); onClose()
    },
  })
  return (
    <Dialog open={open} onOpenChange={(o) => !o && close()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2"><BrandIcon brand="mudrex" className="size-5" /> {replacing ? 'Change the Mudrex API secret' : 'Connect Mudrex'}</DialogTitle>
          <DialogDescription>For the crypto futures bot. Mudrex has no “sign in with” button — it uses an API secret.</DialogDescription>
        </DialogHeader>
        <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); save() }}>
          <ol className="ml-5 list-decimal space-y-1 text-sm text-muted-foreground">
            <li>In the Mudrex app or website, open <b className="text-foreground">Profile → API keys</b> and create a key with futures trading.</li>
            <li>Copy the <b className="text-foreground">API secret</b> (shown once) and paste it here.</li>
          </ol>
          <div className="grid gap-1.5">
            <Label htmlFor="mudrex-secret">API secret</Label>
            <Input id="mudrex-secret" type="password" value={secret} onChange={(e) => setSecret(e.target.value)} placeholder="Mudrex API secret"
              autoComplete="off" autoCapitalize="off" spellCheck={false} autoFocus />
          </div>
          {connect.error && <p className="flex gap-1.5 text-sm text-destructive"><LuTriangleAlert className="mt-0.5 shrink-0" />{connect.error.message}</p>}
          <p className="text-xs text-muted-foreground">
            Checked with Mudrex (it only reads your futures balance), then stored encrypted on the server — never shown again.
            This app never asks for your Mudrex password, PIN or OTP.
          </p>
          <DialogFooter className="gap-2">
            <Button type="button" variant="ghost" size="sm" className="mr-auto" asChild>
              <a href={MUDREX_API_KEYS} target="_blank" rel="noreferrer"><LuExternalLink /> Open Mudrex</a>
            </Button>
            <Button type="button" variant="outline" onClick={close} disabled={connect.isPending}>Cancel</Button>
            <Button type="submit" disabled={connect.isPending || secret.trim().length < 16}>
              {connect.isPending ? <LuLoaderCircle className="animate-spin" /> : <LuKeyRound />} Check & save
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function useDisconnect(conn: MudrexConnection | undefined) {
  const { disconnect } = useCryptoActions()
  const [confirm, setConfirm] = useState<ConfirmRequest | null>(null)
  const liveBot = conn?.bot.running && conn.bot.mode === 'live'
  const ask = () => setConfirm({
    title: 'Disconnect Mudrex?',
    description: liveBot ? 'The live crypto bot is running — stop it first.' : 'The saved API secret is deleted from the server. Dry runs keep working.',
    confirm: 'Disconnect',
    onConfirm: () => disconnect.mutate(undefined, {
      onSuccess: () => { setConfirm(null); toast.success('Mudrex disconnected') },
      onError: (e) => toast.error('Couldn’t disconnect', { description: e.message }),
    }),
  })
  return { ask, dialog: <ConfirmDialog open={confirm} onClose={() => setConfirm(null)} busy={disconnect.isPending} /> }
}

/** Header control: "Mudrex" opens the connect popup; when connected, a menu with the balance, change and disconnect. */
export default function MudrexConnect() {
  const conn = useMudrexConnection().data
  const [menuOpen, setMenuOpen] = useState(false)
  const checked = useMudrexConnection(true, menuOpen && !!conn?.connected)
  const [dialog, setDialog] = useState<'connect' | 'replace' | null>(null)
  const [move, setMove] = useState(false)
  const { ask, dialog: confirmDialog } = useDisconnect(conn)
  if (!conn) return null
  const popup = <MudrexConnectDialog open={!!dialog} replacing={dialog === 'replace'} onClose={() => setDialog(null)} />
  if (!conn.connected) {
    return (
      <>
        <Button variant="outline" size="icon-sm" className="relative" onClick={() => setDialog('connect')} aria-label="Connect Mudrex" title="Connect Mudrex">
          <BrandIcon brand="mudrex" /><StatusDot tone="off" />
        </Button>
        {popup}
      </>
    )
  }
  const c = checked.data
  return (
    <>
      <DropdownMenu open={menuOpen} onOpenChange={setMenuOpen}>
        <DropdownMenuTrigger asChild>
          <Button variant="outline" size="icon-sm" className="relative" aria-label="Mudrex account" title="Mudrex account">
            <BrandIcon brand="mudrex" /><StatusDot tone={c?.ok === false ? 'bad' : 'ok'} />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-72">
          <DropdownMenuLabel className="font-normal">
            <div className="font-medium">Mudrex futures · secret {conn.hint}</div>
            <div className="text-xs text-muted-foreground">
              {checked.isFetching ? 'Checking with Mudrex…'
                : c?.ok ? <>Futures <b className="text-foreground">{inr(c.balance)}</b> · Spot <b className="text-foreground">{c.spot?.withdrawable != null ? inr(c.spot.withdrawable) : '—'}</b> · {c.open_positions} open</>
                  : c?.error ? <span className="text-destructive">{c.error}</span> : ''}
            </div>
            <div className="text-xs text-muted-foreground">
              {conn.source === 'env' ? 'from the server’s .env' : conn.saved_at ? `saved ${local(conn.saved_at)}` : ''}
              {conn.bot.running ? ` · bot ${conn.bot.mode === 'live' ? 'LIVE' : 'dry run'}` : ''}
            </div>
          </DropdownMenuLabel>
          <DropdownMenuSeparator />
          <DropdownMenuItem asChild><a href={systemHref('crypto', 'today')}><LuBitcoin /> Open the crypto bot</a></DropdownMenuItem>
          <DropdownMenuItem onSelect={() => setMove(true)}><LuArrowRightLeft /> Move money Spot ⇄ Futures</DropdownMenuItem>
          <DropdownMenuItem onSelect={() => checked.refetch()}><LuRefreshCw /> Check connection</DropdownMenuItem>
          {conn.source === 'app' && <>
            <DropdownMenuItem onSelect={() => setDialog('replace')}><LuKeyRound /> Change API secret</DropdownMenuItem>
            <DropdownMenuItem variant="destructive" onSelect={ask}><LuUnplug /> Disconnect Mudrex</DropdownMenuItem>
          </>}
        </DropdownMenuContent>
      </DropdownMenu>
      {popup}
      {confirmDialog}
      <MoveFundsDialog open={move} onClose={() => setMove(false)} />
    </>
  )
}

/** Settings / Rules card: status (checked with Mudrex) + connect / change / disconnect. */
export function MudrexCard() {
  const conn = useMudrexConnection().data
  const checked = useMudrexConnection(true, !!conn?.connected)
  const [dialog, setDialog] = useState<'connect' | 'replace' | null>(null)
  const { ask, dialog: confirmDialog } = useDisconnect(conn)
  if (!conn) return <div className="flex justify-center p-4 text-muted-foreground"><LuLoaderCircle className="size-5 animate-spin" /></div>
  const c = checked.data
  return (
    <div className="space-y-2 text-sm">
      {conn.connected ? (
        <div className="flex flex-wrap items-center gap-3">
          {c?.ok === false ? <LuTriangleAlert className="text-destructive" /> : <LuCircleCheck className="text-success" />}
          <span>
            Connected — secret <b>{conn.hint}</b>
            {checked.isFetching ? ' · checking…' : c?.ok ? <> · Futures <b>{inr(c.balance)}</b> · Spot <b>{c.spot?.withdrawable != null ? inr(c.spot.withdrawable) : '—'}</b></> : ''}
            <span className="text-muted-foreground">{conn.source === 'env' ? ' (from the server’s .env)' : conn.saved_at ? ` (saved ${local(conn.saved_at)})` : ''}</span>
          </span>
          <span className="flex flex-wrap gap-2">
            <Button size="sm" variant="ghost" onClick={() => checked.refetch()} disabled={checked.isFetching}><LuRefreshCw /> Check</Button>
            {conn.source === 'app' && <>
              <Button size="sm" variant="outline" onClick={() => setDialog('replace')}><LuKeyRound /> Change</Button>
              <Button size="sm" variant="outline" onClick={ask}><LuUnplug /> Disconnect</Button>
            </>}
          </span>
        </div>
      ) : (
        <div className="flex flex-wrap items-center gap-2">Not connected.
          <Button size="sm" variant="outline" onClick={() => setDialog('connect')}><BrandIcon brand="mudrex" /> Connect Mudrex</Button></div>
      )}
      {c?.ok === false && <p className="text-destructive">{c.error}</p>}
      {c?.ok && <SpotHint conn={c} />}
      <MudrexConnectDialog open={!!dialog} replacing={dialog === 'replace'} onClose={() => setDialog(null)} />
      {confirmDialog}
    </div>
  )
}

/** Deposits land in Spot; the bot trades from Futures. Explains it and offers the move when Futures is empty. */
export function SpotHint({ conn }: { conn: MudrexConnection }) {
  const [open, setOpen] = useState(false)
  const spot = conn.spot?.withdrawable || 0
  if (!conn.ok || (conn.balance || 0) > 0 || spot <= 0) return null
  return (
    <div className="flex flex-col gap-2 rounded-lg border border-warning/40 bg-warning/5 p-3 text-sm sm:flex-row sm:items-center">
      <LuTriangleAlert className="hidden shrink-0 text-warning sm:block" />
      <span className="min-w-0 flex-1"><b>{inr(spot)}</b> is in your Mudrex <b>Spot</b> wallet, but futures trading uses the <b>Futures</b> wallet (now ₹0).
        Move what the bot may use.</span>
      <Button size="sm" className="self-start sm:self-auto" onClick={() => setOpen(true)}><LuArrowRightLeft /> Move to Futures</Button>
      <MoveFundsDialog open={open} onClose={() => setOpen(false)} />
    </div>
  )
}

/** Move INR between Spot and Futures — shows both balances; nothing moves until you press the button. */
export function MoveFundsDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const checked = useMudrexConnection(true, open)
  const { transfer } = useCryptoActions()
  const [direction, setDirection] = useState<'to_futures' | 'to_spot'>('to_futures')
  const [amount, setAmount] = useState('')
  const c = checked.data
  const spot = c?.spot?.withdrawable ?? 0
  const fut = c?.balance ?? 0
  const max = direction === 'to_futures' ? spot : fut
  const value = Number(amount)
  const valid = value >= 1 && value <= max + 1e-6
  const close = () => { if (!transfer.isPending) { setAmount(''); transfer.reset(); onClose() } }
  const go = () => transfer.mutate({ amount: value, direction }, {
    onSuccess: () => { toast.success(`Moved ${inr(value)} to ${direction === 'to_futures' ? 'Futures' : 'Spot'}`); setAmount(''); onClose() },
  })
  return (
    <Dialog open={open} onOpenChange={(o) => !o && close()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2"><LuArrowRightLeft /> Move money in Mudrex</DialogTitle>
          <DialogDescription>Between your own INR Spot and Futures wallets — instant and free. The crypto bot trades only from Futures.</DialogDescription>
        </DialogHeader>
        <div className="grid grid-cols-2 gap-2 text-sm">
          {(['to_futures', 'to_spot'] as const).map((d) => (
            <button key={d} type="button" onClick={() => { setDirection(d); setAmount('') }}
              className={cn('rounded-lg border p-3 text-left transition-colors', direction === d ? 'border-primary bg-primary/5' : 'hover:bg-muted')}>
              <div className="font-medium">{d === 'to_futures' ? 'Spot → Futures' : 'Futures → Spot'}</div>
              <div className="text-xs text-muted-foreground">{checked.isFetching && !c ? 'checking…' : `available ${inr(d === 'to_futures' ? spot : fut)}`}</div>
            </button>
          ))}
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor="move-amount">Amount (₹)</Label>
          <div className="flex gap-2">
            <Input id="move-amount" type="number" inputMode="decimal" min={1} step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="0" />
            <Button type="button" variant="outline" onClick={() => setAmount(String(Math.floor(max * 100) / 100))} disabled={max <= 0}>All</Button>
          </div>
          {amount && !valid && <p className="text-xs text-destructive">{value < 1 ? 'At least ₹1' : `At most ${inr(max)}`}</p>}
        </div>
        {transfer.error && <p className="flex gap-1.5 text-sm text-destructive"><LuTriangleAlert className="mt-0.5 shrink-0" />{transfer.error.message}</p>}
        <DialogFooter className="gap-2">
          <Button variant="outline" onClick={close} disabled={transfer.isPending}>Cancel</Button>
          <Button onClick={go} disabled={!valid || transfer.isPending}>
            {transfer.isPending ? <LuLoaderCircle className="animate-spin" /> : <LuArrowRightLeft />}
            Move {valid ? inr(value) : ''} to {direction === 'to_futures' ? 'Futures' : 'Spot'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
