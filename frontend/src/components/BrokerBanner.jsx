import { LuLogIn, LuRefreshCw } from 'react-icons/lu'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { api } from '../api/client'
import Info from './Info'
import { inr } from '../format'

/** Account strip on broker pages: who is logged in, funds, market status. */
export default function BrokerBanner({ query, onRefresh, refreshing }) {
  if (query.error) {
    return (
      <Alert variant="destructive">
        <AlertTitle>Upstox not connected</AlertTitle>
        <AlertDescription className="flex flex-wrap items-center gap-2">
          {query.error.message}
          <Button size="sm" variant="outline" asChild><a href={api.upstoxLoginUrl}><LuLogIn /> Connect Upstox</a></Button>
        </AlertDescription>
      </Alert>
    )
  }
  const o = query.data
  const item = (label, value, cls = '', term) => (
    <div className="space-y-0.5">
      <div className="flex items-center text-xs text-muted-foreground">{label}{term && <Info term={term} />}</div>
      {o ? <div className={`font-semibold tabular-nums ${cls}`}>{value}</div> : <Skeleton className="h-5 w-24" />}
    </div>
  )
  return (
    <Card className="py-4">
      <CardContent className="flex flex-wrap items-center gap-x-8 gap-y-3">
        {item('Account', o?.user_name)}
        {item('Available funds', inr(o?.available_margin), o && !o.available_margin ? 'text-warning' : '')}
        {item('NSE', o?.market_status, o?.market_status === 'NORMAL_OPEN' ? 'text-success' : '')}
        {item('Orders', 'Real (Upstox)', 'text-destructive', 'live')}
        <Button variant="outline" size="sm" className="ml-auto" onClick={onRefresh} disabled={refreshing}>
          <LuRefreshCw className={refreshing ? 'animate-spin' : ''} /> Refresh
        </Button>
      </CardContent>
    </Card>
  )
}
