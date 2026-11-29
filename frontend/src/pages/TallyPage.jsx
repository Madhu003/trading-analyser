import { LuBan, LuCircleCheck, LuInfo, LuPlay, LuTriangleAlert } from 'react-icons/lu'
import { api } from '../api/client'
import DataTable from '../components/DataTable'
import Info from '../components/Info'
import { useLoad } from '../hooks'

const LEVEL = {
  ok: { icon: LuCircleCheck, cls: 'pos', label: 'OK' },
  info: { icon: LuInfo, cls: '', label: 'Info' },
  warn: { icon: LuTriangleAlert, cls: 'warn', label: 'Check' },
  error: { icon: LuBan, cls: 'neg', label: 'Problem' },
}

export default function TallyPage() {
  const tally = useLoad(() => api.broker.tally())
  const t = tally.data

  return (
    <>
      <section className={`panel verdict ${t ? (t.ok ? 'pos' : 'neg') : ''}`}>
        <div className="chart-head">
          <div>
            <h2>
              Tool ↔ Upstox check{' '}
              <Info text="Read-only. Calls every Upstox API the tool uses, then compares this tool's order log with your real Upstox holdings, GTTs and order book. Nothing is placed or changed." />
            </h2>
            <p className="muted small">
              {tally.loading ? 'Checking…' : t ? `Last checked ${t.checked_at.replace('T', ' ')} — ${t.ok ? 'everything matches' : 'needs attention'}` : ''}
            </p>
          </div>
          <button className="primary" onClick={tally.reload} disabled={tally.loading}><LuPlay aria-hidden /> Run check</button>
        </div>
        {tally.error && <div className="alert neg">{tally.error}</div>}
        {t && (
          <div className="cards">
            {Object.entries(LEVEL).map(([lvl, { icon: Icon, cls, label }]) => (
              <div key={lvl} className="card"><div className="card-head"><Icon className={cls} aria-hidden /> {label}</div>
                <div className={`big ${cls}`}>{t.counts[lvl] || 0}</div></div>
            ))}
          </div>
        )}
      </section>

      {t && (
        <section className="panel">
          <h2>Connection checks</h2>
          <DataTable
            rows={t.checks}
            columns={[
              { key: 'ok', label: '', render: (r) => (r.ok ? <LuCircleCheck className="pos" aria-label="ok" /> : <LuBan className="neg" aria-label="failed" />) },
              { key: 'check', label: 'Upstox API', align: 'left', render: (r) => <strong>{r.check}</strong> },
              { key: 'ms', label: 'Time', render: (r) => `${r.ms} ms` },
              { key: 'detail', label: 'Result', align: 'left' },
            ]}
          />
        </section>
      )}

      {t && (
        <section className="panel">
          <h2>Our records vs Upstox</h2>
          <p className="muted small">Problems first. “Info” rows are normal (e.g. holdings you bought outside this tool).</p>
          <DataTable
            rows={[...t.findings].sort((a, b) => ['error', 'warn', 'ok', 'info'].indexOf(a.level) - ['error', 'warn', 'ok', 'info'].indexOf(b.level))}
            maxRows={50}
            empty="Nothing to compare yet — no live orders from this tool."
            columns={[
              {
                key: 'level', label: 'Level', align: 'left',
                render: (r) => {
                  const L = LEVEL[r.level]
                  return <span className={`badge ${L.cls}`}><L.icon aria-hidden /> {L.label}</span>
                },
              },
              { key: 'item', label: 'Stock', align: 'left', render: (r) => <strong>{r.item}</strong> },
              { key: 'detail', label: 'Detail', align: 'left' },
            ]}
          />
        </section>
      )}
    </>
  )
}
