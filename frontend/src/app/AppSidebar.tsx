import { useTheme } from 'next-themes'
import { LuChartCandlestick, LuLogOut, LuMoon, LuSun } from 'react-icons/lu'
import {
  Sidebar, SidebarContent, SidebarFooter, SidebarGroup, SidebarGroupContent, SidebarGroupLabel, SidebarHeader, SidebarMenu,
  SidebarMenuBadge, SidebarMenuButton, SidebarMenuItem, SidebarRail,
  useSidebar,
} from '@/components/ui/sidebar'
import { useAuth } from '../auth/AuthProvider'
import InstallAppButton from '../components/InstallAppButton'
import { STRATEGIES } from '../strategies'
import { APP_PAGES, href, lastSystem, rememberSystem, systemHref, type AppPageId, type Route } from './nav'
import SystemSwitcher from './SystemSwitcher'
import type { Strategy } from '../strategies'

interface LinkProps { to: string; page: AppPageId; active: boolean; badge?: number; onNavigate: () => void }

function Link({ to, page, active, badge, onNavigate }: LinkProps) {
  const { icon: Icon, label } = APP_PAGES[page]
  return (
    <SidebarMenuItem>
      <SidebarMenuButton asChild isActive={active} tooltip={label}>
        <a href={to} onClick={onNavigate}><Icon /><span>{label}</span></a>
      </SidebarMenuButton>
      {badge ? <SidebarMenuBadge>{badge}</SidebarMenuBadge> : null}
    </SidebarMenuItem>
  )
}

/** The current system's pages: the same menu for every system. */
function SystemPages({ s, route, onNavigate }: { s: Strategy; route: Route; onNavigate: () => void }) {
  const here = route.strategy?.id === s.id
  return (
    <>
      {s.pages.map((p) => {
        const Icon = p.icon
        return (
          <SidebarMenuItem key={p.id}>
            <SidebarMenuButton asChild isActive={here && route.page?.id === p.id} tooltip={`${s.short} · ${p.label}`}>
              <a href={systemHref(s.id, p.id)} onClick={() => { rememberSystem(s.id); onNavigate() }}><Icon /><span>{p.label}</span></a>
            </SidebarMenuButton>
          </SidebarMenuItem>
        )
      })}
    </>
  )
}

function ThemeToggle() {
  const { resolvedTheme, setTheme } = useTheme()
  const dark = resolvedTheme !== 'light'
  return (
    <SidebarMenuButton onClick={() => setTheme(dark ? 'light' : 'dark')} tooltip={dark ? 'Light mode' : 'Dark mode'}>
      {dark ? <LuSun /> : <LuMoon />}<span>{dark ? 'Light mode' : 'Dark mode'}</span>
    </SidebarMenuButton>
  )
}

export default function AppSidebar({ route, activeOrders }: { route: Route; activeOrders: number }) {
  const { user, signOut } = useAuth()
  const { isMobile, setOpenMobile, state } = useSidebar()
  const close = () => { if (isMobile) setOpenMobile(false) }
  const system = route.strategy || lastSystem()
  const is = (k: string) => route.key === k

  return (
    <Sidebar collapsible="icon">
      <SidebarHeader>
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton size="lg" asChild>
              <a href={href('home')} onClick={close}>
                <div className="flex aspect-square size-8 items-center justify-center rounded-lg bg-primary text-primary-foreground">
                  <LuChartCandlestick className="size-4" />
                </div>
                <div className="grid flex-1 text-left leading-tight">
                  <span className="truncate font-semibold">Trading desk</span>
                  <span className="truncate text-xs text-muted-foreground">{STRATEGIES.length} systems · Upstox</span>
                </div>
              </a>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarHeader>

      <SidebarContent>
        <SidebarGroup>
          <SidebarGroupContent>
            <SidebarMenu>
              <Link to={href('home')} page="home" active={is('home')} onNavigate={close} />
              <Link to={href('wealth')} page="wealth" active={is('wealth')} onNavigate={close} />
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>

        <SidebarGroup>
          <SidebarGroupLabel>System</SidebarGroupLabel>
          <SidebarGroupContent className="space-y-1">
            {state === 'collapsed' && !isMobile ? null
              : <SystemSwitcher current={system} page={route.page?.id} onNavigate={close} />}
            <SidebarMenu><SystemPages s={system} route={route} onNavigate={close} /></SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>

        <SidebarGroup>
          <SidebarGroupLabel>Trading</SidebarGroupLabel>
          <SidebarGroupContent>
            <SidebarMenu>
              <Link to={href('manual')} page="manual" active={is('manual')} onNavigate={close} />
              <Link to={href('orders')} page="orders" active={is('orders')} badge={activeOrders} onNavigate={close} />
              <Link to={href('holdings')} page="holdings" active={is('holdings')} onNavigate={close} />
              <Link to={href('reports')} page="reports" active={is('reports')} onNavigate={close} />
              <Link to={href('books')} page="books" active={is('books')} onNavigate={close} />
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>

        <SidebarGroup>
          <SidebarGroupLabel>App</SidebarGroupLabel>
          <SidebarGroupContent>
            <SidebarMenu>
              <Link to={href('settings')} page="settings" active={is('settings')} onNavigate={close} />
              <Link to={href('help')} page="help" active={is('help')} onNavigate={close} />
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>
      </SidebarContent>

      <SidebarFooter className="pb-[max(0.5rem,env(safe-area-inset-bottom))]">
        <SidebarMenu>
          <InstallAppButton />
          <SidebarMenuItem><ThemeToggle /></SidebarMenuItem>
          <SidebarMenuItem>
            <SidebarMenuButton onClick={signOut} tooltip={`Sign out ${user?.email || ''}`}>
              <LuLogOut /><span className="truncate">Sign out <span className="text-muted-foreground">{user?.email}</span></span>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarFooter>
      <SidebarRail />
    </Sidebar>
  )
}
