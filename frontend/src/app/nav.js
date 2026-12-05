/**
 * Hash routes:  #/home · #/s/<system>/<page>[?tab=..] · #/orders · #/holdings · #/books · #/settings · #/help
 * Old links (#/scanner, #/dashboard …) still work.
 */
import { LuBookOpenCheck, LuBriefcase, LuCircleHelp, LuHouse, LuListChecks, LuSettings } from 'react-icons/lu'
import { STRATEGIES } from '../strategies'

export const APP_PAGES = {
  home: { label: 'Home', icon: LuHouse },
  orders: { label: 'Order tracker', icon: LuListChecks },
  holdings: { label: 'Holdings & positions', icon: LuBriefcase },
  books: { label: 'Books', icon: LuBookOpenCheck },
  settings: { label: 'Settings', icon: LuSettings },
  help: { label: 'Glossary', icon: LuCircleHelp },
}

const LEGACY = {
  dashboard: 's/52w/overview', scanner: 's/52w/signals', tool: 's/52w/positions', portfolio: 's/52w/backtest?tab=trades',
  report: 's/52w/backtest?tab=report', trust: 's/52w/backtest?tab=trust', 'ema-signal': 's/ema/signal',
  'ema-backtest': 's/ema/backtest', tally: 'holdings?tab=check',
}

export const href = (path) => `#/${path}`
export const systemHref = (sid, pid) => href(`s/${sid}/${pid}`)

/** Current route from the hash: { key, path, label, strategy?, page?, params } */
export function parseHash(hash = window.location.hash) {
  let raw = hash.replace(/^#\/?/, '')
  if (LEGACY[raw.split('?')[0]]) raw = LEGACY[raw.split('?')[0]]
  const [path, query = ''] = raw.split('?')
  const params = Object.fromEntries(new URLSearchParams(query))
  const parts = path.split('/').filter(Boolean)
  if (parts[0] === 's') {
    const strategy = STRATEGIES.find((s) => s.id === parts[1])
    const page = strategy?.pages.find((p) => p.id === parts[2]) || strategy?.pages[0]
    if (strategy) return { key: `s/${strategy.id}/${page.id}`, path, label: page.label, strategy, page, params }
  }
  const id = APP_PAGES[parts[0]] ? parts[0] : 'home'
  return { key: id, path: id, label: APP_PAGES[id].label, params }
}
