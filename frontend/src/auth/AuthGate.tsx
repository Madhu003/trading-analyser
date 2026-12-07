import { LuLoaderCircle } from 'react-icons/lu'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { firebaseConfigured } from '@/lib/firebase'
import { acceptedUser, useAuth } from './AuthProvider'
import LoginPage, { AuthShell, VerifyEmailPage } from './LoginPage'

/** Shows the app only to a user signed in with Google or a verified e-mail + password; otherwise the sign-in screen. */
import type { ReactNode } from 'react'

export default function AuthGate({ children }: { children: ReactNode }) {
  const a = useAuth()
  if (!firebaseConfigured) {
    return (
      <AuthShell>
        <Alert variant="destructive"><AlertTitle>Sign-in isn’t configured</AlertTitle>
          <AlertDescription>Copy <code>frontend/.env.example</code> to <code>frontend/.env.local</code>, fill in the Firebase web config and restart the dev server.</AlertDescription>
        </Alert>
      </AuthShell>
    )
  }
  if (a.loading) {
    return <div className="flex min-h-svh items-center justify-center text-muted-foreground"><LuLoaderCircle className="size-6 animate-spin" /></div>
  }
  const state = acceptedUser(a.user)
  if (state === 'verify') return <VerifyEmailPage />
  if (state !== 'ok') return <LoginPage />
  return children
}
