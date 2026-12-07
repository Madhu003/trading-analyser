import { useEffect, useState, type FormEvent } from 'react'
import { LuFingerprint, LuKeyRound, LuLoaderCircle, LuLock } from 'react-icons/lu'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { toast } from '@/lib/toast'
import {
  type LockConfig, LOCK_AFTER, PIN_LENGTH, checkPin, deviceError, deviceUnlockAvailable, pinConfig, registerDevice, validPin, verifyDevice,
} from '@/lib/applock'
import { useAppLock } from '../auth/AppLock'
import { useAuth } from '../auth/AuthProvider'
import Section from './Section'
import { ToneBadge } from './badges'

function LockAfterSelect({ value, onChange, id }: { value: number; onChange: (v: number) => void; id?: string }) {
  return (
    <Select value={String(value)} onValueChange={(v) => onChange(Number(v))}>
      <SelectTrigger id={id} className="w-full sm:w-56"><SelectValue /></SelectTrigger>
      <SelectContent>{LOCK_AFTER.map((o) => <SelectItem key={o.value} value={String(o.value)}>{o.label}</SelectItem>)}</SelectContent>
    </Select>
  )
}

/** Choose how this device unlocks: the phone's own unlock (fingerprint / face / screen lock) or an app PIN. */
export function LockSetup({ onSave }: { onSave: (c: LockConfig) => void }) {
  const { user } = useAuth()
  const [deviceOk, setDeviceOk] = useState<boolean | null>(null)
  const [after, setAfter] = useState(60)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [pinForm, setPinForm] = useState(false)
  const [pin, setPin] = useState('')
  const [pin2, setPin2] = useState('')

  useEffect(() => { deviceUnlockAvailable().then(setDeviceOk) }, [])

  const run = async (fn: () => Promise<void>) => {
    setBusy(true); setError('')
    try { await fn() } catch (e) { setError(deviceError(e)) } finally { setBusy(false) }
  }
  const useDevice = () => run(async () => {
    if (!user) return
    onSave(await registerDevice(user, after))
    toast.success('App lock on', { description: 'The app asks for your fingerprint / face / phone PIN.' })
  })
  const savePin = (e: FormEvent) => {
    e.preventDefault()
    if (!validPin(pin)) { setError(`The PIN must be ${PIN_LENGTH.min}–${PIN_LENGTH.max} digits.`); return }
    if (pin !== pin2) { setError('The two PINs are different.'); return }
    run(async () => {
      onSave(await pinConfig(pin, after))
      toast.success('App lock on', { description: 'The app asks for your PIN.' })
    })
  }

  return (
    <div className="space-y-3">
      {error && <Alert variant="destructive"><AlertDescription>{error}</AlertDescription></Alert>}
      <div className="grid gap-1.5">
        <Label htmlFor="lock-after-new" className="text-xs text-muted-foreground">Lock again when the app was in the background</Label>
        <LockAfterSelect id="lock-after-new" value={after} onChange={setAfter} />
      </div>
      {pinForm ? (
        <form onSubmit={savePin} className="flex flex-wrap items-end gap-2">
          <Input type="password" inputMode="numeric" autoFocus aria-label="New PIN" placeholder={`New PIN (${PIN_LENGTH.min}–${PIN_LENGTH.max} digits)`}
            className="w-52" maxLength={PIN_LENGTH.max} value={pin} onChange={(e) => setPin(e.target.value.replace(/\D/g, ''))} />
          <Input type="password" inputMode="numeric" aria-label="Repeat PIN" placeholder="Repeat PIN"
            className="w-40" maxLength={PIN_LENGTH.max} value={pin2} onChange={(e) => setPin2(e.target.value.replace(/\D/g, ''))} />
          <Button size="sm" type="submit" disabled={busy}><LuKeyRound /> Save PIN</Button>
          <Button size="sm" type="button" variant="ghost" onClick={() => { setPinForm(false); setError('') }}>Back</Button>
        </form>
      ) : (
        <div className="flex flex-wrap gap-2">
          <Button disabled={busy || !deviceOk} onClick={useDevice}>
            {busy ? <LuLoaderCircle className="animate-spin" /> : <LuFingerprint />} Use phone unlock
          </Button>
          <Button variant="outline" disabled={busy} onClick={() => setPinForm(true)}><LuKeyRound /> Set an app PIN</Button>
        </div>
      )}
      {deviceOk === false && (
        <p className="text-xs text-muted-foreground">Phone unlock (fingerprint / face) isn’t available in this browser — use an app PIN, or open the installed app on your phone.</p>
      )}
    </div>
  )
}

/** Settings: the app lock is always on; change how it unlocks, when it relocks, or lock now. */
export default function AppLockCard() {
  const lock = useAppLock()
  const c = lock.config
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [curPin, setCurPin] = useState<string | null>(null)

  // changing the method needs the current unlock first; then the app shows the set-up screen
  const change = async () => {
    if (!c) return
    setBusy(true); setError('')
    try {
      if (c.method === 'device') {
        if (!(await verifyDevice(c))) throw new Error('The phone didn’t confirm it was you.')
      } else {
        if (curPin == null) { setCurPin(''); return }
        if (!(await checkPin(c, curPin))) { setCurPin(''); throw new Error('Wrong PIN.') }
      }
      lock.setConfig(null)
    } catch (e) { setError(deviceError(e)) } finally { setBusy(false) }
  }

  return (
    <Section title={<span className="flex items-center gap-2"><LuLock /> App lock</span>}
      description="Always on: the app asks for your fingerprint, face or PIN when it is opened, and again after it was in the background.">
      <div className="space-y-3">
        {error && <Alert variant="destructive"><AlertDescription>{error}</AlertDescription></Alert>}
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span>This device:</span>
          {c ? <ToneBadge tone="success">on · {c.method === 'device' ? 'phone unlock' : 'app PIN'}</ToneBadge> : <ToneBadge>not set</ToneBadge>}
        </div>
        {c && (
          <>
            <div className="grid gap-1.5">
              <Label htmlFor="lock-after" className="text-xs text-muted-foreground">Lock again when the app was in the background</Label>
              <LockAfterSelect id="lock-after" value={c.after} onChange={(v) => lock.setConfig({ ...c, after: v })} />
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Button size="sm" variant="outline" onClick={lock.lockNow}><LuLock /> Lock now</Button>
              {curPin != null && (
                <Input type="password" inputMode="numeric" autoFocus aria-label="Current PIN" placeholder="Current PIN" className="w-36"
                  maxLength={PIN_LENGTH.max} value={curPin} onChange={(e) => setCurPin(e.target.value.replace(/\D/g, ''))}
                  onKeyDown={(e) => { if (e.key === 'Enter') change() }} />
              )}
              <Button size="sm" variant="ghost" disabled={busy} onClick={change}>
                {busy ? <LuLoaderCircle className="animate-spin" /> : <LuKeyRound />} {curPin != null ? 'Confirm' : 'Change unlock method'}
              </Button>
            </div>
          </>
        )}
        <p className="text-xs text-muted-foreground">Kept on this device only. If you forget the PIN, “Sign in with Google again” on the lock screen lets you set a new one.</p>
      </div>
    </Section>
  )
}
