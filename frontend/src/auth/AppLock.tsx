import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { LuFingerprint, LuLoaderCircle, LuLock, LuLogOut } from 'react-icons/lu'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import {
  type LockConfig, MAX_FAILS, PIN_LENGTH, checkPin, clearLock, deviceError, failCount, loadLock, markSeen,
  recordFail, resetFails, saveLock, shouldRelock, startsLocked, verifyDevice, waitAfter,
} from '@/lib/applock'
import { LockSetup } from '../components/AppLockCard'
import { useAuth } from './AuthProvider'
import { AuthShell } from './LoginPage'

interface AppLockState {
  config: LockConfig | null
  /** save a new lock (null = turn it off) */
  setConfig: (c: LockConfig | null) => void
  lockNow: () => void
}

const Ctx = createContext<AppLockState | null>(null)

export function useAppLock(): AppLockState {
  const c = useContext(Ctx)
  if (!c) throw new Error('useAppLock must be used inside <AppLock>')
  return c
}

/** First open on a device: the lock is required, so choose how to unlock before the app shows. */
function SetupScreen({ onSave }: { onSave: (c: LockConfig) => void }) {
  const { user, signOut } = useAuth()
  return (
    <AuthShell>
      <Card>
        <CardHeader className="items-center text-center">
          <span className="mx-auto mb-1 flex size-12 items-center justify-center rounded-full bg-muted"><LuLock className="size-5" /></span>
          <CardTitle>Lock this app</CardTitle>
          <CardDescription>This app shows your money and places real orders, so it is locked on every device. Choose how {user?.email ? <b>{user.email}</b> : 'you'} unlock it here.</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <LockSetup onSave={onSave} />
          <Button variant="ghost" size="sm" className="text-muted-foreground" onClick={() => signOut()}><LuLogOut /> Sign out</Button>
        </CardContent>
      </Card>
    </AuthShell>
  )
}

