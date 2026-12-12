/** A small pulsing dot: this number is streaming live from Upstox. */
export default function LiveDot({ title = 'Live price (streaming from Upstox)' }: { title?: string }) {
  return (
    <span title={title} aria-label="live" className="relative ml-1 inline-flex size-1.5 align-middle">
      <span className="absolute inline-flex size-full animate-ping rounded-full bg-success opacity-60" />
      <span className="relative inline-flex size-1.5 rounded-full bg-success" />
    </span>
  )
}
