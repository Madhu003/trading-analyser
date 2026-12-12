/**
 * The trading systems. Every system has the SAME menu (page slots), so switching system keeps you on the
 * same kind of page:
 *
 *   Today       what the system says now + placing orders by hand (always confirmed)
 *   Autopilot   intraday systems only: a day plan that trades by itself inside your budget and limits
 *   Positions   what this system holds now and what it closed
 *   Backtest    how the rules did on past data
 *   Rules       how it works + its settings
 *
 * Adding a system = one more entry here with a component for each slot it supports (+ its Home summary).
 */
import type { ComponentType } from 'react'
import type { IconType } from 'react-icons'
import { Horizon, StrategyId } from '@/constants'
import { LuActivity, LuBitcoin, LuBot, LuChartSpline, LuPackage, LuRadar, LuSlidersHorizontal, LuTrendingUp } from 'react-icons/lu'
import AutoPilotPage from '../pages/AutoPilotPage'
import WeeklyPlanPage from '../pages/WeeklyPlanPage'
import { CryptoBacktestPage, CryptoPositionsPage, CryptoRulesPage, CryptoTodayPage } from '../pages/CryptoPages'
import EmaBacktestPage from '../pages/EmaBacktestPage'
import EmaPositionsPage from '../pages/EmaPositionsPage'
import EmaRulesPage from '../pages/EmaRulesPage'
import EmaSignalPage from '../pages/EmaSignalPage'
import { Backtest, Positions, RunButton, StrategySettings, Today } from './breakout/pages'

export type PageSlot = 'today' | 'autopilot' | 'positions' | 'backtest' | 'rules'
type PageComponent = ComponentType<{ params?: Record<string, string> }>

/** The page slots, in menu order. Labels and icons are the same for every system. */
export const PAGE_SLOTS: Record<PageSlot, { label: string; icon: IconType; hint: string }> = {
  today: { label: 'Today', icon: LuRadar, hint: 'signals now, and orders by hand' },
  autopilot: { label: 'Autopilot', icon: LuBot, hint: 'a plan that trades by itself (paper or real money)' },
  positions: { label: 'Positions', icon: LuPackage, hint: 'open and closed trades' },
  backtest: { label: 'Backtest', icon: LuChartSpline, hint: 'the rules on past data' },
  rules: { label: 'Rules & settings', icon: LuSlidersHorizontal, hint: 'how it works and its settings' },
}
export const SLOT_ORDER: PageSlot[] = ['today', 'autopilot', 'positions', 'backtest', 'rules']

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
    pages: pages({ today: Today, autopilot: WeeklyPlanPage, positions: Positions, backtest: Backtest, rules: StrategySettings }),
    aliases: { overview: 'today', signals: 'today?tab=candidates', settings: 'rules' },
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
    pages: pages({ today: EmaSignalPage, autopilot: AutoPilotPage, positions: EmaPositionsPage, backtest: EmaBacktestPage, rules: EmaRulesPage }),
    aliases: { signal: 'today' },
  },
  {
    id: StrategyId.Crypto,
    name: 'Crypto 9/21 EMA (Mudrex)',
    short: 'CRYPTO',
    icon: LuBitcoin,
    horizon: Horizon.Always,
    badge: 'border-violet-500/40 bg-violet-500/10 text-violet-600 dark:text-violet-400',
    blurb: '24/7 bot on Mudrex futures: 9/21 EMA crossover with a 200 EMA trend filter and an exchange stop-loss. Dry run by default.',
    trades: 'BTC / ETH USDT futures · long & short',
    pages: pages({ today: CryptoTodayPage, positions: CryptoPositionsPage, backtest: CryptoBacktestPage, rules: CryptoRulesPage }),
  },
]

export const strategyById = (id: string | null | undefined): Strategy | undefined => STRATEGIES.find((s) => s.id === id)
export const strategyName = (id: string | null | undefined): string => strategyById(id)?.name || (id === 'other' || !id ? 'Other' : id)
export const HORIZON_LABEL: Record<Horizon, string> = { intraday: 'Intraday', positional: 'Positional', '24x7': '24/7 futures' }
