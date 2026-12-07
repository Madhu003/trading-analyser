import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const a = {
  user: null as unknown, denied: null, redirectError: null,
  google: vi.fn(async () => {}), emailSignIn: vi.fn(async () => {}), 
  resendVerification: vi.fn(async () => {}), refreshUser: vi.fn(async () => false), signOut: vi.fn(async () => {}),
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
    await userEvent.click(screen.getByRole('button', { name: /^Sign in$/ }))
    expect(a.emailSignIn).toHaveBeenCalledWith('me@example.com', 'secret123')
  })

  it('only signs in: no create account, no password reset', () => {
    render(<LoginPage />)
    expect(screen.queryByRole('button', { name: /Create|Forgot|reset/i })).not.toBeInTheDocument()
    expect(screen.queryByText(/Create|Forgot/i)).not.toBeInTheDocument()
    expect(screen.getAllByRole('button').map((b) => b.textContent?.trim())).toEqual(['Continue with Google', 'Sign in'])
    expect(screen.getByText(/never e-mails, texts or calls you/)).toBeInTheDocument()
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
