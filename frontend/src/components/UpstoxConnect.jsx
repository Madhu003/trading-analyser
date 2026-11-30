import { useEffect } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { LuChevronDown, LuLogIn, LuLogOut } from 'react-icons/lu'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { api } from '../api/client'
import { keys, useUpstoxLogout } from '../api/queries'
import { dateTime } from '../format'

/** "Connect Upstox" goes to Upstox's own login page; the token comes back only through that login. */
export function ConnectButton({ size = 'sm' }) {
  return <Button variant="outline" size={size} asChild><a href={api.upstoxLoginUrl}><LuLogIn /> Connect Upstox</a></Button>
}

const expiresText = (s) => (s?.token_expires_at ? `valid until ${dateTime(s.token_expires_at)} IST` : '')

/** Header control: connect, or show who is logged in with a Disconnect option. */
export default function UpstoxConnect({ status }) {
  const logout = useUpstoxLogout()
  if (!status?.connected) return <ConnectButton />
  const disconnect = () => logout.mutate(undefined, {
    onSuccess: () => toast.success('Disconnected from Upstox', { description: 'Today’s token was revoked and deleted.' }),
    onError: (e) => toast.error('Disconnect failed', { description: e.message }),
  })
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" size="sm" className="gap-1.5">
          <span className="size-1.5 rounded-full bg-success" />
          <span className="hidden sm:inline">Upstox · {status.user_name}</span>
          <LuChevronDown className="opacity-60" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-64">
        <DropdownMenuLabel className="font-normal">
          <div className="font-medium">{status.user_name}</div>
          <div className="text-xs text-muted-foreground">{status.user_id} · {expiresText(status)}</div>
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuItem asChild><a href={api.upstoxLoginUrl}><LuLogIn /> Log in again</a></DropdownMenuItem>
        <DropdownMenuItem variant="destructive" onSelect={disconnect} disabled={logout.isPending}>
          <LuLogOut /> Disconnect
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

/** After Upstox redirects back (?upstox=connected | error&reason=…): toast, refresh, clean the URL. */
export function useUpstoxRedirectResult() {
  const qc = useQueryClient()
  useEffect(() => {
    const params = new URLSearchParams(window.location.search)
    const result = params.get('upstox')
    if (!result) return
    if (result === 'connected') {
      toast.success('Connected to Upstox', { description: 'Today’s access token is saved. It expires at 3:30 AM IST.' })
      qc.invalidateQueries({ queryKey: keys.upstox })
      qc.invalidateQueries({ queryKey: ['broker'] })
      qc.invalidateQueries({ queryKey: ['tool'] })
    } else {
      toast.error('Upstox login failed', { description: params.get('reason') || 'Try Connect Upstox again.' })
    }
    window.history.replaceState(null, '', window.location.pathname + window.location.hash)
  }, [qc])
}

export { expiresText }
