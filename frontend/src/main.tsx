import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { ThemeProvider } from 'next-themes'
import { QueryClientProvider } from '@tanstack/react-query'
import { queryClient } from './api/queries'
import { TooltipProvider } from '@/components/ui/tooltip'
import { Toasts } from '@/lib/toast'
import './index.css'
import App from './App.jsx'
import { AuthProvider } from './auth/AuthProvider'
import AuthGate from './auth/AuthGate'
import AppLock from './auth/AppLock'
import { registerPWA } from './pwa'
import ErrorBoundary from './components/ErrorBoundary'

registerPWA()

createRoot(document.getElementById('root') as HTMLElement).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
    <ThemeProvider attribute="class" defaultTheme="dark" enableSystem={false} disableTransitionOnChange>
      <TooltipProvider delayDuration={150}>
        <AuthProvider>
          <ErrorBoundary name="app" fullScreen><AuthGate><AppLock><App /></AppLock></AuthGate></ErrorBoundary>
        </AuthProvider>
        <Toasts />
      </TooltipProvider>
    </ThemeProvider>
    </QueryClientProvider>
  </StrictMode>,
)
