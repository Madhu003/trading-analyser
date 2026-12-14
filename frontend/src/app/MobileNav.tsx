import { LuFileChartColumn, LuHouse, LuLayers, LuListChecks, LuSettings, LuWallet } from 'react-icons/lu'
import { useSidebar } from '@/components/ui/sidebar'
import { cn } from '@/lib/utils'
import { href, type Route } from './nav'

/** Phone-style tab bar (hidden from md up). "Systems" opens the menu with every system's pages. */
export default function MobileNav({ route, activeOrders }: { route: Route; activeOrders: number }) {
  const { setOpenMobile } = useSidebar()
  const items = [
    { id: 'home', label: 'Home', icon: LuHouse, to: href('home'), active: route.key === 'home' },
    { id: 'systems', label: 'System', icon: LuLayers, onClick: () => setOpenMobile(true), active: !!route.strategy },
    { id: 'wealth', label: 'Wealth', icon: LuWallet, to: href('wealth'), active: route.key === 'wealth' },
    { id: 'orders', label: 'Orders', icon: LuListChecks, to: href('orders'), active: route.key === 'orders', badge: activeOrders },
    { id: 'reports', label: 'Reports', icon: LuFileChartColumn, to: href('reports'), active: route.key === 'reports' || route.key === 'books' },
    { id: 'settings', label: 'Settings', icon: LuSettings, to: href('settings'), active: route.key === 'settings' },
  ]
  return (
    <nav className="fixed inset-x-0 bottom-0 z-30 border-t bg-background/95 pb-[env(safe-area-inset-bottom)] backdrop-blur md:hidden"
      aria-label="Main">
      <ul className="grid grid-cols-6">
        {items.map(({ id, label, icon: Icon, to, onClick, active, badge }) => {
          const body = (
            <>
              <span className="relative">
                <Icon className="size-5" />
                {badge ? <span className="absolute -right-2.5 -top-1.5 min-w-4 rounded-full bg-primary px-1 text-center text-[10px] leading-4 text-primary-foreground">{badge}</span> : null}
              </span>
              <span className="text-[11px]">{label}</span>
            </>
          )
          const cls = cn('flex h-14 w-full flex-col items-center justify-center gap-0.5 text-muted-foreground transition-colors',
            active && 'text-foreground')
          return (
            <li key={id}>
              {to ? <a href={to} className={cls} aria-current={active ? 'page' : undefined}>{body}</a>
                : <button type="button" onClick={onClick} className={cls}>{body}</button>}
            </li>
          )
        })}
      </ul>
    </nav>
  )
}
