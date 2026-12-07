import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const a = {
  user: null as unknown, denied: null, redirectError: null,
  google: vi.fn(async () => {}), emailSignIn: vi.fn(async () => {}), emailSignUp: vi.fn(async () => {}),
  resetPassword: vi.fn(async () => {}), resendVerification: vi.fn(async () => {}), refreshUser: vi.fn(async () => false), signOut: vi.fn(async () => {}),
}
vi.mock('./AuthProvider', async (orig) => ({ ...(await orig<typeof import('./AuthProvider')>()), useAuth: () => a }))
vi.mock('@/lib/firebase', () => ({ auth: null, googleProvider: {}, firebaseConfigured: true, idToken: async () => '' }))

const { default: LoginPage, VerifyEmailPage } = await import('./LoginPage')
const { acceptedUser } = await import('./AuthProvider')

beforeEach(() => vi.clearAllMocks())

describe('who gets in', () => {
  const u = (providerId: string, emailVerified = true) => ({ providerData: [{ providerId }], emailVerified }) as never
  it('Google, or a password account with a verified e-mail', () => {
    expect(acceptedUser(u('google.com'))).toBe('ok')
    expect(acceptedUser(u('password'))).toBe('ok')
    expect(acceptedUser(u('password', false))).toBe('verify')
    expect(acceptedUser(u('anonymous'))).toBe('no')
    expect(acceptedUser(null)).toBe('no')
  })
})

describe('login page', () => {
  it('signs in with e-mail and password', async () => {
    render(<LoginPage />)
    await userEvent.type(screen.getByLabelText('E-mail'), 'me@example.com')
    await userEvent.type(screen.getByLabelText('Password'), 'secret123')
    await userEvent.click(screen.getByRole('button', { name: /Sign in with e-mail/ }))
    expect(a.emailSignIn).toHaveBeenCalledWith('me@example.com', 'secret123')
  })

  it('creates an account', async () => {
    render(<LoginPage />)
    await userEvent.click(screen.getByRole('button', { name: 'Create one' }))
    await userEvent.type(screen.getByLabelText('E-mail'), 'meena@example.com')
    await userEvent.type(screen.getByLabelText('Password'), 'longpassword')
    await userEvent.click(screen.getByRole('button', { name: /Create account/ }))
    expect(a.emailSignUp).toHaveBeenCalledWith('meena@example.com', 'longpassword')
  })

  it('sends a password reset link', async () => {
    render(<LoginPage />)
    await userEvent.click(screen.getByRole('button', { name: 'Forgot password?' }))
    await userEvent.type(screen.getByLabelText('E-mail'), 'me@example.com')
    await userEvent.click(screen.getByRole('button', { name: /Send reset link/ }))
    expect(a.resetPassword).toHaveBeenCalledWith('me@example.com')
    expect(await screen.findByText(/reset link is on its way/)).toBeInTheDocument()
  })

  it('still offers Google', async () => {
    render(<LoginPage />)
    await userEvent.click(screen.getByRole('button', { name: /Continue with Google/ }))
    expect(a.google).toHaveBeenCalled()
  })

  it('keeps an unverified account out until the link is clicked', async () => {
    a.user = { email: 'meena@example.com' }
    render(<VerifyEmailPage />)
    await userEvent.click(screen.getByRole('button', { name: /I’ve verified it/ }))
    expect(a.refreshUser).toHaveBeenCalled()
    expect(await screen.findByText(/Not verified yet/)).toBeInTheDocument()
  })
})
