import { useEffect, useState, type FormEvent } from 'react'
import { LuFingerprint, LuKeyRound, LuLoaderCircle, LuLock, LuLockOpen } from 'react-icons/lu'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { toast } from '@/lib/toast'
import {
  LOCK_AFTER, PIN_LENGTH, checkPin, deviceError, deviceUnlockAvailable, pinConfig, registerDevice, validPin, verifyDevice,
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

/** Settings: lock the app on this device with the phone's fingerprint / face / screen lock, or an app PIN. */
export default function AppLockCard() {
  const { user } = useAuth()
  const lock = useAppLock()
  const c = lock.config
  const [deviceOk, setDeviceOk] = useState<boolean | null>(null)
  const [after, setAfter] = useState(60)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [pinForm, setPinForm] = useState(false)
  const [pin, setPin] = useState('')
  const [pin2, setPin2] = useState('')
  const [offPin, setOffPin] = useState<string | null>(null)

  useEffect(() => { deviceUnlockAvailable().then(setDeviceOk) }, [])

  const run = async (fn: () => Promise<void>) => {
    setBusy(true); setError('')
    try { await fn() } catch (e) { setError(deviceError(e)) } finally { setBusy(false) }
  }

  const useDevice = () => run(async () => {
    if (!user) return
    lock.setConfig(await registerDevice(user, after))
    toast.success('App lock on', { description: 'The app now asks for your fingerprint / face / phone PIN.' })
  })

  const savePin = (e: FormEvent) => {
    e.preventDefault()
    if (!validPin(pin)) { setError(`The PIN must be ${PIN_LENGTH.min}–${PIN_LENGTH.max} digits.`); return }
    if (pin !== pin2) { setError('The two PINs are different.'); return }
    run(async () => {
      lock.setConfig(await pinConfig(pin, after))
      setPin(''); setPin2(''); setPinForm(false)
      toast.success('App lock on', { description: 'The app now asks for your PIN.' })
    })
  }

  // turning it off needs the same unlock first
  const turnOff = () => run(async () => {
    if (!c) return
    if (c.method === 'device') {
      if (!(await verifyDevice(c))) throw new Error('The phone didn’t confirm it was you.')
    } else {
      if (offPin == null) { setOffPin(''); return }
      if (!(await checkPin(c, offPin))) { setOffPin(''); throw new Error('Wrong PIN.') }
    }
    lock.setConfig(null); setOffPin(null)
    toast.success('App lock off on this device')
  })

  return (
    <Section title={<span className="flex items-center gap-2"><LuLock /> App lock</span>}
      description="Ask for your fingerprint, face or a PIN when the app is opened on this device, and again after it was in the background.">
      <div className="space-y-3">
        {error && <Alert variant="destructive"><AlertDescription>{error}</AlertDescription></Alert>}
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span>This device:</span>
          {c ? <ToneBadge tone="success">on · {c.method === 'device' ? 'phone unlock' : 'app PIN'}</ToneBadge> : <ToneBadge>off</ToneBadge>}
        </div>

        <div className="grid gap-1.5">
          <Label htmlFor="lock-after" className="text-xs text-muted-foreground">Lock again when the app was in the background</Label>
          <LockAfterSelect id="lock-after" value={c ? c.after : after} onChange={(v) => (c ? lock.setConfig({ ...c, after: v }) : setAfter(v))} />
        </div>

        {c ? (
          <div className="flex flex-wrap items-center gap-2">
            <Button size="sm" variant="outline" onClick={lock.lockNow}><LuLock /> Lock now</Button>
            {offPin != null && (
              <Input type="password" inputMode="numeric" autoFocus aria-label="Current PIN" placeholder="Current PIN" className="w-36"
                maxLength={PIN_LENGTH.max} value={offPin} onChange={(e) => setOffPin(e.target.value.replace(/\D/g, ''))}
                onKeyDown={(e) => { if (e.key === 'Enter') turnOff() }} />
            )}
            <Button size="sm" variant="ghost" disabled={busy} onClick={turnOff}>
              {busy ? <LuLoaderCircle className="animate-spin" /> : <LuLockOpen />} {offPin != null ? 'Confirm turn off' : 'Turn off'}
            </Button>
          </div>
        ) : pinForm ? (
          <form onSubmit={savePin} className="flex flex-wrap items-end gap-2">
            <Input type="password" inputMode="numeric" autoFocus aria-label="New PIN" placeholder={`New PIN (${PIN_LENGTH.min}–${PIN_LENGTH.max} digits)`}
              className="w-52" maxLength={PIN_LENGTH.max} value={pin} onChange={(e) => setPin(e.target.value.replace(/\D/g, ''))} />
            <Input type="password" inputMode="numeric" aria-label="Repeat PIN" placeholder="Repeat PIN"
              className="w-40" maxLength={PIN_LENGTH.max} value={pin2} onChange={(e) => setPin2(e.target.value.replace(/\D/g, ''))} />
            <Button size="sm" type="submit" disabled={busy}><LuKeyRound /> Save PIN</Button>
            <Button size="sm" type="button" variant="ghost" onClick={() => { setPinForm(false); setError('') }}>Cancel</Button>
          </form>
        ) : (
          <div className="flex flex-wrap gap-2">
            <Button size="sm" disabled={busy || !deviceOk} onClick={useDevice}>
              {busy ? <LuLoaderCircle className="animate-spin" /> : <LuFingerprint />} Use phone unlock
            </Button>
            <Button size="sm" variant="outline" disabled={busy} onClick={() => setPinForm(true)}><LuKeyRound /> Set an app PIN</Button>
          </div>
        )}
        {!c && deviceOk === false && (
          <p className="text-xs text-muted-foreground">Phone unlock (fingerprint / face) isn’t available in this browser — use an app PIN, or open the installed app on your phone.</p>
        )}
        <p className="text-xs text-muted-foreground">Kept on this device only. If you forget the PIN, “Sign in with Google again” on the lock screen turns the lock off.</p>
      </div>
    </Section>
  )
}
