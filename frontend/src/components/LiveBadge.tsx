import { cn } from '@/lib/utils'

/** Green "Live" label with a rippling green dot (the bot is running with real money). */
export default function LiveBadge({ children = 'LIVE', className }: { children?: string; className?: string }) {
  return (
    <span className={cn('inline-flex items-center gap-1.5 rounded-full border border-success/40 bg-success/10 px-2 py-0.5 text-xs font-medium text-success', className)}>
      <span className="relative inline-flex size-2" aria-hidden>
        <span className="absolute inline-flex size-full animate-ping rounded-full bg-success opacity-70" />
        <span className="relative inline-flex size-2 rounded-full bg-success" />
      </span>
      {children}
    </span>
  )
}
