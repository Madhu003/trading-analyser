/**
 * The trading systems. Each one gets its own nested menu, its own card on Home and its own tag on
 * orders and in the books. Adding a third system = one more entry here (+ its pages).
 */
import type { ComponentType } from 'react'
import type { IconType } from 'react-icons'
import { StrategyId } from '@/constants'
import { LuActivity, LuChartCandlestick, LuChartSpline, LuFileChartColumn, LuLayoutDashboard, LuPackage, LuRadar, LuSlidersHorizontal, LuTrendingUp } from 'react-icons/lu'
import EmaBacktestPage from '../pages/EmaBacktestPage'
import EmaSignalPage from '../pages/EmaSignalPage'
import { Backtest, Overview, Positions, RunButton, Signals, StrategySettings } from './breakout/pages'

export interface StrategyPage {
  id: string
  label: string
  icon: IconType
  component: ComponentType<{ params?: Record<string, string> }>
}

/** A trading system: its own nested menu, Home card, colour and pages. */
export interface Strategy {
  id: StrategyId
  name: string
  /** short tag on orders / books, e.g. "52W" */
  short: string
  icon: IconType
  /** Tailwind classes for its StrategyBadge */
  badge: string
  blurb: string
  /** button in the header while one of its pages is open */
  headerAction?: ComponentType
  pages: StrategyPage[]
}

export const STRATEGIES: Strategy[] = [
  {
    id: StrategyId.Breakout52w,
    name: '52-week breakout',
    short: '52W',
    icon: LuTrendingUp,
    badge: 'border-sky-500/40 bg-sky-500/10 text-sky-600 dark:text-sky-400',
    blurb: 'NIFTY 100 stocks at a new 52-week high, bought with a GTT stop-loss and target.',
    headerAction: RunButton,
    pages: [
      { id: 'overview', label: 'Overview', icon: LuLayoutDashboard, component: Overview },
      { id: 'signals', label: 'Buy candidates', icon: LuRadar, component: Signals },
      { id: 'positions', label: 'My positions', icon: LuPackage, component: Positions },
      { id: 'backtest', label: 'Backtest', icon: LuFileChartColumn, component: Backtest },
      { id: 'settings', label: 'Rules & settings', icon: LuSlidersHorizontal, component: StrategySettings },
    ],
  },
  {
    id: StrategyId.Ema,
    name: '9/21 EMA crossover',
    short: 'EMA',
    icon: LuActivity,
    badge: 'border-amber-500/40 bg-amber-500/10 text-amber-600 dark:text-amber-400',
    blurb: 'Trend signal on NIFTY (or any NIFTY 100 stock): fast EMA crossing the slow EMA.',
    pages: [
      { id: 'signal', label: 'Live signal', icon: LuChartCandlestick, component: EmaSignalPage },
      { id: 'backtest', label: 'Backtest', icon: LuChartSpline, component: EmaBacktestPage },
    ],
  },
]

export const strategyById = (id: string | null | undefined): Strategy | undefined => STRATEGIES.find((s) => s.id === id)
export const strategyName = (id: string | null | undefined): string => strategyById(id)?.name || (id === 'other' || !id ? 'Other' : id)
