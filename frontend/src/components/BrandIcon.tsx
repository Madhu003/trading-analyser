import { cn } from '@/lib/utils'

/** The broker's own app icon (Upstox, Mudrex), so the connect buttons are recognisable at a glance. */
export default function BrandIcon({ brand, className }: { brand: 'upstox' | 'mudrex'; className?: string }) {
  return <img src={`/brand/${brand}.png`} alt="" aria-hidden width={16} height={16} className={cn('size-4 shrink-0 rounded-[4px]', className)} />
}

/** A tiny status dot on the corner of a brand icon: green = connected, red = needs attention, grey = not connected. */
export function StatusDot({ tone }: { tone: 'ok' | 'bad' | 'off' }) {
  return (
    <span aria-hidden className={cn('absolute -top-0.5 -right-0.5 size-2 rounded-full ring-2 ring-background',
      tone === 'ok' ? 'bg-success' : tone === 'bad' ? 'bg-destructive' : 'bg-muted-foreground/60')} />
  )
}
