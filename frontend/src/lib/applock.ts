/**
 * App lock: after the Google sign-in, this device asks for the phone's own unlock (fingerprint / face /
 * screen-lock PIN, via WebAuthn) or an app PIN when the app is opened, and again after it was in the
 * background for a while.
 *
 * It is a lock for THIS device (kept in localStorage, per Google account): it stops someone who picks up
 * your unlocked phone. The server still checks the Google sign-in on every call.
 */

export type LockMethod = 'device' | 'pin'

export interface LockConfig {
  method: LockMethod
  /** lock again after this many seconds in the background (0 = as soon as you leave the app) */
  after: number
  /** device: WebAuthn credential id (base64url) */
  credentialId?: string
  /** pin: PBKDF2 salt + hash (base64url) */
  salt?: string
  hash?: string
  /** pin: number of digits (so it unlocks as soon as you type the last one) */
  length?: number
}

export const LOCK_AFTER: { value: number; label: string }[] = [
  { value: 0, label: 'Right away' },
  { value: 60, label: 'After 1 minute' },
  { value: 300, label: 'After 5 minutes' },
  { value: 900, label: 'After 15 minutes' },
]
export const PIN_LENGTH = { min: 4, max: 8 }
/** wrong PINs in a row before a wait; after MAX_FAILS the app signs out (Google sign-in needed again) */
export const FAILS_BEFORE_WAIT = 3
export const MAX_FAILS = 10

const configKey = (uid: string) => `app-lock:${uid}`
const failsKey = (uid: string) => `app-lock-fails:${uid}`
/** sessionStorage: last time the app was unlocked and in view (survives the Upstox login redirect, not a restart) */
const seenKey = (uid: string) => `app-lock-seen:${uid}`

export function loadLock(uid: string): LockConfig | null {
  try {
    const raw = localStorage.getItem(configKey(uid))
    const c = raw ? (JSON.parse(raw) as LockConfig) : null
    if (!c || (c.method === 'device' && !c.credentialId) || (c.method === 'pin' && !(c.salt && c.hash))) return null
    return c
  } catch { return null }
}
export function saveLock(uid: string, c: LockConfig): void { localStorage.setItem(configKey(uid), JSON.stringify(c)) }
export function clearLock(uid: string): void {
  localStorage.removeItem(configKey(uid)); localStorage.removeItem(failsKey(uid)); sessionStorage.removeItem(seenKey(uid))
}

export function markSeen(uid: string, now = Date.now()): void { try { sessionStorage.setItem(seenKey(uid), String(now)) } catch { /* private mode */ } }

/** Should the app start locked? Yes on a fresh start; no right after a reload/redirect inside the lock time. */
export function startsLocked(uid: string, c: LockConfig | null, now = Date.now()): boolean {
  if (!c) return false
  const seen = Number(sessionStorage.getItem(seenKey(uid)) || 0)
  return !seen || c.after === 0 || now - seen > c.after * 1000
}

/** Back from the background after `away` ms: lock? */
export const shouldRelock = (c: LockConfig | null, awayMs: number): boolean => !!c && awayMs >= c.after * 1000

// ---- wrong-PIN counter -------------------------------------------------------------------------------

export const failCount = (uid: string): number => Number(localStorage.getItem(failsKey(uid)) || 0)
export function recordFail(uid: string): number { const n = failCount(uid) + 1; localStorage.setItem(failsKey(uid), String(n)); return n }
export function resetFails(uid: string): void { localStorage.removeItem(failsKey(uid)) }
/** seconds to wait before the next try: 30 s after 3 wrong, doubling, max 15 min */
export const waitAfter = (fails: number): number => (fails < FAILS_BEFORE_WAIT ? 0 : Math.min(900, 30 * 2 ** (fails - FAILS_BEFORE_WAIT)))

// ---- encoding ----------------------------------------------------------------------------------------

export function b64url(buf: ArrayBuffer | Uint8Array): string {
  const bytes = buf instanceof Uint8Array ? buf : new Uint8Array(buf)
  let s = ''
  bytes.forEach((b) => { s += String.fromCharCode(b) })
  return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
}
export function fromB64url(s: string): Uint8Array<ArrayBuffer> {
  const bin = atob(s.replace(/-/g, '+').replace(/_/g, '/') + '==='.slice((s.length + 3) % 4))
  const out = new Uint8Array(new ArrayBuffer(bin.length))
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i)
  return out
}
const random = (n: number): Uint8Array<ArrayBuffer> => crypto.getRandomValues(new Uint8Array(new ArrayBuffer(n)))