/** Inside the Google sign-in: shows the lock screen instead of the app while this device is locked. */
export default function AppLock({ children }: { children: ReactNode }) {
  const { user } = useAuth()
  const uid = user?.uid || 'anon'
  const [config, setConfigState] = useState<LockConfig | null>(() => loadLock(uid))
  const [locked, setLocked] = useState(() => startsLocked(uid, loadLock(uid)))
  const hiddenAt = useRef<number | null>(null)

  // another account signed in on this device -> its own lock
  useEffect(() => { const c = loadLock(uid); setConfigState(c); setLocked(startsLocked(uid, c)) }, [uid])

  useEffect(() => {
    if (!config) return
    const onVisibility = () => {
      if (document.visibilityState === 'hidden') {
        hiddenAt.current = Date.now()
        if (!locked) markSeen(uid)
        if (config.after === 0) setLocked(true)          // the app switcher then shows the lock, not your positions
      } else if (hiddenAt.current != null) {
        if (shouldRelock(config, Date.now() - hiddenAt.current)) setLocked(true)
        hiddenAt.current = null
      }
    }
    const onLeave = () => { if (!locked) markSeen(uid) }
    document.addEventListener('visibilitychange', onVisibility)
    window.addEventListener('pagehide', onLeave)
    const keepAlive = locked ? undefined : window.setInterval(() => { if (document.visibilityState === 'visible') markSeen(uid) }, 15_000)
    return () => {
      document.removeEventListener('visibilitychange', onVisibility)
      window.removeEventListener('pagehide', onLeave)
      if (keepAlive) window.clearInterval(keepAlive)
    }
  }, [config, locked, uid])

  const setConfig = useCallback((c: LockConfig | null) => {
    if (c) { saveLock(uid, c); markSeen(uid) } else clearLock(uid)
    setConfigState(c)
  }, [uid])
  const lockNow = useCallback(() => { if (config) setLocked(true) }, [config])
  const unlock = useCallback(() => { resetFails(uid); markSeen(uid); setLocked(false) }, [uid])

  const value = useMemo(() => ({ config, setConfig, lockNow }), [config, setConfig, lockNow])
  if (!config) return <SetupScreen onSave={(c) => { setConfig(c); setLocked(false) }} />
  if (locked) return <LockScreen uid={uid} config={config} onUnlock={unlock} />
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

function LockScreen({ uid, config, onUnlock }: { uid: string; config: LockConfig; onUnlock: () => void }) {
  const { user, signOut } = useAuth()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [pin, setPin] = useState('')
  const [waitUntil, setWaitUntil] = useState(() => (failCount(uid) ? Date.now() + waitAfter(failCount(uid)) * 1000 : 0))
  const [now, setNow] = useState(Date.now())
  const tried = useRef(false)

  const forgot = async () => { clearLock(uid); await signOut() }

  const tryDevice = useCallback(async (auto = false) => {
    setBusy(true); setError('')
    try {
      if (await verifyDevice(config)) onUnlock()
      else if (!auto) setError('The phone didn’t confirm it was you. Try again.')
    } catch (e) {
      if (!auto) setError(deviceError(e))     // the automatic prompt may be refused without a tap — just show the button
    } finally { setBusy(false) }
  }, [config, onUnlock])

  // phone unlock: ask straight away (Android allows it; iPhone may need the button)
  useEffect(() => {
    if (config.method !== 'device' || tried.current || document.visibilityState !== 'visible') return
    tried.current = true
    tryDevice(true)
  }, [config.method, tryDevice])

  useEffect(() => {
    if (waitUntil <= Date.now()) return
    const t = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(t)
  }, [waitUntil])
  const waiting = Math.max(0, Math.ceil((waitUntil - now) / 1000))

  const submitPin = async (e?: FormEvent) => {
    e?.preventDefault()
    if (busy || waiting || !pin) return
    setBusy(true); setError('')
    try {
      if (await checkPin(config, pin)) { onUnlock(); return }
      const fails = recordFail(uid)
      setPin('')
      if (fails >= MAX_FAILS) { await forgot(); return }
      const wait = waitAfter(fails)
      if (wait) { setWaitUntil(Date.now() + wait * 1000); setNow(Date.now()) }
      setError(`Wrong PIN. ${MAX_FAILS - fails} tries left before you have to sign in with Google again.`)
    } finally { setBusy(false) }
  }

  // unlock as soon as the last digit is typed
  useEffect(() => {
    if (config.length && pin.length === config.length) submitPin()
  }, [pin]) // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <AuthShell>
      <Card>
        <CardHeader className="items-center text-center">
          <span className="mx-auto mb-1 flex size-12 items-center justify-center rounded-full bg-muted"><LuLock className="size-5" /></span>
          <CardTitle>Locked</CardTitle>
          <CardDescription>{user?.email}</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          {error && <Alert variant="destructive"><AlertDescription>{error}</AlertDescription></Alert>}
          {config.method === 'device' ? (
            <Button size="lg" className="h-12 text-base" onClick={() => tryDevice()} disabled={busy} autoFocus>
              {busy ? <LuLoaderCircle className="animate-spin" /> : <LuFingerprint className="size-5" />} Unlock
            </Button>
          ) : (
            <form onSubmit={submitPin} className="flex flex-col gap-3">
              <Input type="password" inputMode="numeric" autoComplete="off" autoFocus aria-label="App PIN"
                maxLength={PIN_LENGTH.max} value={pin} disabled={busy || waiting > 0}
                placeholder={waiting ? `Wait ${waiting}s` : 'Enter your app PIN'}
                className="h-12 text-center text-xl tracking-[0.5em]"
                onChange={(e) => setPin(e.target.value.replace(/\D/g, ''))} />
              <Button type="submit" size="lg" className="h-12 text-base" disabled={busy || waiting > 0 || pin.length < PIN_LENGTH.min}>
                {busy ? <LuLoaderCircle className="animate-spin" /> : <LuLock />} Unlock
              </Button>
            </form>
          )}
          <Button variant="ghost" size="sm" className="text-muted-foreground" onClick={forgot}>
            <LuLogOut /> Can’t unlock? Sign in with Google again
          </Button>
        </CardContent>
      </Card>
      <p className="mt-4 text-center text-xs text-muted-foreground">After signing in with Google again you set a new unlock on this device.</p>
    </AuthShell>
  )
}
