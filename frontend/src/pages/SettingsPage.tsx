import { LuBitcoin, LuCircleCheck, LuPlugZap } from 'react-icons/lu'
import { useUpstoxStatus } from '../api/queries'
import AppLockCard from '../components/AppLockCard'
import { MudrexCard } from '../components/MudrexConnect'
import NotificationsCard from '../components/NotificationsCard'
import TradingModeCard from '../components/TradingModeCard'
import Section from '../components/Section'
import StorageCard from '../components/StorageCard'
import UpstoxConnect, { ConnectButton, expiresText } from '../components/UpstoxConnect'
import { STRATEGIES } from '../strategies'
import { useLiveStatus } from '@/lib/live'
import LiveDot from '../components/LiveDot'
import { systemHref } from '../app/nav'

/** App-wide settings. Each system's own rules live in its menu. */
export default function SettingsPage() {
  const upstox = useUpstoxStatus().data
  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <Section title={<span className="flex items-center gap-2"><LuPlugZap /> Upstox</span>}
        description="The login lasts until 3:30 AM. Connect again each trading morning.">
        {upstox?.connected
          ? <div className="flex flex-wrap items-center gap-3 text-sm"><LuCircleCheck className="text-success" />
            <span>Logged in as <b>{upstox.user_name}</b> — {expiresText(upstox)}.</span>
            <UpstoxConnect status={upstox} /></div>
          : <div className="flex flex-wrap items-center gap-2 text-sm">{upstox?.error || 'Not connected.'} <ConnectButton /></div>}
        <LiveFeedStatus />
      </Section>

      <Section title={<span className="flex items-center gap-2"><LuBitcoin /> Mudrex (crypto futures)</span>}
        description="For the crypto bot. Uses an API secret from Mudrex — it stays connected until you disconnect it or revoke the key.">
        <MudrexCard />
      </Section>

      <TradingModeCard />
      <AppLockCard />
      <NotificationsCard />
      <StorageCard />

      <Section title="System rules" description="Each system keeps its own settings.">
        <ul className="divide-y text-sm">
          {STRATEGIES.map((s) => {
            const p = s.pages.find((x) => x.id === 'rules') || s.pages[0]
            const Icon = s.icon
            return (
              <li key={s.id} className="flex items-center justify-between gap-3 py-2.5 first:pt-0 last:pb-0">
                <span className="flex items-center gap-2"><Icon className="size-4" /> {s.name}</span>
                <a className="text-primary underline-offset-4 hover:underline" href={systemHref(s.id, p.id)}>{p.label} →</a>
              </li>
            )
          })}
        </ul>
      </Section>
      <p className="pb-2 text-center text-xs text-muted-foreground">App version {__APP_BUILD__} UTC</p>
    </div>
  )
}

const FEED_TEXT: Record<string, string> = {
  open: 'streaming', connecting: 'connecting…', retrying: 'reconnecting…', no_token: 'waiting for the Upstox login',
  unauthorized: 'Upstox refused the login — connect again', idle: 'starting…',
}

/** Live prices + order updates over the Upstox WebSockets (pushed to this app). */
function LiveFeedStatus() {
  const s = useLiveStatus()
  const market = s.connected ? FEED_TEXT[s.market || 'idle'] || s.market : 'app not connected to the server stream'
  return (
    <p className="mt-3 flex flex-wrap items-center gap-1 text-xs text-muted-foreground">
      Live prices &amp; order updates (Upstox WebSocket): <b className="text-foreground">{market}</b>{s.connected && s.market === 'open' && <LiveDot />}
      {s.connected && s.portfolio && s.portfolio !== s.market && <> · orders: {FEED_TEXT[s.portfolio] || s.portfolio}</>}
    </p>
  )
}
