import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import {
  createUserWithEmailAndPassword, onIdTokenChanged, sendEmailVerification, sendPasswordResetEmail,
  signInWithEmailAndPassword, signInWithPopup, signOut as fbSignOut,
} from 'firebase/auth'
import { auth, googleProvider } from '@/lib/firebase'
import { queryClient } from '../api/queries'

const AuthContext = createContext(null)

/** Firebase error code -> readable message */
export function authMessage(e) {
  const code = e?.code || ''
  return {
    'auth/invalid-credential': 'Wrong e-mail or password.',
    'auth/invalid-email': 'That e-mail address isn’t valid.',
    'auth/user-disabled': 'This account is disabled.',
    'auth/email-already-in-use': 'An account with this e-mail already exists — sign in instead.',
    'auth/weak-password': 'Use at least 6 characters for the password.',
    'auth/too-many-requests': 'Too many attempts. Wait a minute and try again.',
    'auth/popup-closed-by-user': 'Google sign-in was closed before it finished.',
    'auth/popup-blocked': 'The browser blocked the Google pop-up — allow pop-ups for this site.',
    'auth/operation-not-allowed': 'This sign-in method isn’t enabled in the Firebase console yet.',
    'auth/unauthorized-domain': 'This domain isn’t authorised in Firebase (Authentication → Settings → Authorised domains).',
    'auth/network-request-failed': 'Network error — check your connection.',
  }[code] || e?.message || 'Something went wrong'
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(undefined)        // undefined = still checking
  const [denied, setDenied] = useState(null)         // backend refused this account (message)

  useEffect(() => (auth ? onIdTokenChanged(auth, (u) => setUser(u)) : setUser(null)), [])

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

  const value = useMemo(() => ({
    user,
    loading: user === undefined,
    denied,
    clearDenied: () => setDenied(null),
    signIn: (email, password) => { setDenied(null); return signInWithEmailAndPassword(auth, email, password) },
    signUp: async (email, password) => {
      setDenied(null)
      const cred = await createUserWithEmailAndPassword(auth, email, password)
      await sendEmailVerification(cred.user)
      return cred
    },
    google: () => { setDenied(null); return signInWithPopup(auth, googleProvider) },
    resetPassword: (email) => sendPasswordResetEmail(auth, email),
    resendVerification: () => sendEmailVerification(auth.currentUser),
    reload: async () => { await auth.currentUser?.reload(); await auth.currentUser?.getIdToken(true); setUser(auth.currentUser ? { ...auth.currentUser } : null) },
    signOut,
  }), [user, denied, signOut])

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export const useAuth = () => useContext(AuthContext)

