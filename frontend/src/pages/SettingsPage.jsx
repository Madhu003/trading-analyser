import { LuCircleCheck, LuDatabase } from 'react-icons/lu'
import { Button } from '@/components/ui/button'
import { useRuns, useStorage } from '../api/queries'
import DataTable from '../components/DataTable'
import Info from '../components/Info'
import Section from '../components/Section'
import SettingsPanel from '../components/SettingsPanel'
import UpstoxConnect, { ConnectButton, expiresText } from '../components/UpstoxConnect'
import { ToneBadge } from '../components/badges'
import { pct } from '../format'

export default function SettingsPage({ settings, setSettings, onRun, running, upstox, currentRunId, onOpenRun }) {
  const storage = useStorage()
  const runs = useRuns()
  const st = storage.data

  return (
    <div className="space-y-4">
      <SettingsPanel values={settings} onChange={setSettings} onRun={onRun} running={running} />

      <Section title={<span className="flex items-center gap-2"><LuDatabase /> Database</span>} term="database"
        description={st ? <>SQLite file <code>{st.path}</code> · {st.size_mb} MB · {st.runs} runs (keeps the last {st.keep_runs || 'all'}) · {st.orders} orders · {st.price_rows.toLocaleString('en-IN')} price rows · {st.universe} stocks</> : 'Checking…'}>
        <h3 className="mb-2 text-sm font-medium">Run history</h3>
        <DataTable rows={runs.data || []} pageSize={10} empty={runs.isLoading ? 'Loading…' : 'No runs saved yet.'}
          isSelected={(r) => r.run_id === currentRunId} columns={[
            { key: 'run_id', label: '#' },
            { key: 'run_at', label: 'Run at', align: 'left', render: (r) => String(r.run_at).replace('T', ' ') },
            { key: 'data_source', label: 'Data' },
            { key: 'market_date', label: 'Market date' },
            { key: 'cagr_pct', label: <span className="inline-flex items-center">CAGR<Info term="cagr" /></span>, render: (r) => pct(r.cagr_pct) },
            { key: 'benchmark_cagr_pct', label: 'Buy & hold', render: (r) => pct(r.benchmark_cagr_pct) },
            { key: 'max_drawdown_pct', label: 'Max DD', render: (r) => pct(r.max_drawdown_pct) },
            { key: 'closed_trades', label: 'Trades' },
            { key: 'trust_score', label: 'Trust' },
            { key: 'open', label: '', sortable: false, render: (r) => (r.run_id === currentRunId ? <ToneBadge tone="success">showing</ToneBadge>
              : <Button size="xs" variant="outline" onClick={() => { onOpenRun(r.run_id); window.location.hash = '#/dashboard' }}>Open</Button>) },
          ]} />
      </Section>

      <Section title="Upstox">
        {upstox?.connected
          ? <div className="flex flex-wrap items-center gap-3 text-sm"><LuCircleCheck className="text-success" />
            <span>Logged in as {upstox.user_name} — token {expiresText(upstox)}. Only the Upstox login can set it.</span>
            <UpstoxConnect status={upstox} /></div>
          : <div className="flex flex-wrap items-center gap-2 text-sm">{upstox?.error || 'Not logged in.'} <ConnectButton /></div>}
      </Section>
    </div>
  )
}
