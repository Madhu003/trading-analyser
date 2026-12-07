import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import {
  type User, type UserCredential, createUserWithEmailAndPassword, getRedirectResult, onIdTokenChanged, reload, sendEmailVerification,
  sendPasswordResetEmail, signInWithEmailAndPassword, signInWithPopup, signInWithRedirect, signOut as fbSignOut,
} from 'firebase/auth'
import { auth, googleProvider } from '@/lib/firebase'
import { queryClient } from '../api/queries'
import { AUTH_REQUIRED_EVENT, type AuthRequiredDetail } from '../api/client'

export interface AuthState {
  /** undefined while Firebase is still checking, null when signed out */
  user: User | null | undefined
  loading: boolean
  /** the backend refused this account (message) */
  denied: string | null
  redirectError: string | null
  google: () => Promise<UserCredential | void>
  /** e-mail + password */
  emailSignIn: (email: string, password: string) => Promise<UserCredential>
  /** new password account: also sends the verification e-mail (the app opens only after it is clicked) */
  emailSignUp: (email: string, password: string) => Promise<UserCredential>
  resetPassword: (email: string) => Promise<void>
  resendVerification: () => Promise<void>
  /** after clicking the verification link: reload the user and get a token that says "verified" */
  refreshUser: () => Promise<boolean>
  signOut: () => Promise<void>
}

/** A signed-in user the app accepts: Google, or a password account whose e-mail is verified. */
export function acceptedUser(u: User | null | undefined): 'ok' | 'verify' | 'no' {
  if (!u) return 'no'
  const providers = (u.providerData || []).map((p) => p.providerId)
  if (providers.includes('google.com')) return 'ok'
  if (providers.includes('password')) return u.emailVerified ? 'ok' : 'verify'
  return 'no'
}

const AuthContext = createContext<AuthState | null>(null)

/** Firebase error code -> readable message */
export function authMessage(e: unknown): string {
  const err = e as { code?: string; message?: string } | null
  const code = err?.code || ''
  const messages: Record<string, string> = {
    'auth/user-disabled': 'This account is disabled.',
    'auth/too-many-requests': 'Too many attempts. Wait a minute and try again.',
    'auth/popup-closed-by-user': 'Google sign-in was closed before it finished.',
    'auth/cancelled-popup-request': 'Google sign-in was closed before it finished.',
    'auth/operation-not-allowed': 'Google sign-in isn’t enabled in the Firebase console yet.',
    'auth/unauthorized-domain': 'This domain isn’t authorised in Firebase (Authentication → Settings → Authorised domains).',
    'auth/network-request-failed': 'Network error — check your connection.',
    'auth/invalid-credential': 'Wrong e-mail or password.',
    'auth/wrong-password': 'Wrong e-mail or password.',
    'auth/user-not-found': 'Wrong e-mail or password.',
    'auth/invalid-email': 'That doesn’t look like an e-mail address.',
    'auth/missing-password': 'Enter your password.',
    'auth/weak-password': 'Use a longer password (at least 8 characters).',
    'auth/email-already-in-use': 'There is already an account with this e-mail — sign in, or use “Forgot password”.',
    'auth/missing-email': 'Enter your e-mail first.',
    'auth/web-storage-unsupported': 'This browser blocks the storage sign-in needs — turn off private mode and try again.',
  }
  return messages[code] || err?.message || 'Something went wrong'
}

// Pop-ups fail inside some installed (standalone) apps and in-app browsers: fall back to a full-page redirect.
const USE_REDIRECT = new Set(['auth/popup-blocked', 'auth/operation-not-supported-in-this-environment'])

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null | undefined>(undefined)
  const [denied, setDenied] = useState<string | null>(null)
  const [redirectError, setRedirectError] = useState<string | null>(null)
  const [version, bump] = useState(0)

  useEffect(() => (auth ? onIdTokenChanged(auth, (u) => setUser(u)) : setUser(null)), [])

  // finishes a redirect sign-in (no-op when the page wasn't opened by one)
  useEffect(() => {
    if (auth) getRedirectResult(auth).catch((e) => setRedirectError(authMessage(e)))
  }, [])

  const signOut = useCallback(async () => {
    queryClient.clear()
    if (auth) await fbSignOut(auth)
  }, [])

  // the backend says "sign in again" / "not allowed" -> back to the login page
  useEffect(() => {
    const onRequired = (ev: Event) => {
      const detail = (ev as CustomEvent<AuthRequiredDetail>).detail
      if (detail?.status === 403) setDenied(detail.message || 'This account isn’t allowed')
      signOut()
    }
    window.addEventListener(AUTH_REQUIRED_EVENT, onRequired)
    return () => window.removeEventListener(AUTH_REQUIRED_EVENT, onRequired)
  }, [signOut])

  const google = useCallback(async () => {
    setDenied(null); setRedirectError(null)
    if (!auth) throw new Error('Sign-in isn’t configured')
    try {
      return await signInWithPopup(auth, googleProvider)
    } catch (e) {
      if (USE_REDIRECT.has((e as { code?: string })?.code || '')) return signInWithRedirect(auth, googleProvider)
      throw e
    }
  }, [])

  const emailSignIn = useCallback(async (email: string, password: string) => {
    setDenied(null)
    if (!auth) throw new Error('Sign-in isn’t configured')
    return signInWithEmailAndPassword(auth, email.trim(), password)
  }, [])

  const emailSignUp = useCallback(async (email: string, password: string) => {
    setDenied(null)
    if (!auth) throw new Error('Sign-in isn’t configured')
    if (password.length < 8) throw Object.assign(new Error('weak'), { code: 'auth/weak-password' })
    const cred = await createUserWithEmailAndPassword(auth, email.trim(), password)
    await sendEmailVerification(cred.user)
    return cred
  }, [])

  const resetPassword = useCallback(async (email: string) => {
    if (!auth) throw new Error('Sign-in isn’t configured')
    if (!email.trim()) throw Object.assign(new Error('missing'), { code: 'auth/missing-email' })
    await sendPasswordResetEmail(auth, email.trim())
  }, [])

  const resendVerification = useCallback(async () => {
    if (auth?.currentUser) await sendEmailVerification(auth.currentUser)
  }, [])

  const refreshUser = useCallback(async () => {
    const u = auth?.currentUser
    if (!u) return false
    await reload(u)
    await u.getIdToken(true)          // the new token carries email_verified = true
    bump((n) => n + 1)                // same user object, now verified: re-render everything that reads it
    return u.emailVerified
  }, [])

  const value = useMemo<AuthState>(() => ({
    user,
    loading: user === undefined,
    denied,
    redirectError,
    google,
    emailSignIn,
    emailSignUp,
    resetPassword,
    resendVerification,
    refreshUser,
    signOut,
  }), [user, version, denied, redirectError, google, emailSignIn, emailSignUp, resetPassword, resendVerification, refreshUser, signOut])

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

/** The sign-in state (must be inside <AuthProvider>). */
export function useAuth(): AuthState {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside <AuthProvider>')
  return ctx
}
