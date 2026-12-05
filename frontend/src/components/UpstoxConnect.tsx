import { useEffect } from 'react'
import { toast } from '@/lib/toast'
import { LuChevronDown, LuLoaderCircle, LuLogIn, LuLogOut } from 'react-icons/lu'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import type { ApiError, UpstoxStatus } from '@/types/api'
import { useAfterUpstoxLogin, useUpstoxLogin, useUpstoxLogout } from '../api/queries'
import { dateTime } from '../format'

/** "Connect Upstox": the token comes back only through that login. */
export function ConnectButton({ size = 'sm' }: { size?: 'sm' | 'default' | 'lg' }) {
  const login = useUpstoxLogin()
  return (
    <Button variant="outline" size={size} onClick={() => login.mutate()} disabled={login.isPending}>
      {login.isPending ? <LuLoaderCircle className="animate-spin" /> : <LuLogIn />} Connect Upstox
    </Button>
  )
}

/** Error from an Upstox-backed call; a 401 means "not logged in to Upstox today" -> offer the login. */
export function UpstoxError({ error }: { error: ApiError | Error | null | undefined }) {
  if (!error) return null
  const needsLogin = (error as ApiError).status === 401
  return (
    <Alert variant="destructive">
      <AlertTitle>{needsLogin ? 'Upstox not connected' : 'Upstox error'}</AlertTitle>
      <AlertDescription className="flex flex-wrap items-center gap-2">
        {error.message}
        {needsLogin && <ConnectButton />}
      </AlertDescription>
    </Alert>
  )
}

const expiresText = (s: UpstoxStatus | null | undefined): string => (s?.token_source === 'env' ? 'token from backend/.env'
  : s?.token_expires_at ? `valid until ${dateTime(s.token_expires_at)} IST` : '')

/** Header control: connect, or show who is logged in with a Disconnect option. */
export default function UpstoxConnect({ status }: { status: UpstoxStatus | undefined }) {
  const logout = useUpstoxLogout()
  const login = useUpstoxLogin()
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
        <DropdownMenuItem onSelect={() => login.mutate()}><LuLogIn /> Log in to Upstox again</DropdownMenuItem>
        <DropdownMenuItem variant="destructive" onSelect={disconnect} disabled={logout.isPending}>
          <LuLogOut /> Disconnect Upstox
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

/** After Upstox redirects back (?upstox=connected | error&reason=…): toast, refresh, clean the URL. */
export function useUpstoxRedirectResult() {
  const refreshAll = useAfterUpstoxLogin()
  useEffect(() => {
    const params = new URLSearchParams(window.location.search)
    const result = params.get('upstox')
    if (!result) return
    if (result === 'connected') {
      toast.success('Connected to Upstox', { description: 'Today’s access token is saved. It expires at 3:30 AM IST.' })
      refreshAll()
    } else {
      toast.error('Upstox login failed', { description: params.get('reason') || 'Try Connect Upstox again.' })
    }
    window.history.replaceState(null, '', window.location.pathname + window.location.hash)
  }, []) // eslint-disable-line react-hooks/exhaustive-deps
}

export { expiresText }
