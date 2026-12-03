import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { getRedirectResult, onIdTokenChanged, signInWithPopup, signInWithRedirect, signOut as fbSignOut } from 'firebase/auth'
import { auth, googleProvider } from '@/lib/firebase'
import { queryClient } from '../api/queries'

const AuthContext = createContext(null)

/** Firebase error code -> readable message */
export function authMessage(e) {
  const code = e?.code || ''
  return {
    'auth/user-disabled': 'This account is disabled.',
    'auth/too-many-requests': 'Too many attempts. Wait a minute and try again.',
    'auth/popup-closed-by-user': 'Google sign-in was closed before it finished.',
    'auth/cancelled-popup-request': 'Google sign-in was closed before it finished.',
    'auth/operation-not-allowed': 'Google sign-in isn’t enabled in the Firebase console yet.',
    'auth/unauthorized-domain': 'This domain isn’t authorised in Firebase (Authentication → Settings → Authorised domains).',
    'auth/network-request-failed': 'Network error — check your connection.',
    'auth/web-storage-unsupported': 'This browser blocks the storage sign-in needs — turn off private mode and try again.',
  }[code] || e?.message || 'Something went wrong'
}

// Pop-ups fail inside some installed (standalone) apps and in-app browsers: fall back to a full-page redirect.
const USE_REDIRECT = new Set(['auth/popup-blocked', 'auth/operation-not-supported-in-this-environment'])

export function AuthProvider({ children }) {
  const [user, setUser] = useState(undefined)        // undefined = still checking
  const [denied, setDenied] = useState(null)         // backend refused this account (message)
  const [redirectError, setRedirectError] = useState(null)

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
    const onRequired = (ev) => {
      if (ev.detail?.status === 403) setDenied(ev.detail.message)
      signOut()
    }
    window.addEventListener('auth-required', onRequired)
    return () => window.removeEventListener('auth-required', onRequired)
  }, [signOut])

  const google = useCallback(async () => {
    setDenied(null); setRedirectError(null)
    try {
      return await signInWithPopup(auth, googleProvider)
    } catch (e) {
      if (USE_REDIRECT.has(e?.code)) return signInWithRedirect(auth, googleProvider)
      throw e
    }
  }, [])

  const value = useMemo(() => ({
    user,
    loading: user === undefined,
    denied,
    redirectError,
    google,
    signOut,
  }), [user, denied, redirectError, google, signOut])

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export const useAuth = () => useContext(AuthContext)
