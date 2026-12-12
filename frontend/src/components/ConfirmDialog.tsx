import { LuLoaderCircle } from 'react-icons/lu'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/responsive-dialog'

/** "Are you sure?" for anything that deletes. open = null | { title, description, confirm, onConfirm } */
import type { ReactNode } from 'react'

export interface ConfirmRequest { title: ReactNode; description?: ReactNode; confirm?: ReactNode; onConfirm: () => void }
interface ConfirmDialogProps { open: ConfirmRequest | null; onClose: () => void; busy?: boolean }

export default function ConfirmDialog({ open, onClose, busy }: ConfirmDialogProps) {
  return (
    <Dialog open={!!open} onOpenChange={(o) => !o && !busy && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{open?.title}</DialogTitle>
          {open?.description && <DialogDescription>{open.description}</DialogDescription>}
        </DialogHeader>
        <DialogFooter className="gap-2">
          <Button variant="outline" onClick={onClose} disabled={busy}>Cancel</Button>
          <Button variant="destructive" onClick={open?.onConfirm} disabled={busy}>
            {busy && <LuLoaderCircle className="animate-spin" />}{open?.confirm || 'Delete'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
