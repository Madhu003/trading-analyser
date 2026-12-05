import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { type User, type UserCredential, getRedirectResult, onIdTokenChanged, signInWithPopup, signInWithRedirect, signOut as fbSignOut } from 'firebase/auth'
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
  signOut: () => Promise<void>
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

  const value = useMemo<AuthState>(() => ({
    user,
    loading: user === undefined,
    denied,
    redirectError,
    google,
    signOut,
  }), [user, denied, redirectError, google, signOut])

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

/** The sign-in state (must be inside <AuthProvider>). */
export function useAuth(): AuthState {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside <AuthProvider>')
  return ctx
}
