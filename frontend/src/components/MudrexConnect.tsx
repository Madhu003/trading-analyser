/**
 * Mudrex login, like Connect Upstox: a header button + popup, and a card for Settings.
 * Mudrex has no OAuth sign-in — the "login" is the API secret from Mudrex → API keys. It is checked with Mudrex,
 * stored encrypted on the server and never shown again (only its last 4 characters).
 */
import { useState } from 'react'
import {
  LuBitcoin, LuChevronDown, LuCircleCheck, LuExternalLink, LuKeyRound, LuLoaderCircle, LuRefreshCw, LuTriangleAlert, LuUnplug,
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
          <DialogTitle className="flex items-center gap-2"><LuBitcoin /> {replacing ? 'Change the Mudrex API secret' : 'Connect Mudrex'}</DialogTitle>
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
  const { ask, dialog: confirmDialog } = useDisconnect(conn)
  if (!conn) return null
  const popup = <MudrexConnectDialog open={!!dialog} replacing={dialog === 'replace'} onClose={() => setDialog(null)} />
  if (!conn.connected) {
    return (
      <>
        <Button variant="outline" size="sm" onClick={() => setDialog('connect')} aria-label="Connect Mudrex">
          <LuBitcoin /> <span className="hidden sm:inline">Connect Mudrex</span><span className="sm:hidden">Mudrex</span>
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
          <Button variant="outline" size="sm" className="gap-1.5" aria-label="Mudrex account">
            <span className={cn('size-1.5 rounded-full', c?.ok === false ? 'bg-destructive' : 'bg-success')} />
            <LuBitcoin /><span className="hidden sm:inline">Mudrex</span>
            <LuChevronDown className="opacity-60" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-72">
          <DropdownMenuLabel className="font-normal">
            <div className="font-medium">Mudrex futures · secret {conn.hint}</div>
            <div className="text-xs text-muted-foreground">
              {checked.isFetching ? 'Checking with Mudrex…'
                : c?.ok ? <>Balance <b className="text-foreground">{inr(c.balance)}</b> · {c.open_positions} open position(s)</>
                  : c?.error ? <span className="text-destructive">{c.error}</span> : ''}
            </div>
            <div className="text-xs text-muted-foreground">
              {conn.source === 'env' ? 'from the server’s .env' : conn.saved_at ? `saved ${local(conn.saved_at)}` : ''}
              {conn.bot.running ? ` · bot ${conn.bot.mode === 'live' ? 'LIVE' : 'dry run'}` : ''}
            </div>
          </DropdownMenuLabel>
          <DropdownMenuSeparator />
          <DropdownMenuItem asChild><a href={systemHref('crypto', 'today')}><LuBitcoin /> Open the crypto bot</a></DropdownMenuItem>
          <DropdownMenuItem onSelect={() => checked.refetch()}><LuRefreshCw /> Check connection</DropdownMenuItem>
          {conn.source === 'app' && <>
            <DropdownMenuItem onSelect={() => setDialog('replace')}><LuKeyRound /> Change API secret</DropdownMenuItem>
            <DropdownMenuItem variant="destructive" onSelect={ask}><LuUnplug /> Disconnect Mudrex</DropdownMenuItem>
          </>}
        </DropdownMenuContent>
      </DropdownMenu>
      {popup}
      {confirmDialog}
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
            {checked.isFetching ? ' · checking…' : c?.ok ? <> · balance <b>{inr(c.balance)}</b></> : ''}
            <span className="text-muted-foreground">{conn.source === 'env' ? ' (from the server’s .env)' : conn.saved_at ? ` (saved ${local(conn.saved_at)})` : ''}</span>
          </span>
          <span className="flex gap-2">
            <Button size="sm" variant="ghost" onClick={() => checked.refetch()} disabled={checked.isFetching}><LuRefreshCw /> Check</Button>
            {conn.source === 'app' && <>
              <Button size="sm" variant="outline" onClick={() => setDialog('replace')}><LuKeyRound /> Change</Button>
              <Button size="sm" variant="outline" onClick={ask}><LuUnplug /> Disconnect</Button>
            </>}
          </span>
        </div>
      ) : (
        <div className="flex flex-wrap items-center gap-2">Not connected.
          <Button size="sm" variant="outline" onClick={() => setDialog('connect')}><LuBitcoin /> Connect Mudrex</Button></div>
      )}
      {c?.ok === false && <p className="text-destructive">{c.error}</p>}
      <MudrexConnectDialog open={!!dialog} replacing={dialog === 'replace'} onClose={() => setDialog(null)} />
      {confirmDialog}
    </div>
  )
}
