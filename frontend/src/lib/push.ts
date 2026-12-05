/** Web push on this device: permission, subscription, and saving it on the backend. */
import { api } from '@/api/client'

import type { PushInfo } from '@/types/api'

/** iOS Safari's non-standard flag for an app opened from the home screen. */
interface IOSNavigator extends Navigator { standalone?: boolean }

export const pushSupported = (): boolean =>
  'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window

export const isStandalone = (): boolean =>
  window.matchMedia('(display-mode: standalone)').matches || (window.navigator as IOSNavigator).standalone === true
export const isIOS = (): boolean => /iphone|ipad|ipod/i.test(navigator.userAgent) ||
  (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1)

/** base64url (VAPID public key) -> bytes */
export const b64ToBytes = (b64: string): Uint8Array<ArrayBuffer> => {
  const s = atob((b64 + '='.repeat((4 - (b64.length % 4)) % 4)).replace(/-/g, '+').replace(/_/g, '/'))
  return Uint8Array.from(s, (c) => c.charCodeAt(0))
}

async function registration(): Promise<ServiceWorkerRegistration> {
  const reg = await navigator.serviceWorker.getRegistration()
  if (!reg) throw new Error('The app’s service worker isn’t running — open the deployed app (not the dev server) and reload.')
  return navigator.serviceWorker.ready
}

/** This device's current subscription (or null). */
export async function currentSubscription(): Promise<PushSubscription | null> {
  if (!pushSupported()) return null
  const reg = await navigator.serviceWorker.getRegistration()
  return reg ? reg.pushManager.getSubscription() : null
}

/** Ask permission (must run from a click), subscribe, and register the device on the backend. */
export async function enablePush(publicKey: string | null | undefined): Promise<PushInfo> {
  if (!pushSupported()) {
    throw new Error(isIOS() && !isStandalone()
      ? 'On iPhone, install the app first (Share → Add to Home Screen), open it from the home screen, then switch notifications on.'
      : 'This browser doesn’t support push notifications.')
  }
  if (!publicKey) throw new Error('Push isn’t configured on the server yet.')
  const permission = await Notification.requestPermission()
  if (permission !== 'granted') throw new Error('Notifications are blocked — allow them for this site in the browser settings.')
  const reg = await registration()
  let sub = await reg.pushManager.getSubscription()
  // a subscription made with another server key can't receive our pushes: replace it
  if (sub && sub.options?.applicationServerKey) {
    const current = new Uint8Array(sub.options.applicationServerKey)
    const wanted = b64ToBytes(publicKey)
    if (current.length !== wanted.length || current.some((b, i) => b !== wanted[i])) { await sub.unsubscribe(); sub = null }
  }
  sub = sub || await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64ToBytes(publicKey) })
  return api.push.subscribe(sub.toJSON())
}

export async function disablePush(): Promise<PushInfo | null> {
  const sub = await currentSubscription()
  if (!sub) return null
  const endpoint = sub.endpoint
  await sub.unsubscribe()
  return api.push.unsubscribe(endpoint)
}
