/**
 * Hash routes:  #/home · #/wealth · #/s/<system>/<page>[?tab=..] · #/orders · #/holdings · #/books · #/reports · #/manual · #/settings · #/help
 * Old links (#/scanner, #/dashboard …) still work.
 */
import { LuFileChartColumn, LuHand, LuBookOpenCheck, LuBriefcase, LuCircleHelp, LuHouse, LuListChecks, LuSettings, LuWallet } from 'react-icons/lu'
import type { IconType } from 'react-icons'
import { STRATEGIES, type Strategy, type StrategyPage } from '../strategies'

export type AppPageId = 'home' | 'wealth' | 'orders' | 'holdings' | 'books' | 'reports' | 'manual' | 'settings' | 'help'

export const APP_PAGES: Record<AppPageId, { label: string; icon: IconType }> = {
  home: { label: 'Home', icon: LuHouse },
  wealth: { label: 'Family wealth', icon: LuWallet },
  orders: { label: 'Order tracker', icon: LuListChecks },
  holdings: { label: 'Holdings & positions', icon: LuBriefcase },
  books: { label: 'Books', icon: LuBookOpenCheck },
  reports: { label: 'Reports', icon: LuFileChartColumn },
  manual: { label: 'Manual trade', icon: LuHand },
  settings: { label: 'Settings', icon: LuSettings },
  help: { label: 'Glossary', icon: LuCircleHelp },
}

const LEGACY: Record<string, string> = {
  dashboard: 's/52w/dashboard', scanner: 's/52w/dashboard?tab=candidates', tool: 's/52w/dashboard', portfolio: 's/52w/backtest?tab=trades',
  report: 's/52w/backtest?tab=report', trust: 's/52w/backtest?tab=trust', 'ema-signal': 's/ema/dashboard',
  'ema-backtest': 's/ema/backtest', tally: 'holdings?tab=check',
}

const LAST_SYSTEM = 'last-system'
/** The system you used last (the sidebar shows its menu while you're on Home, Orders …). */
export function lastSystem(): Strategy {
  let id: string | null = null
  try { id = localStorage.getItem(LAST_SYSTEM) } catch { /* private mode */ }
  return STRATEGIES.find((s) => s.id === id) || STRATEGIES[0]
}
export function rememberSystem(id: string): void {
  try { localStorage.setItem(LAST_SYSTEM, id) } catch { /* private mode */ }
}
/** Same page in another system (its Dashboard if it doesn't have that page). */
export function switchHref(to: Strategy, page?: string): string {
  return systemHref(to.id, to.pages.find((p) => p.id === page)?.id || to.pages[0].id)
}

export const href = (path: string): string => `#/${path}`
export const systemHref = (sid: string, pid: string): string => href(`s/${sid}/${pid}`)

/** Where the app is. System pages carry their strategy + page; app pages only a key. */
export interface Route {
  /** "home" | "orders" … or "s/<system>/<page>" — identifies the page */
  key: string
  path: string
  label: string
  strategy?: Strategy
  page?: StrategyPage
  /** ?tab=… etc. */
  params: Record<string, string>
}

/** Current route from the hash. Unknown paths go Home; old links (#/scanner …) are mapped. */
export function parseHash(hash: string = window.location.hash): Route {
  let raw = hash.replace(/^#\/?/, '')
  if (LEGACY[raw.split('?')[0]]) raw = LEGACY[raw.split('?')[0]]
  let [path, query = ''] = raw.split('?')
  let parts = path.split('/').filter(Boolean)
  if (parts[0] === 's' && ['today', 'autopilot', 'positions'].includes(parts[2])) {   // merged into the Dashboard
    parts[2] = 'dashboard'
    path = parts.join('/')
  }
  if (parts[0] === 's') {                 // old page ids of a system (#/s/52w/signals -> dashboard?tab=candidates)
    const alias = STRATEGIES.find((s) => s.id === parts[1])?.aliases?.[parts[2]]
    if (alias) {
      const [aliasPage, aliasQuery = ''] = alias.split('?')
      path = `s/${parts[1]}/${aliasPage}`
      query = [aliasQuery, query].filter(Boolean).join('&')
      parts = path.split('/')
    }
  }
  const params = Object.fromEntries(new URLSearchParams(query))
  if (parts[0] === 's') {
    const strategy = STRATEGIES.find((s) => s.id === parts[1])
    const page = strategy?.pages.find((p) => p.id === parts[2]) || strategy?.pages[0]
    if (strategy && page) return { key: `s/${strategy.id}/${page.id}`, path, label: page.label, strategy, page, params }
  }
  const id: AppPageId = parts[0] in APP_PAGES ? (parts[0] as AppPageId) : 'home'
  return { key: id, path: id, label: APP_PAGES[id].label, params }
}
