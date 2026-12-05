import { useState } from 'react'
import { LuTrash2 } from 'react-icons/lu'
import { Button } from '@/components/ui/button'
import { toast } from '@/lib/toast'
import { useRuns, useStorageActions } from '../api/queries'
import ConfirmDialog from './ConfirmDialog'
import DataTable from './DataTable'
import Section from './Section'
import { ToneBadge } from './badges'
import { pct } from '../format'

/** Saved 52-week backtest runs: open one, delete one, or delete all but the latest. */
import type { ReactNode } from 'react'
import type { ConfirmRequest } from './ConfirmDialog'
import type { StorageResult } from '@/types/api'

/** Anything that can be run with react-query style callbacks. */
interface Runnable { mutate: (arg: undefined, opts: { onSuccess: (r: StorageResult) => void; onError: (e: Error) => void }) => void }

export default function RunHistory({ currentRunId, onOpen }: { currentRunId?: number | null; onOpen: (id: number) => void }) {
  const runs = useRuns()
  const { clear, deleteRun } = useStorageActions()
  const [confirm, setConfirm] = useState<ConfirmRequest | null>(null)
  const rows = runs.data || []
  const busy = clear.isPending || deleteRun.isPending

  const ask = (title: ReactNode, description: ReactNode, action: Runnable) => setConfirm({
    title, description, confirm: 'Delete',
    onConfirm: () => action.mutate(undefined, {
      onSuccess: (r) => { toast.success(r.message); setConfirm(null) },
      onError: (e) => toast.error('Delete failed', { description: e.message }),
    }),
  })
  const one = (id: number): Runnable => ({ mutate: (_, opts) => deleteRun.mutate(id, opts) })
  const allButLatest: Runnable = { mutate: (_, opts) => clear.mutate({ what: 'runs', keepLatest: true }, opts) }

  return (
    <Section title="Saved backtest runs" description="Each “Run scan + backtest” is saved. Old runs only take space — delete what you don’t need."
      actions={rows.length > 1 && (
        <Button size="sm" variant="outline" className="text-destructive" disabled={busy}
          onClick={() => ask(`Delete ${rows.length - 1} older runs?`, 'Keeps only the newest run. This can’t be undone.', allButLatest)}>
          <LuTrash2 /> <span className="hidden sm:inline">Delete all but latest</span>
        </Button>
      )}>
      <DataTable rows={rows} pageSize={10} empty={runs.isLoading ? 'Loading…' : 'No runs saved yet.'}
        isSelected={(r) => r.run_id === currentRunId} columns={[
          { key: 'run_id', label: '#' },
          { key: 'run_at', label: 'Run at', align: 'left', render: (r) => String(r.run_at).replace('T', ' ').slice(0, 16) },
          { key: 'cagr_pct', label: 'CAGR', render: (r) => pct(r.cagr_pct) },
          { key: 'max_drawdown_pct', label: 'Max DD', render: (r) => pct(r.max_drawdown_pct) },
          { key: 'closed_trades', label: 'Trades' },
          { key: 'trust_score', label: 'Trust' },
          { key: 'actions', label: '', sortable: false, render: (r) => (
            <div className="flex justify-end gap-1">
              {r.run_id === currentRunId ? <ToneBadge tone="success">showing</ToneBadge>
                : <Button size="xs" variant="outline" onClick={() => onOpen(r.run_id)}>Open</Button>}
              <Button size="xs" variant="ghost" className="text-destructive" aria-label={`Delete run ${r.run_id}`} disabled={busy}
                onClick={() => ask(`Delete run #${r.run_id}?`, 'Its trades, equity curve and report are removed. This can’t be undone.', one(r.run_id))}>
                <LuTrash2 />
              </Button>
            </div>
          ) },
        ]} />
      <ConfirmDialog open={confirm} onClose={() => setConfirm(null)} busy={busy} />
    </Section>
  )
}
