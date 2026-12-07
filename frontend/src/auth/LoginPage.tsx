import { useState, type FormEvent, type ReactNode } from 'react'
import { FcGoogle } from 'react-icons/fc'
import { LuChartCandlestick, LuLoaderCircle, LuLogOut, LuMail, LuMailCheck, LuRefreshCw } from 'react-icons/lu'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { authMessage, useAuth } from './AuthProvider'

/** Centered layout for the sign-in screens. */
export function AuthShell({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-svh flex-col items-center justify-center gap-6 bg-background p-4 pt-[max(1rem,env(safe-area-inset-top))] pb-[max(1rem,env(safe-area-inset-bottom))]">
      <div className="flex items-center gap-2 text-lg font-semibold">
        <span className="flex size-8 items-center justify-center rounded-lg bg-primary text-primary-foreground"><LuChartCandlestick /></span>
        Trading desk
      </div>
      <div className="w-full max-w-sm">{children}</div>
    </div>
  )
}

/** Sign in only — no sign-up, no password reset here. Accounts and passwords are set by the owner in Firebase.
 *  Google, or e-mail + password; only approved e-mails get in (the backend checks every call). */
export default function LoginPage() {
  const a = useAuth()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState('')

  const run = (what: string, fn: () => Promise<unknown>) => async () => {
    setBusy(what); setError('')
    try { await fn() } catch (err) { setError(authMessage(err)) } finally { setBusy(null) }
  }
  const google = run('google', () => a.google())
  const submit = (e: FormEvent) => { e.preventDefault(); run('email', () => a.emailSignIn(email, password))() }
  const shown = error || a.redirectError

  return (
    <AuthShell>
      <Card>
        <CardHeader>
          <CardTitle>Sign in</CardTitle>
          <CardDescription>With Google, or your e-mail and password.</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          {a.denied && <Alert variant="destructive"><AlertTitle>Access refused</AlertTitle><AlertDescription>{a.denied}</AlertDescription></Alert>}
          {shown && <Alert variant="destructive"><AlertDescription>{shown}</AlertDescription></Alert>}

          <Button size="lg" variant="outline" className="h-12 text-base" onClick={google} disabled={!!busy}>
            {busy === 'google' ? <LuLoaderCircle className="animate-spin" /> : <FcGoogle className="size-5" />} Continue with Google
          </Button>
          <div className="flex items-center gap-3 text-xs text-muted-foreground"><span className="h-px flex-1 bg-border" />or<span className="h-px flex-1 bg-border" /></div>

          <form onSubmit={submit} className="grid gap-3">
            <div className="grid gap-1.5">
              <Label htmlFor="login-email">E-mail</Label>
              <Input id="login-email" type="email" autoComplete="username" inputMode="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
            </div>
            <div className="grid gap-1.5">
              <Label htmlFor="login-password">Password</Label>
              <Input id="login-password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
            </div>
            <Button type="submit" size="lg" className="h-11" disabled={!!busy}>
              {busy === 'email' ? <LuLoaderCircle className="animate-spin" /> : <LuMail />} Sign in
            </Button>
          </form>
        </CardContent>
      </Card>
      <div className="mt-4 space-y-1 text-center text-xs text-muted-foreground">
        <p>Only approved accounts can use this app — it places real orders.</p>
        <p>This app never e-mails, texts or calls you for a password, PIN or OTP, and never sends sign-in links. Ignore anything that does.</p>
      </div>
    </AuthShell>
  )
}

/** A password account whose e-mail isn't verified yet: the app stays closed until the link is clicked. */
export function VerifyEmailPage() {
  const a = useAuth()
  const [busy, setBusy] = useState<string | null>(null)
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const run = (what: string, fn: () => Promise<void>) => async () => {
    setBusy(what); setMsg(null)
    try { await fn() } catch (err) { setMsg({ ok: false, text: authMessage(err) }) } finally { setBusy(null) }
  }
  const check = run('check', async () => {
    if (!(await a.refreshUser())) setMsg({ ok: false, text: 'Not verified yet — open the link in the e-mail first (check spam too).' })
  })
  const resend = run('resend', async () => { await a.resendVerification(); setMsg({ ok: true, text: 'Sent again — check your inbox (and spam).' }) })

  return (
    <AuthShell>
      <Card>
        <CardHeader className="items-center text-center">
          <span className="mx-auto mb-1 flex size-12 items-center justify-center rounded-full bg-muted"><LuMailCheck className="size-5" /></span>
          <CardTitle>Verify your e-mail</CardTitle>
          <CardDescription>We sent a link to <b>{a.user?.email}</b>. Open it, then come back and tap the button.</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          {msg && <Alert variant={msg.ok ? 'default' : 'destructive'}><AlertDescription>{msg.text}</AlertDescription></Alert>}
          <Button size="lg" className="h-11" onClick={check} disabled={!!busy}>
            {busy === 'check' ? <LuLoaderCircle className="animate-spin" /> : <LuRefreshCw />} I’ve verified it
          </Button>
          <Button variant="outline" onClick={resend} disabled={!!busy}>
            {busy === 'resend' ? <LuLoaderCircle className="animate-spin" /> : <LuMail />} Send the link again
          </Button>
          <Button variant="ghost" size="sm" className="text-muted-foreground" onClick={() => a.signOut()}><LuLogOut /> Use another account</Button>
        </CardContent>
      </Card>
    </AuthShell>
  )
}
