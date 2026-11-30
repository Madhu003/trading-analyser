import { useState } from 'react'
import { toast } from 'sonner'
import { LuLoaderCircle, LuLogOut, LuMailCheck, LuRefreshCw } from 'react-icons/lu'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { firebaseConfigured } from '@/lib/firebase'
import { authMessage, useAuth } from './AuthProvider'
import LoginPage, { AuthShell } from './LoginPage'

/** Shows the app only to a signed-in user with a verified e-mail; otherwise the sign-in screens. */
export default function AuthGate({ children }) {
  const a = useAuth()
  if (!firebaseConfigured) {
    return (
      <AuthShell>
        <Alert variant="destructive"><AlertTitle>Sign-in isn’t configured</AlertTitle>
          <AlertDescription>Copy <code>frontend/.env.example</code> to <code>frontend/.env.local</code>, fill in the Firebase web config and restart the dev server.</AlertDescription>
        </Alert>
      </AuthShell>
    )
  }
  if (a.loading) {
    return <div className="flex min-h-svh items-center justify-center text-muted-foreground"><LuLoaderCircle className="size-6 animate-spin" /></div>
  }
  if (!a.user) return <LoginPage />
  if (!a.user.emailVerified) return <VerifyEmail />
  return children
}

function VerifyEmail() {
  const a = useAuth()
  const [busy, setBusy] = useState(false)
  const run = (fn, ok) => async () => {
    setBusy(true)
    try { await fn(); if (ok) toast.success(ok) } catch (e) { toast.error(authMessage(e)) } finally { setBusy(false) }
  }
  return (
    <AuthShell>
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2"><LuMailCheck /> Verify your e-mail</CardTitle>
          <CardDescription>We sent a link to <b>{a.user.email}</b>. Open it, then come back and press “I’ve verified”.</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-2">
          <Button onClick={run(async () => { await a.reload(); if (!a.user?.emailVerified) throw new Error('Not verified yet — open the link in the e-mail first.') })} disabled={busy}>
            <LuRefreshCw /> I’ve verified
          </Button>
          <Button variant="outline" onClick={run(a.resendVerification, 'Verification e-mail sent')} disabled={busy}>Send the e-mail again</Button>
          <Button variant="ghost" onClick={a.signOut}><LuLogOut /> Use another account</Button>
        </CardContent>
      </Card>
    </AuthShell>
  )
}
