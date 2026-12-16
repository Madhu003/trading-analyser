import { useState } from 'react'
import { LuHand } from 'react-icons/lu'
import { Alert, AlertDescription } from '@/components/ui/alert'
import CryptoTradePanel from '../components/CryptoTradePanel'
import Tabs from '../components/Tabs'
import { Signals } from '../strategies/breakout/pages'
import EmaSignalPage from './EmaSignalPage'

type Tab = 'stocks' | 'crypto'

/** Every order you place by hand — stocks and crypto — in one place. The systems themselves only run automatically. */
export default function ManualTradePage({ params }: { params?: Record<string, string> }) {
  const [tab, setTab] = useState<Tab>(params?.tab === 'crypto' ? 'crypto' : 'stocks')
  return (
    <div className="space-y-4">
      <Alert><LuHand /><AlertDescription>
        Orders you place yourself. The trading systems (52-week, 9/21 EMA, Crypto) run on their own from their Dashboards and never mix with these.
        Every order is checked first and needs your confirmation; paper or real money follows the app’s trading mode.
      </AlertDescription></Alert>
      <Tabs value={tab} onChange={setTab} items={[{ id: 'stocks', label: 'Stocks & options' }, { id: 'crypto', label: 'Crypto' }]} />
      {tab === 'stocks' && (
        <div className="space-y-6">
          <section className="space-y-4">
            <h2 className="text-base font-semibold">Index options and shares — from the live EMA signal</h2>
            <EmaSignalPage manual />
          </section>
          <section className="space-y-4">
            <h2 className="text-base font-semibold">NIFTY 100 shares at a new 52-week high — Buy + GTT</h2>
            <Signals canBuy />
          </section>
        </div>
      )}
      {tab === 'crypto' && <CryptoTradePanel />}
    </div>
  )
}
