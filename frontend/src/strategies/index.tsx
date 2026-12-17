/**
 * The trading systems. Every system has the SAME menu (page slots), so switching system keeps you on the
 * same kind of page:
 *
 *   Dashboard   everything live in one place: the automation (Autopilot / weekly plan / bot), open and closed
 *               positions, today's signals and the activity log. Orders by hand live on the separate Manual trade page
 *   Backtest    how the rules did on past data
 *   Rules       how it works + its settings
 *
 * Adding a system = one more entry here with a component for each slot it supports (+ its Home summary).
 */
import type { ComponentType } from 'react'
import type { IconType } from 'react-icons'
import { Horizon, StrategyId } from '@/constants'
import { LuActivity, LuBitcoin, LuChartSpline, LuGlobe, LuLayoutDashboard, LuPiggyBank, LuSlidersHorizontal, LuTrendingUp } from 'react-icons/lu'
import { CryptoBacktestPage, CryptoRulesPage, CryptoTodayPage } from '../pages/CryptoPages'
import { DcaBacktest, DcaDashboard, DcaRules } from '../pages/DcaPages'
import { UsBacktestPage, UsDashboard, UsRulesPage } from '../pages/UsPages'
import EmaBacktestPage from '../pages/EmaBacktestPage'
import EmaRulesPage from '../pages/EmaRulesPage'
import { Backtest, Dashboard as BreakoutDashboard, RunButton, StrategySettings } from './breakout/pages'
import EmaDashboard from './ema/Dashboard'

export type PageSlot = 'dashboard' | 'backtest' | 'rules'
type PageComponent = ComponentType<{ params?: Record<string, string> }>

/** The page slots, in menu order. Labels and icons are the same for every system. */
export const PAGE_SLOTS: Record<PageSlot, { label: string; icon: IconType; hint: string }> = {
  dashboard: { label: 'Dashboard', icon: LuLayoutDashboard, hint: 'automation, positions, signals and activity' },
  backtest: { label: 'Backtest', icon: LuChartSpline, hint: 'the rules on past data' },
  rules: { label: 'Rules & settings', icon: LuSlidersHorizontal, hint: 'how it works and its settings' },
}
export const SLOT_ORDER: PageSlot[] = ['dashboard', 'backtest', 'rules']

export interface StrategyPage {
  id: PageSlot
  label: string
  icon: IconType
  hint: string
  component: PageComponent
}

/** A trading system: its pages (same slots for all), Home card, colour and tag. */
export interface Strategy {
  id: StrategyId
  name: string
  /** short tag on orders / books, e.g. "52W" */
  short: string
  icon: IconType
  /** intraday systems can run on Autopilot; positional ones hold for days / weeks */
  horizon: Horizon
  /** Tailwind classes for its StrategyBadge */
  badge: string
  blurb: string
  /** what it trades, in a few words (shown under the switcher) */
  trades: string
  /** button in the header while one of its pages is open */
  headerAction?: ComponentType
  pages: StrategyPage[]
  /** old page ids -> new ones (links from before the menus were unified) */
  aliases?: Record<string, string>
}

function pages(map: Partial<Record<PageSlot, PageComponent>>): StrategyPage[] {
  return SLOT_ORDER.filter((slot) => map[slot]).map((slot) => ({ id: slot, ...PAGE_SLOTS[slot], component: map[slot] as PageComponent }))
}

export const STRATEGIES: Strategy[] = [
  {
    id: StrategyId.Breakout52w,
    name: '52-week breakout',
    short: '52W',
    icon: LuTrendingUp,
    horizon: Horizon.Positional,
    badge: 'border-sky-500/40 bg-sky-500/10 text-sky-600 dark:text-sky-400',
    blurb: 'NIFTY 100 stocks at a new 52-week high, bought with a GTT stop-loss and target and held for weeks.',
    trades: 'NIFTY 100 shares · delivery',
    headerAction: RunButton,
    pages: pages({ dashboard: BreakoutDashboard, backtest: Backtest, rules: StrategySettings }),
    aliases: { overview: 'dashboard', signals: 'dashboard?tab=candidates', settings: 'rules' },
  },
  {
    id: StrategyId.Ema,
    name: '9/21 EMA crossover',
    short: 'EMA',
    icon: LuActivity,
    horizon: Horizon.Intraday,
    badge: 'border-amber-500/40 bg-amber-500/10 text-amber-600 dark:text-amber-400',
    blurb: 'Intraday trend signal: fast EMA crossing the slow EMA. Shares of any index stock, or index options.',
    trades: 'shares of any NSE index · NIFTY / Bank options',
    pages: pages({ dashboard: EmaDashboard, backtest: EmaBacktestPage, rules: EmaRulesPage }),
    aliases: { signal: 'dashboard' },
  },
  {
    id: StrategyId.Crypto,
    name: 'Crypto trend bot (Mudrex)',
    short: 'CRYPTO',
    icon: LuBitcoin,
    horizon: Horizon.Always,
    badge: 'border-violet-500/40 bg-violet-500/10 text-violet-600 dark:text-violet-400',
    blurb: '24/7 bot on Mudrex futures. Pick Donchian breakout, Supertrend, time-series momentum or 9/21 EMA; every trade has an exchange stop-loss and the daily kill-switch. Dry run by default.',
    trades: 'Donchian · Supertrend · Momentum · EMA · BTC / ETH futures',
    pages: pages({ dashboard: CryptoTodayPage, backtest: CryptoBacktestPage, rules: CryptoRulesPage }),
  },
  {
    id: StrategyId.CryptoDca,
    name: 'Crypto DCA (buy weekly)',
    short: 'DCA',
    icon: LuPiggyBank,
    horizon: Horizon.Always,
    badge: 'border-emerald-500/40 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400',
    blurb: 'The lowest-risk plan: the same ₹ amount of BTC / ETH every week, whatever the price, tracked at live prices.',
    trades: 'BTC / ETH · fixed ₹ on a schedule · no leverage',
    pages: pages({ dashboard: DcaDashboard, backtest: DcaBacktest, rules: DcaRules }),
  },
  {
    id: StrategyId.Us,
    name: 'US stocks (Upstox)',
    short: 'US',
    icon: LuGlobe,
    horizon: Horizon.Positional,
    badge: 'border-indigo-500/40 bg-indigo-500/10 text-indigo-600 dark:text-indigo-400',
    blurb: 'Four long-only US stock systems on Upstox: 52-week breakout, dual momentum, opening range and RSI(2). Paper money by default.',
    trades: 'US stocks and ETFs · long only · no leverage · paper by default',
    pages: pages({ dashboard: UsDashboard, backtest: UsBacktestPage, rules: UsRulesPage }),
  },
]

export const strategyById = (id: string | null | undefined): Strategy | undefined => STRATEGIES.find((s) => s.id === id)
export const strategyName = (id: string | null | undefined): string => strategyById(id)?.name || (id === 'other' || !id ? 'Other' : id)
export const HORIZON_LABEL: Record<Horizon, string> = { intraday: 'Intraday', positional: 'Positional', '24x7': '24/7 futures' }
