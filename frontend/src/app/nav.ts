/**
 * Hash routes:  #/home · #/s/<system>/<page>[?tab=..] · #/orders · #/holdings · #/books · #/settings · #/help
 * Old links (#/scanner, #/dashboard …) still work.
 */
import { LuBookOpenCheck, LuBriefcase, LuCircleHelp, LuHouse, LuListChecks, LuSettings } from 'react-icons/lu'
import type { IconType } from 'react-icons'
import { STRATEGIES, type Strategy, type StrategyPage } from '../strategies'

export type AppPageId = 'home' | 'orders' | 'holdings' | 'books' | 'settings' | 'help'

export const APP_PAGES: Record<AppPageId, { label: string; icon: IconType }> = {
  home: { label: 'Home', icon: LuHouse },
  orders: { label: 'Order tracker', icon: LuListChecks },
  holdings: { label: 'Holdings & positions', icon: LuBriefcase },
  books: { label: 'Books', icon: LuBookOpenCheck },
  settings: { label: 'Settings', icon: LuSettings },
  help: { label: 'Glossary', icon: LuCircleHelp },
}

const LEGACY: Record<string, string> = {
  dashboard: 's/52w/overview', scanner: 's/52w/signals', tool: 's/52w/positions', portfolio: 's/52w/backtest?tab=trades',
  report: 's/52w/backtest?tab=report', trust: 's/52w/backtest?tab=trust', 'ema-signal': 's/ema/signal',
  'ema-backtest': 's/ema/backtest', tally: 'holdings?tab=check',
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
  const [path, query = ''] = raw.split('?')
  const params = Object.fromEntries(new URLSearchParams(query))
  const parts = path.split('/').filter(Boolean)
  if (parts[0] === 's') {
    const strategy = STRATEGIES.find((s) => s.id === parts[1])
    const page = strategy?.pages.find((p) => p.id === parts[2]) || strategy?.pages[0]
    if (strategy && page) return { key: `s/${strategy.id}/${page.id}`, path, label: page.label, strategy, page, params }
  }
  const id: AppPageId = parts[0] in APP_PAGES ? (parts[0] as AppPageId) : 'home'
  return { key: id, path: id, label: APP_PAGES[id].label, params }
}
