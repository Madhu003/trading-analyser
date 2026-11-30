import { useState } from 'react'
import { toast } from 'sonner'
import { FcGoogle } from 'react-icons/fc'
import { LuChartCandlestick, LuLoaderCircle } from 'react-icons/lu'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Separator } from '@/components/ui/separator'
import { authMessage, useAuth } from './AuthProvider'

/** Centered layout for the sign-in screens. */
export function AuthShell({ children }) {
  return (
    <div className="flex min-h-svh flex-col items-center justify-center gap-6 bg-background p-4">
      <div className="flex items-center gap-2 text-lg font-semibold">
        <span className="flex size-8 items-center justify-center rounded-lg bg-primary text-primary-foreground"><LuChartCandlestick /></span>
        NIFTY 100 Breakouts
      </div>
      <div className="w-full max-w-sm">{children}</div>
    </div>
  )
}

export default function LoginPage() {
  const a = useAuth()
  const [mode, setMode] = useState('signin')  // signin | signup | reset
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(null)
  const [error, setError] = useState('')

  const attempt = (what, fn) => async (e) => {
    e?.preventDefault()
    setBusy(what); setError('')
    try { await fn() } catch (err) { setError(authMessage(err)) } finally { setBusy(null) }
  }
  const submit = attempt('form', async () => {
    if (mode === 'signin') await a.signIn(email, password)
    else if (mode === 'signup') { await a.signUp(email, password); toast.success('Account created', { description: 'Check your inbox for the verification link.' }) }
    else { await a.resetPassword(email); toast.success('Password reset e-mail sent', { description: email }); setMode('signin') }
  })
  const titles = {
    signin: ['Sign in', 'Use your e-mail and password, or Google.'],
    signup: ['Create account', 'You’ll get an e-mail to verify the address.'],
    reset: ['Reset password', 'We’ll e-mail you a link to choose a new one.'],
  }

  return (
    <AuthShell>
      <Card>
        <CardHeader>
          <CardTitle>{titles[mode][0]}</CardTitle>
          <CardDescription>{titles[mode][1]}</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          {a.denied && (
            <Alert variant="destructive"><AlertTitle>Access refused</AlertTitle>
              <AlertDescription>{a.denied}</AlertDescription></Alert>
          )}
          {error && <Alert variant="destructive"><AlertDescription>{error}</AlertDescription></Alert>}
          {mode !== 'reset' && (
            <>
              <Button variant="outline" onClick={attempt('google', a.google)} disabled={!!busy}>
                {busy === 'google' ? <LuLoaderCircle className="animate-spin" /> : <FcGoogle />} Continue with Google
              </Button>
              <div className="flex items-center gap-3 text-xs text-muted-foreground"><Separator className="flex-1" />or<Separator className="flex-1" /></div>
            </>
          )}
          <form onSubmit={submit} className="flex flex-col gap-3">
            <div className="grid gap-1.5">
              <Label htmlFor="email">E-mail</Label>
              <Input id="email" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
            </div>
            {mode !== 'reset' && (
              <div className="grid gap-1.5">
                <div className="flex items-center justify-between">
                  <Label htmlFor="password">Password</Label>
                  {mode === 'signin' && <button type="button" className="text-xs text-muted-foreground underline-offset-4 hover:underline" onClick={() => { setMode('reset'); setError('') }}>Forgot password?</button>}
                </div>
                <Input id="password" type="password" required minLength={6} autoComplete={mode === 'signup' ? 'new-password' : 'current-password'}
                  value={password} onChange={(e) => setPassword(e.target.value)} />
              </div>
            )}
            <Button type="submit" disabled={!!busy}>
              {busy === 'form' && <LuLoaderCircle className="animate-spin" />}
              {{ signin: 'Sign in', signup: 'Create account', reset: 'Send reset link' }[mode]}
            </Button>
          </form>
        </CardContent>
        <CardFooter className="justify-center text-sm text-muted-foreground">
          {mode === 'signin'
            ? <>No account? <Button variant="link" className="px-1" onClick={() => { setMode('signup'); setError('') }}>Create one</Button></>
            : <Button variant="link" onClick={() => { setMode('signin'); setError('') }}>Back to sign in</Button>}
        </CardFooter>
      </Card>
      <p className="mt-4 text-center text-xs text-muted-foreground">Only approved accounts can use this app — it places real orders.</p>
    </AuthShell>
  )
}
