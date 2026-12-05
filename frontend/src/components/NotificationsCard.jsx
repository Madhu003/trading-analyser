import { useEffect, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { LuBell, LuBellOff, LuLoaderCircle, LuSend } from 'react-icons/lu'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { toast } from '@/lib/toast'
import { currentSubscription, disablePush, enablePush, isIOS, isStandalone, pushSupported } from '@/lib/push'
import { api } from '../api/client'
import { keys, usePushInfo } from '../api/queries'
import Section from './Section'
import { ToneBadge } from './badges'
import { dateTime } from '../format'

/** Is push switched on for this device? (null while checking) */
export function useThisDevicePush() {
  const [endpoint, setEndpoint] = useState(null)
  const [checked, setChecked] = useState(false)
  const refresh = async () => {
    try { setEndpoint((await currentSubscription())?.endpoint || null) } catch { setEndpoint(null) }
    setChecked(true)
  }
  useEffect(() => { refresh() }, [])
  return { endpoint, checked, refresh }
}

/** Settings card: switch the morning "Connect Upstox" reminder on for this device, test it. */
export default function NotificationsCard() {
  const qc = useQueryClient()
  const info = usePushInfo()
  const device = useThisDevicePush()
  const [busy, setBusy] = useState(null)
  const i = info.data
  const onHere = !!device.endpoint && !!i?.devices.some((d) => d.endpoint === device.endpoint)

  const act = (what, fn, ok) => async () => {
    setBusy(what)
    try {
      const res = await fn()
      if (res?.devices) qc.setQueryData(keys.push, res)
      await device.refresh()
      if (ok) toast.success(ok(res))
    } catch (e) {
      toast.error('Notifications', { description: e.message })
    } finally { setBusy(null) }
  }

  const iosHint = isIOS() && !isStandalone()
  return (
    <Section title={<span className="flex items-center gap-2"><LuBell /> Notifications</span>}
      description={i?.reminders
        ? <>Every trading morning at <b>{i.reminder_times.join(', ')} IST</b>, if Upstox isn’t connected yet, you get a notification. Tap it to open the Upstox login.</>
        : 'Morning reminders are switched off on this server (PUSH_REMINDERS). You can still enable this device and send a test.'}>
      <div className="space-y-3">
        {info.error && <Alert variant="destructive"><AlertDescription>{info.error.message}</AlertDescription></Alert>}
        {i && !i.configured && <Alert><AlertDescription>Push isn’t set up on the server yet: run <code>python main.py vapid</code> in backend/ and restart the API.</AlertDescription></Alert>}
        {iosHint && <Alert><AlertDescription>On iPhone / iPad notifications only work in the installed app: Safari → Share → Add to Home Screen, then open it from the home screen and switch them on there.</AlertDescription></Alert>}
        {!pushSupported() && !iosHint && <Alert><AlertDescription>This browser doesn’t support push notifications.</AlertDescription></Alert>}

        <div className="flex flex-wrap items-center gap-2">
          <span className="text-sm">This device:</span>
          {!device.checked ? <LuLoaderCircle className="animate-spin" />
            : onHere ? <ToneBadge tone="success">on</ToneBadge> : <ToneBadge>off</ToneBadge>}
          {typeof Notification !== 'undefined' && Notification.permission === 'denied' && <ToneBadge tone="danger">blocked in browser settings</ToneBadge>}
        </div>

        <div className="flex flex-wrap gap-2">
          {onHere ? (
            <Button variant="outline" size="sm" disabled={!!busy} onClick={act('off', disablePush, () => 'Notifications off on this device')}>
              {busy === 'off' ? <LuLoaderCircle className="animate-spin" /> : <LuBellOff />} Turn off here
            </Button>
          ) : (
            <Button size="sm" disabled={!!busy || !i?.configured || !pushSupported()} onClick={act('on', () => enablePush(i.public_key), () => 'Notifications on for this device')}>
              {busy === 'on' ? <LuLoaderCircle className="animate-spin" /> : <LuBell />} Turn on for this device
            </Button>
          )}
          <Button variant="outline" size="sm" disabled={!!busy || !i?.devices.length} onClick={act('test', api.push.test, (r) => `Test sent to ${r.sent} device${r.sent === 1 ? '' : 's'}`)}>
            {busy === 'test' ? <LuLoaderCircle className="animate-spin" /> : <LuSend />} Send test
          </Button>
          <Button variant="outline" size="sm" disabled={!!busy || !i?.devices.length} onClick={act('remind', api.push.remindNow, (r) => `Reminder sent to ${r.sent} device${r.sent === 1 ? '' : 's'}`)}>
            {busy === 'remind' ? <LuLoaderCircle className="animate-spin" /> : <LuSend />} Try the morning reminder
          </Button>
        </div>

        {i?.devices.length > 0 && (
          <ul className="space-y-1 text-xs text-muted-foreground">
            {i.devices.map((d) => (
              <li key={d.endpoint} className="truncate">
                {d.endpoint === device.endpoint ? <b className="text-foreground">This device · </b> : null}
                {shortAgent(d.user_agent)} · on since {dateTime(d.created_at)}{d.last_sent_at && ` · last sent ${dateTime(d.last_sent_at)}`}
              </li>
            ))}
          </ul>
        )}
      </div>
    </Section>
  )
}

function shortAgent(ua = '') {
  const os = /iphone|ipad/i.test(ua) ? 'iPhone/iPad' : /android/i.test(ua) ? 'Android' : /mac os/i.test(ua) ? 'Mac' : /windows/i.test(ua) ? 'Windows' : 'Device'
  const br = /edg\//i.test(ua) ? 'Edge' : /chrome|crios/i.test(ua) ? 'Chrome' : /firefox|fxios/i.test(ua) ? 'Firefox' : /safari/i.test(ua) ? 'Safari' : ''
  return [os, br].filter(Boolean).join(' · ')
}
