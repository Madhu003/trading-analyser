import { LuLoaderCircle } from 'react-icons/lu'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { firebaseConfigured } from '@/lib/firebase'
import { useAuth } from './AuthProvider'
import LoginPage, { AuthShell } from './LoginPage'

/** Shows the app only to a user signed in with Google; otherwise the sign-in screen. */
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
  // a session from an older e-mail/password login is not accepted any more
  const google = a.user?.providerData?.some((p) => p.providerId === 'google.com')
  if (!a.user || !google) return <LoginPage />
  return children
}
