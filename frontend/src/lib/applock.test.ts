import { beforeEach, describe, expect, it } from 'vitest'
import {
  MAX_FAILS, b64url, checkPin, clearLock, failCount, fromB64url, loadLock, markSeen, pinConfig, recordFail,
  resetFails, saveLock, shouldRelock, startsLocked, userVerified, validPin, waitAfter,
} from './applock'

beforeEach(() => { localStorage.clear(); sessionStorage.clear() })

describe('app PIN', () => {
  it('accepts 4–8 digits only', () => {
    expect(validPin('1234')).toBe(true)
    expect(validPin('12345678')).toBe(true)
    expect(validPin('123')).toBe(false)
    expect(validPin('123456789')).toBe(false)
    expect(validPin('12a4')).toBe(false)
  })

  it('stores a hash, never the PIN, and checks it', async () => {
    const c = await pinConfig('4821', 60)
    expect(JSON.stringify(c)).not.toContain('4821')
    expect(c.length).toBe(4)
    expect(await checkPin(c, '4821')).toBe(true)
    expect(await checkPin(c, '4822')).toBe(false)
    expect(await checkPin(c, '48210')).toBe(false)
  })

  it('refuses a bad PIN', async () => {
    await expect(pinConfig('12', 0)).rejects.toThrow(/digits/)
  })
})

describe('when to lock', () => {
  it('starts locked on a fresh start, not right after a reload inside the lock time', async () => {
    const c = await pinConfig('1234', 300)
    expect(startsLocked('u', c, 1_000_000)).toBe(true)          // nothing seen in this tab
    markSeen('u', 1_000_000)
    expect(startsLocked('u', c, 1_000_000 + 60_000)).toBe(false) // came back from the Upstox login after 1 min
    expect(startsLocked('u', c, 1_000_000 + 301_000)).toBe(true)
    expect(startsLocked('u', { ...c, after: 0 }, 1_000_001)).toBe(true)
    expect(startsLocked('u', null)).toBe(false)
  })

  it('relocks after the chosen time in the background', async () => {
    const c = await pinConfig('1234', 60)
    expect(shouldRelock(c, 59_000)).toBe(false)
    expect(shouldRelock(c, 60_000)).toBe(true)
    expect(shouldRelock({ ...c, after: 0 }, 0)).toBe(true)
    expect(shouldRelock(null, 1e9)).toBe(false)
  })
})

describe('stored config', () => {
  it('is per account and cleared on turn off', async () => {
    const c = await pinConfig('1234', 60)
    saveLock('a', c)
    expect(loadLock('a')).toEqual(c)
    expect(loadLock('b')).toBeNull()
    recordFail('a')
    clearLock('a')
    expect(loadLock('a')).toBeNull()
    expect(failCount('a')).toBe(0)
  })

  it('ignores a broken config', () => {
    localStorage.setItem('app-lock:a', '{"method":"device"}')
    expect(loadLock('a')).toBeNull()
    localStorage.setItem('app-lock:a', 'not json')
    expect(loadLock('a')).toBeNull()
  })
})

describe('wrong PINs', () => {
  it('waits longer after repeated mistakes', () => {
    expect(waitAfter(1)).toBe(0)
    expect(waitAfter(2)).toBe(0)
    expect(waitAfter(3)).toBe(30)
    expect(waitAfter(4)).toBe(60)
    expect(waitAfter(MAX_FAILS)).toBeLessThanOrEqual(900)
    for (let i = 0; i < 3; i++) recordFail('u')
    expect(failCount('u')).toBe(3)
    resetFails('u')
    expect(failCount('u')).toBe(0)
  })
})

describe('phone unlock helpers', () => {
  it('round-trips base64url', () => {
    const bytes = new Uint8Array([0, 1, 250, 251, 252, 253, 254, 255, 62, 63])
    expect(Array.from(fromB64url(b64url(bytes)))).toEqual(Array.from(bytes))
    expect(b64url(bytes)).not.toMatch(/[+/=]/)
  })

  it('reads the user-verified flag from authenticator data', () => {
    const data = new Uint8Array(37)
    expect(userVerified(data)).toBe(false)
    data[32] = 0x05 // UP + UV
    expect(userVerified(data)).toBe(true)
    data[32] = 0x01 // presence only
    expect(userVerified(data)).toBe(false)
  })
})
