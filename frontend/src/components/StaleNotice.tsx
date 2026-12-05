import { LuLoaderCircle, LuPlay, LuTriangleAlert } from 'react-icons/lu'
import { Button } from '@/components/ui/button'

/** "These results were made with other settings" + Run. */
interface StaleNoticeProps { changed: string[]; labels?: Record<string, string>; onRun: () => void; running?: boolean }

export default function StaleNotice({ changed, labels = {}, onRun, running }: StaleNoticeProps) {
  if (!changed?.length) return null
  const names = changed.map((k) => labels[k] || k.replace(/_/g, ' '))
  return (
    <div className="flex flex-col gap-3 rounded-xl border border-warning/50 bg-warning/10 p-4 sm:flex-row sm:items-center">
      <LuTriangleAlert className="hidden size-5 shrink-0 text-warning sm:block" />
      <div className="flex-1 text-sm">
        <div className="font-medium">Results below are for your previous settings</div>
        <div className="text-muted-foreground">You changed: {names.join(', ')}. Press Run to recalculate.</div>
      </div>
      <Button onClick={onRun} disabled={running}>{running ? <LuLoaderCircle className="animate-spin" /> : <LuPlay />} Run backtest</Button>
    </div>
  )
}
