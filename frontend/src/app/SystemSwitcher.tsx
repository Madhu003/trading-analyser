import { LuCheck, LuChevronsUpDown } from 'react-icons/lu'
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { cn } from '@/lib/utils'
import { HORIZON_LABEL, STRATEGIES, type Strategy } from '../strategies'
import { rememberSystem, switchHref } from './nav'

/** Pick the trading system. Keeps you on the same page (Today, Backtest …) when the other system has it. */
export default function SystemSwitcher({ current, page, compact = false, className, onNavigate }: {
  current: Strategy
  page?: string
  compact?: boolean
  className?: string
  onNavigate?: () => void
}) {
  const Icon = current.icon
  const go = (s: Strategy) => {
    rememberSystem(s.id)
    window.location.hash = switchHref(s, page)
    onNavigate?.()
  }
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button type="button" aria-label={`System: ${current.name} — switch`}
          className={cn('flex min-w-0 items-center gap-2 rounded-lg text-left outline-none ring-sidebar-ring hover:bg-accent focus-visible:ring-2',
            compact ? 'px-1.5 py-1 text-sm' : 'w-full border bg-background p-2', className)}>
          <span className={cn('flex shrink-0 items-center justify-center rounded-md border', compact ? 'size-6' : 'size-8', current.badge)}>
            <Icon className="size-4" />
          </span>
          <span className="grid min-w-0 flex-1 leading-tight">
            <span className="truncate font-medium">{compact ? current.short : current.name}</span>
            {!compact && <span className="truncate text-xs text-muted-foreground">{HORIZON_LABEL[current.horizon]} · {current.trades}</span>}
          </span>
          <LuChevronsUpDown className="size-4 shrink-0 text-muted-foreground" />
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-72">
        <DropdownMenuLabel className="text-xs text-muted-foreground">Trading systems</DropdownMenuLabel>
        {STRATEGIES.map((s) => {
          const SIcon = s.icon
          return (
            <DropdownMenuItem key={s.id} onSelect={() => go(s)} className="items-start gap-2 py-2">
              <span className={cn('mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-md border', s.badge)}><SIcon className="size-4" /></span>
              <span className="grid min-w-0 flex-1 leading-tight">
                <span className="font-medium">{s.name}</span>
                <span className="text-xs text-muted-foreground">{HORIZON_LABEL[s.horizon]} · {s.trades}</span>
              </span>
              {s.id === current.id && <LuCheck className="mt-1 size-4" />}
            </DropdownMenuItem>
          )
        })}
        <DropdownMenuSeparator />
        <p className="px-2 py-1.5 text-xs text-muted-foreground">Every system has the same menu. Intraday systems also get an Autopilot.</p>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
