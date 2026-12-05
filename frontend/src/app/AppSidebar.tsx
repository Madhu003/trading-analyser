import { useEffect, useState } from 'react'
import { Collapsible } from 'radix-ui'
import { useTheme } from 'next-themes'
import { LuChartCandlestick, LuChevronRight, LuLogOut, LuMoon, LuSun } from 'react-icons/lu'
import {
  Sidebar, SidebarContent, SidebarFooter, SidebarGroup, SidebarGroupContent, SidebarGroupLabel, SidebarHeader, SidebarMenu,
  SidebarMenuBadge, SidebarMenuButton, SidebarMenuItem, SidebarMenuSub, SidebarMenuSubButton, SidebarMenuSubItem, SidebarRail,
  useSidebar,
} from '@/components/ui/sidebar'
import { useAuth } from '../auth/AuthProvider'
import InstallAppButton from '../components/InstallAppButton'
import { STRATEGIES } from '../strategies'
import { APP_PAGES, href, systemHref, type AppPageId, type Route } from './nav'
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

/** One trading system: a folder that opens to its pages. */
function SystemMenu({ s, route, onNavigate }: { s: Strategy; route: Route; onNavigate: () => void }) {
  const active = route.strategy?.id === s.id
  const [open, setOpen] = useState(active)
  const { state, isMobile } = useSidebar()
  useEffect(() => { if (active) setOpen(true) }, [active])
  const Icon = s.icon
  if (state === 'collapsed' && !isMobile) {   // icon-only sidebar: the icon opens the system's first page
    return (
      <SidebarMenuItem>
        <SidebarMenuButton asChild tooltip={s.name} isActive={active}>
          <a href={systemHref(s.id, s.pages[0].id)}><Icon /><span>{s.name}</span></a>
        </SidebarMenuButton>
      </SidebarMenuItem>
    )
  }
  return (
    <Collapsible.Root open={open} onOpenChange={setOpen} asChild>
      <SidebarMenuItem className="group/collapsible">
        <Collapsible.Trigger asChild>
          <SidebarMenuButton tooltip={s.name} isActive={active && !open}>
            <Icon /><span className="truncate">{s.name}</span>
            <LuChevronRight className="ml-auto transition-transform duration-200 group-data-[state=open]/collapsible:rotate-90" />
          </SidebarMenuButton>
        </Collapsible.Trigger>
        <Collapsible.Content>
          <SidebarMenuSub>
            {s.pages.map((p) => (
              <SidebarMenuSubItem key={p.id}>
                <SidebarMenuSubButton asChild isActive={active && route.page?.id === p.id}>
                  <a href={systemHref(s.id, p.id)} onClick={onNavigate}><span>{p.label}</span></a>
                </SidebarMenuSubButton>
              </SidebarMenuSubItem>
            ))}
          </SidebarMenuSub>
        </Collapsible.Content>
      </SidebarMenuItem>
    </Collapsible.Root>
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
  const { isMobile, setOpenMobile } = useSidebar()
  const close = () => { if (isMobile) setOpenMobile(false) }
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
            <SidebarMenu><Link to={href('home')} page="home" active={is('home')} onNavigate={close} /></SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>

        <SidebarGroup>
          <SidebarGroupLabel>Systems</SidebarGroupLabel>
          <SidebarGroupContent>
            <SidebarMenu>
              {STRATEGIES.map((s) => <SystemMenu key={s.id} s={s} route={route} onNavigate={close} />)}
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>

        <SidebarGroup>
          <SidebarGroupLabel>Trading</SidebarGroupLabel>
          <SidebarGroupContent>
            <SidebarMenu>
              <Link to={href('orders')} page="orders" active={is('orders')} badge={activeOrders} onNavigate={close} />
              <Link to={href('holdings')} page="holdings" active={is('holdings')} onNavigate={close} />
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
