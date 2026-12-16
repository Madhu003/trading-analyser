import { useEffect, useState } from 'react'
import { LuChevronRight } from 'react-icons/lu'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Separator } from '@/components/ui/separator'
import { SidebarInset, SidebarProvider, SidebarTrigger } from '@/components/ui/sidebar'
import { toast } from '@/lib/toast'
import { useTracker, useTradingState, useUpstoxLogin, useUpstoxStatus } from './api/queries'
import { href } from './app/nav'
import AppSidebar from './app/AppSidebar'
import MobileNav from './app/MobileNav'
import OfflineBanner from './app/OfflineBanner'
import { parseHash, rememberSystem, type AppPageId, type Route } from './app/nav'
import SystemSwitcher from './app/SystemSwitcher'
import type { ComponentType } from 'react'
import type { UpstoxStatus } from './types/api'
import ErrorBoundary from './components/ErrorBoundary'
import UpstoxConnect, { useUpstoxRedirectResult } from './components/UpstoxConnect'
import MudrexConnect from './components/MudrexConnect'
import { useLiveUpdates, useTradeAlerts } from './hooks/use-trade-alerts'
import BooksPage from './pages/BooksPage'
import ReportsPage from './pages/ReportsPage'
import ManualTradePage from './pages/ManualTradePage'
import HelpPage from './pages/HelpPage'
import HoldingsPage from './pages/HoldingsPage'
import HomePage from './pages/HomePage'
import OrdersPage from './pages/OrdersPage'
import SettingsPage from './pages/SettingsPage'
import WealthPage from './pages/WealthPage'
import { BreakoutProvider } from './strategies/breakout/BreakoutContext'

const APP_COMPONENTS: Record<AppPageId, ComponentType<{ params?: Record<string, string> }>> = { home: HomePage, wealth: WealthPage, orders: OrdersPage, holdings: HoldingsPage, books: BooksPage, reports: ReportsPage, manual: ManualTradePage, settings: SettingsPage, help: HelpPage }

function useRoute() {
  const [route, setRoute] = useState(() => parseHash())
  useEffect(() => {
    const onHash = () => {
      const r = parseHash()
      if (r.strategy) rememberSystem(r.strategy.id)
      setRoute(r)
      window.scrollTo({ top: 0 })
    }
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])
  return route
}

/** Opened from the morning notification (?action=connect-upstox): go straight to the Upstox login. */
function useConnectUpstoxAction(upstox: UpstoxStatus | undefined) {
  const login = useUpstoxLogin()
  const [wanted, setWanted] = useState(() => new URLSearchParams(window.location.search).get('action') === 'connect-upstox')
  useEffect(() => {
    if (!wanted || !upstox) return
    setWanted(false)
    window.history.replaceState(null, '', window.location.pathname + window.location.hash)
    if (upstox.connected) toast.info('Upstox is already connected for today')
    else login.mutate()
  }, [wanted, upstox]) // eslint-disable-line react-hooks/exhaustive-deps
}

function Title({ route }: { route: Route }) {
  if (!route.strategy) return <h1 className="truncate text-base font-semibold">{route.label}</h1>
  return (
    <div className="flex min-w-0 items-center gap-1">
      <SystemSwitcher current={route.strategy} page={route.page?.id} compact className="shrink-0" />
      <LuChevronRight className="size-3.5 shrink-0 text-muted-foreground" />
      <h1 className="truncate text-base font-semibold">{route.label}</h1>
    </div>
  )
}

function Shell() {
  const route = useRoute()
  const upstoxQ = useUpstoxStatus()
  const upstox = upstoxQ.data
  const active = useTracker().data?.counts.active || 0
  const paper = useTradingState().data?.mode === 'paper'
  useUpstoxRedirectResult()
  useConnectUpstoxAction(upstox)
  useTradeAlerts()                 // toasts for fills, stop-loss hits, failures (Upstox + Mudrex)
  useLiveUpdates()                 // Upstox WebSocket push: instant order / position refresh

  const Page = route.page ? route.page.component : APP_COMPONENTS[route.key as AppPageId]
  const Action = route.strategy?.headerAction

  return (
    <SidebarProvider>
      <AppSidebar route={route} activeOrders={active} />
      <SidebarInset className="min-w-0">
        <header className="sticky top-0 z-20 border-b bg-background/85 backdrop-blur">
          <OfflineBanner />
          {paper && (
            <a href={href('settings')} className="flex items-center justify-center gap-2 bg-warning/20 px-3 py-1 text-xs font-medium text-warning">
              PAPER TRADING — orders use virtual money and are never sent to Upstox · change in Settings
            </a>
          )}
          <div className="flex h-14 items-center gap-2 px-3 sm:px-4">
            <SidebarTrigger className="-ml-1 hidden md:inline-flex" />
            <Separator orientation="vertical" className="mr-1 hidden data-[orientation=vertical]:h-4 md:block" />
            <Title route={route} />
            <div className="ml-auto flex shrink-0 items-center gap-1.5 sm:gap-2">
              <UpstoxConnect status={upstox} />
              <MudrexConnect />
              {Action && <Action />}
            </div>
          </div>
        </header>

        <main className="flex min-w-0 flex-1 flex-col gap-4 p-3 pb-[calc(4.5rem+env(safe-area-inset-bottom))] sm:p-4 md:p-6 md:pb-6">
          {upstoxQ.error && (
            <Alert variant="destructive"><AlertTitle>Backend not reachable</AlertTitle><AlertDescription>{upstoxQ.error.message}</AlertDescription></Alert>
          )}
          {upstox?.error && route.key !== 'home' && (
            <Alert><AlertTitle>Upstox</AlertTitle><AlertDescription>{upstox.error}</AlertDescription></Alert>
          )}
          <ErrorBoundary name={route.key} resetKey={route.key + (route.params.tab || '')}>
            <Page key={route.key + (route.params.tab || '')} params={route.params} />
          </ErrorBoundary>
        </main>
      </SidebarInset>
      <MobileNav route={route} activeOrders={active} />
    </SidebarProvider>
  )
}

export default function App() {
  return <BreakoutProvider><Shell /></BreakoutProvider>
}
