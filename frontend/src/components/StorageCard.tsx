import { useState } from 'react'
import { LuDatabase, LuLoaderCircle, LuTrash2 } from 'react-icons/lu'
import { Button } from '@/components/ui/button'
import { Progress } from '@/components/ui/progress'
import { toast } from '@/lib/toast'
import { useStorageActions, useStorageUsage } from '../api/queries'
import ConfirmDialog, { type ConfirmRequest } from './ConfirmDialog'
import type { StorageItem } from '@/types/api'
import Section from './Section'

/** What takes space in the database, with a delete button per group. */
export default function StorageCard() {
  const q = useStorageUsage()
  const { clear } = useStorageActions()
  const [confirm, setConfirm] = useState<ConfirmRequest | null>(null)
  const u = q.data

  const ask = (item: StorageItem) => setConfirm({
    title: `Delete ${item.label.toLowerCase()}?`,
    description: <>{item.detail} · {item.mb} MB.<br />{item.effect} This can’t be undone.</>,
    confirm: `Delete ${item.mb} MB`,
    onConfirm: () => clear.mutate({ what: item.id }, {
      onSuccess: (r) => { toast.success(r.message, { description: `Database now ${r.total_mb} MB` }); setConfirm(null) },
      onError: (e) => toast.error('Delete failed', { description: e.message }),
    }),
  })

  return (
    <Section title={<span className="flex items-center gap-2"><LuDatabase /> Data & storage</span>}
      description={u ? <>Database uses <b>{u.total_mb} MB</b>. {u.note}</> : 'Checking…'}>
      {q.isLoading && <LuLoaderCircle className="animate-spin text-muted-foreground" />}
      {q.error && <p className="text-sm text-destructive">{q.error.message}</p>}
      {u && (
        <ul className="divide-y">
          {u.items.map((item) => (
            <li key={item.id} className="flex flex-col gap-2 py-3 first:pt-0 last:pb-0 sm:flex-row sm:items-center sm:gap-4">
              <div className="min-w-0 flex-1 space-y-1.5">
                <div className="flex items-baseline justify-between gap-2">
                  <span className="font-medium">{item.label}</span>
                  <span className="text-sm tabular-nums text-muted-foreground">{item.mb} MB</span>
                </div>
                <Progress value={u.total_mb ? Math.min(100, (item.mb / u.total_mb) * 100) : 0} className="h-1.5" />
                <p className="text-xs text-muted-foreground">{item.detail}</p>
              </div>
              <Button size="sm" variant="outline" className="shrink-0 text-destructive" disabled={!item.rows || clear.isPending}
                onClick={() => ask(item)}>
                <LuTrash2 /> Delete
              </Button>
            </li>
          ))}
        </ul>
      )}
      <ConfirmDialog open={confirm} onClose={() => setConfirm(null)} busy={clear.isPending} />
    </Section>
  )
}