// ---- PIN ---------------------------------------------------------------------------------------------

export const validPin = (pin: string): boolean => new RegExp(`^\\d{${PIN_LENGTH.min},${PIN_LENGTH.max}}$`).test(pin)

async function pbkdf2(pin: string, salt: Uint8Array<ArrayBuffer>): Promise<string> {
  const key = await crypto.subtle.importKey('raw', new TextEncoder().encode(pin), 'PBKDF2', false, ['deriveBits'])
  const bits = await crypto.subtle.deriveBits({ name: 'PBKDF2', salt, iterations: 200_000, hash: 'SHA-256' }, key, 256)
  return b64url(bits)
}

export async function pinConfig(pin: string, after: number): Promise<LockConfig> {
  if (!validPin(pin)) throw new Error(`The PIN must be ${PIN_LENGTH.min}–${PIN_LENGTH.max} digits`)
  const salt = random(16)
  return { method: 'pin', after, salt: b64url(salt), hash: await pbkdf2(pin, salt), length: pin.length }
}

export async function checkPin(c: LockConfig, pin: string): Promise<boolean> {
  if (c.method !== 'pin' || !c.salt || !c.hash) return false
  const got = await pbkdf2(pin, fromB64url(c.salt))
  // constant-time compare
  let diff = got.length ^ c.hash.length
  for (let i = 0; i < Math.max(got.length, c.hash.length); i++) diff |= (got.charCodeAt(i) || 0) ^ (c.hash.charCodeAt(i) || 0)
  return diff === 0
}

// ---- phone unlock (WebAuthn platform authenticator) --------------------------------------------------

/** Can this device unlock with fingerprint / face / its screen lock? */
export async function deviceUnlockAvailable(): Promise<boolean> {
  try {
    return typeof window !== 'undefined' && window.isSecureContext && !!window.PublicKeyCredential
      && await PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable()
  } catch { return false }
}

/** Register this device's unlock (shows the fingerprint / face prompt). */
export async function registerDevice(user: { uid: string; email?: string | null; displayName?: string | null }, after: number): Promise<LockConfig> {
  const cred = await navigator.credentials.create({
    publicKey: {
      challenge: random(32),
      rp: { name: 'Trading desk', id: location.hostname },
      user: { id: random(16), name: user.email || user.uid, displayName: user.displayName || user.email || 'Trading desk' },
      pubKeyCredParams: [{ type: 'public-key', alg: -7 }, { type: 'public-key', alg: -257 }],
      authenticatorSelection: { authenticatorAttachment: 'platform', userVerification: 'required', residentKey: 'discouraged' },
      attestation: 'none',
      timeout: 60_000,
    },
  }) as PublicKeyCredential | null
  if (!cred) throw new Error('The phone unlock wasn’t set up')
  return { method: 'device', after, credentialId: b64url(cred.rawId) }
}

/** User-verified flag (UV, bit 2) in WebAuthn authenticator data. */
export const userVerified = (authData: ArrayBuffer | Uint8Array): boolean => {
  const b = authData instanceof Uint8Array ? authData : new Uint8Array(authData)
  return b.length > 32 && (b[32] & 0x04) !== 0
}

/** Ask the phone to verify you (fingerprint / face / screen lock). Resolves true when it did. */
export async function verifyDevice(c: LockConfig): Promise<boolean> {
  if (c.method !== 'device' || !c.credentialId) return false
  const challenge = random(32)
  const cred = await navigator.credentials.get({
    publicKey: {
      challenge,
      rpId: location.hostname,
      allowCredentials: [{ type: 'public-key', id: fromB64url(c.credentialId), transports: ['internal'] }],
      userVerification: 'required',
      timeout: 60_000,
    },
  }) as PublicKeyCredential | null
  if (!cred || b64url(cred.rawId) !== c.credentialId) return false
  const res = cred.response as AuthenticatorAssertionResponse
  const client = JSON.parse(new TextDecoder().decode(res.clientDataJSON)) as { type?: string; challenge?: string }
  return client.type === 'webauthn.get' && client.challenge === b64url(challenge) && userVerified(res.authenticatorData)
}

/** Readable message for a WebAuthn failure. */
export function deviceError(e: unknown): string {
  const name = (e as { name?: string })?.name
  if (name === 'NotAllowedError') return 'Cancelled, or the phone didn’t recognise you. Try again.'
  if (name === 'InvalidStateError') return 'This phone already has an unlock for this app — try again.'
  if (name === 'SecurityError') return 'Phone unlock needs the app on https (the deployed site).'
  return (e as Error)?.message || 'Phone unlock failed'
}
