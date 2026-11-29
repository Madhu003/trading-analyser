import { LuLogIn, LuRefreshCw } from 'react-icons/lu'
import { api } from '../api/client'
import Info from './Info'
import { inr } from '../format'

/** Account strip shown on broker pages: who is logged in, funds, market. */
export default function BrokerBanner({ overview, error, onRefresh, loading }) {
  if (error) {
    return (
      <div className="alert warn">
        {error} <a className="btn" href={api.upstoxLoginUrl}><LuLogIn aria-hidden /> Connect Upstox</a>
      </div>
    )
  }
  return (
    <section className="panel account live">
      <div><span className="muted small">Account</span><strong>{overview?.user_name || '…'}</strong></div>
      <div><span className="muted small">Available funds</span>
        <strong className={overview && !overview.available_margin ? 'warn' : ''}>{inr(overview?.available_margin)}</strong></div>
      <div><span className="muted small">NSE</span><strong>{overview?.market_status || '…'}</strong></div>
      <div><span className="muted small">Orders <Info term="live" /></span><strong className="neg">Real (Upstox)</strong></div>
      <button onClick={onRefresh} disabled={loading}><LuRefreshCw aria-hidden className={loading ? 'spin' : ''} /> Refresh</button>
    </section>
  )
}
