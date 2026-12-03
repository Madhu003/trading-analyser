import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { ThemeProvider } from 'next-themes'
import { QueryClientProvider } from '@tanstack/react-query'
import { queryClient } from './api/queries'
import { TooltipProvider } from '@/components/ui/tooltip'
import { Toaster } from '@/components/ui/sonner'
import { useIsMobile } from '@/hooks/use-mobile'
import './index.css'
import App from './App.jsx'
import { AuthProvider } from './auth/AuthProvider'
import AuthGate from './auth/AuthGate'
import { registerPWA } from './pwa'

registerPWA()

function Toasts() {
  const mobile = useIsMobile()
  return <Toaster richColors position={mobile ? 'top-center' : 'top-right'} />
}

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
    <ThemeProvider attribute="class" defaultTheme="dark" enableSystem={false} disableTransitionOnChange>
      <TooltipProvider delayDuration={150}>
        <AuthProvider>
          <AuthGate><App /></AuthGate>
        </AuthProvider>
        <Toasts />
      </TooltipProvider>
    </ThemeProvider>
    </QueryClientProvider>
  </StrictMode>,
)
