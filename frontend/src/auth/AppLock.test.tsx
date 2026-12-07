import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { loadLock, pinConfig, saveLock } from '@/lib/applock'
import AppLock from './AppLock'

const signOut = vi.fn(async () => {})
vi.mock('./AuthProvider', () => ({
  useAuth: () => ({ user: { uid: 'u1', email: 'me@example.com' }, signOut }),
  authMessage: (e: Error) => e.message,
}))

beforeEach(() => { localStorage.clear(); sessionStorage.clear(); signOut.mockClear() })

describe('AppLock', () => {
  it('is on by default: with no lock yet it asks to set one up before showing the app', async () => {
    render(<AppLock><p>the app</p></AppLock>)
    expect(screen.queryByText('the app')).not.toBeInTheDocument()
    expect(screen.getByText('Lock this app')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /Set an app PIN/ }))
    await userEvent.type(screen.getByLabelText('New PIN'), '1357')
    await userEvent.type(screen.getByLabelText('Repeat PIN'), '1357')
    await userEvent.click(screen.getByRole('button', { name: /Save PIN/ }))
    expect(await screen.findByText('the app')).toBeInTheDocument()
    expect(loadLock('u1')?.method).toBe('pin')
  })

  it('asks for the PIN on start and opens with the right one', async () => {
    saveLock('u1', await pinConfig('2468', 60))
    render(<AppLock><p>the app</p></AppLock>)
    expect(screen.queryByText('the app')).not.toBeInTheDocument()
    expect(screen.getByText('Locked')).toBeInTheDocument()

    await userEvent.type(screen.getByLabelText('App PIN'), '1111')
    expect(await screen.findByText(/Wrong PIN/)).toBeInTheDocument()
    expect(screen.queryByText('the app')).not.toBeInTheDocument()

    await userEvent.type(screen.getByLabelText('App PIN'), '2468')
    expect(await screen.findByText('the app')).toBeInTheDocument()
  })

  it('locks again when the app comes back from the background', async () => {
    saveLock('u1', { ...(await pinConfig('2468', 0)) })
    sessionStorage.setItem('app-lock-seen:u1', String(Date.now()))
    render(<AppLock><p>the app</p></AppLock>)
    // after = 0 always starts locked; unlock first
    await userEvent.type(screen.getByLabelText('App PIN'), '2468')
    await screen.findByText('the app')

    const vis = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden')
    act(() => { document.dispatchEvent(new Event('visibilitychange')) })
    vis.mockReturnValue('visible')
    act(() => { document.dispatchEvent(new Event('visibilitychange')) })
    expect(screen.getByText('Locked')).toBeInTheDocument()
    vis.mockRestore()
  })

  it('"Can’t unlock" turns the lock off and signs out', async () => {
    saveLock('u1', await pinConfig('2468', 60))
    render(<AppLock><p>the app</p></AppLock>)
    await userEvent.click(screen.getByRole('button', { name: /Sign in with Google again/ }))
    await waitFor(() => expect(signOut).toHaveBeenCalled())
    expect(loadLock('u1')).toBeNull()
  })
})
