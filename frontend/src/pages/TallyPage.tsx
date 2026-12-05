import { LuBan, LuCircleCheck, LuInfo, LuLoaderCircle, LuPlay, LuTriangleAlert } from 'react-icons/lu'
import { Button } from '@/components/ui/button'
import { useTally } from '../api/queries'
import DataTable from '../components/DataTable'
import Section from '../components/Section'
import Stat from '../components/Stat'
import { UpstoxError } from '../components/UpstoxConnect'
import { ToneBadge } from '../components/badges'

import type { IconType } from 'react-icons'
import type { Tone } from '../components/badges'
import type { TallyFinding } from '@/types/api'

const LEVEL: Record<TallyFinding['level'], { icon: IconType; tone: Tone; label: string; cls: string }> = {
  error: { icon: LuBan, tone: 'danger', label: 'Problem', cls: 'text-destructive' },
  warn: { icon: LuTriangleAlert, tone: 'warning', label: 'Check', cls: 'text-warning' },
  ok: { icon: LuCircleCheck, tone: 'success', label: 'OK', cls: 'text-success' },
  info: { icon: LuInfo, tone: 'muted', label: 'Info', cls: '' },
}
const ORDER: TallyFinding['level'][] = ['error', 'warn', 'ok', 'info']

export default function TallyPage() {
  const tally = useTally()
  const t = tally.data

  return (
    <div className="space-y-4">
      <Section title="Tool ↔ Upstox check"
        info="Read-only. Calls every Upstox API the tool uses, then compares this tool's order log with your real holdings, GTTs and order book. Nothing is placed or changed."
        description={tally.isFetching ? 'Checking…' : t ? `Last checked ${t.checked_at.replace('T', ' ')} — ${t.ok ? 'everything matches' : 'needs attention'}` : ''}
        actions={<Button size="sm" onClick={() => tally.refetch()} disabled={tally.isFetching}>
          {tally.isFetching ? <LuLoaderCircle className="animate-spin" /> : <LuPlay />} Run check</Button>}>
        <UpstoxError error={tally.error} />
        {t && (
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            {ORDER.map((lvl) => {
              const L = LEVEL[lvl]
              return <Stat key={lvl} icon={L.icon} label={L.label} value={t.counts[lvl] || 0} valueClass={L.cls} />
            })}
          </div>
        )}
      </Section>

      {t && (
        <Section title="Connection checks">
          <DataTable rows={t.checks} pageSize={20} columns={[
            { key: 'ok', label: '', sortable: false, render: (r) => (r.ok ? <LuCircleCheck className="text-success" aria-label="ok" /> : <LuBan className="text-destructive" aria-label="failed" />) },
            { key: 'check', label: 'Upstox API', align: 'left', render: (r) => <span className="font-medium">{r.check}</span> },
            { key: 'ms', label: 'Time', render: (r) => `${r.ms} ms` },
            { key: 'detail', label: 'Result', align: 'left' },
          ]} />
        </Section>
      )}

      {t && (
        <Section title="Our records vs Upstox" description="Problems first. “Info” rows are normal (e.g. holdings you bought outside this tool).">
          <DataTable rows={t.findings} empty="Nothing to compare yet — no orders from this tool."
            initialSort={{ key: 'level', dir: 'asc' }} columns={[
              { key: 'level', label: 'Level', align: 'left', sortValue: (r) => ORDER.indexOf(r.level),
                render: (r) => { const L = LEVEL[r.level]; return <ToneBadge tone={L.tone}><L.icon /> {L.label}</ToneBadge> } },
              { key: 'item', label: 'Stock', align: 'left', render: (r) => <span className="font-medium">{r.item}</span> },
              { key: 'detail', label: 'Detail', align: 'left' },
            ]} />
        </Section>
      )}
    </div>
  )
}
