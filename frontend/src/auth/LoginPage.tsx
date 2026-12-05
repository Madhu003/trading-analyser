import { useState, type ReactNode } from 'react'
import { FcGoogle } from 'react-icons/fc'
import { LuChartCandlestick, LuLoaderCircle } from 'react-icons/lu'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { authMessage, useAuth } from './AuthProvider'

/** Centered layout for the sign-in screens. */
export function AuthShell({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-svh flex-col items-center justify-center gap-6 bg-background p-4 pt-[max(1rem,env(safe-area-inset-top))] pb-[max(1rem,env(safe-area-inset-bottom))]">
      <div className="flex items-center gap-2 text-lg font-semibold">
        <span className="flex size-8 items-center justify-center rounded-lg bg-primary text-primary-foreground"><LuChartCandlestick /></span>
        NIFTY 100 Breakouts
      </div>
      <div className="w-full max-w-sm">{children}</div>
    </div>
  )
}

/** Google is the only way in (the backend refuses any other sign-in method too). */
export default function LoginPage() {
  const a = useAuth()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const signIn = async () => {
    setBusy(true); setError('')
    try { await a.google() } catch (err) { setError(authMessage(err)) } finally { setBusy(false) }
  }
  const shown = error || a.redirectError

  return (
    <AuthShell>
      <Card>
        <CardHeader>
          <CardTitle>Sign in</CardTitle>
          <CardDescription>Use your Google account.</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          {a.denied && (
            <Alert variant="destructive"><AlertTitle>Access refused</AlertTitle>
              <AlertDescription>{a.denied}</AlertDescription></Alert>
          )}
          {shown && <Alert variant="destructive"><AlertDescription>{shown}</AlertDescription></Alert>}
          <Button size="lg" variant="outline" className="h-12 text-base" onClick={signIn} disabled={busy}>
            {busy ? <LuLoaderCircle className="animate-spin" /> : <FcGoogle className="size-5" />} Continue with Google
          </Button>
        </CardContent>
      </Card>
      <p className="mt-4 text-center text-xs text-muted-foreground">Only approved accounts can use this app — it places real orders.</p>
    </AuthShell>
  )
}
