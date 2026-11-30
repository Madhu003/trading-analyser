import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { ThemeProvider } from 'next-themes'
import { QueryClientProvider } from '@tanstack/react-query'
import { queryClient } from './api/queries'
import { TooltipProvider } from '@/components/ui/tooltip'
import { Toaster } from '@/components/ui/sonner'
import './index.css'
import App from './App.jsx'
import { AuthProvider } from './auth/AuthProvider'
import AuthGate from './auth/AuthGate'

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
    <ThemeProvider attribute="class" defaultTheme="dark" enableSystem={false} disableTransitionOnChange>
      <TooltipProvider delayDuration={150}>
        <AuthProvider>
          <AuthGate><App /></AuthGate>
        </AuthProvider>
        <Toaster richColors position="top-right" />
      </TooltipProvider>
    </ThemeProvider>
    </QueryClientProvider>
  </StrictMode>,
)
