/**
 * Same API as ./dialog, but on phones it is a bottom sheet (Vaul drawer: slides up, swipe down to close).
 * Desktop keeps the centred dialog. Used for order tickets, confirmations and the ⓘ popups.
 *
 *   import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from '@/components/ui/responsive-dialog'
 */
import * as React from 'react'
import { Drawer } from 'vaul'
import { useIsMobile } from '@/hooks/use-mobile'
import { cn } from '@/lib/utils'
import * as D from './dialog'

const Sheet = React.createContext(false)

type RootProps = React.ComponentProps<typeof D.Dialog>

function Dialog({ open, onOpenChange, children, ...props }: RootProps) {
  const mobile = useIsMobile()
  if (!mobile) return <D.Dialog open={open} onOpenChange={onOpenChange} {...props}>{children}</D.Dialog>
  return (
    <Sheet.Provider value>
      <Drawer.Root open={open} onOpenChange={onOpenChange} repositionInputs>{children}</Drawer.Root>
    </Sheet.Provider>
  )
}

function DialogContent({ className, children, showCloseButton, ...props }: React.ComponentProps<typeof D.DialogContent>) {
  if (!React.useContext(Sheet)) return <D.DialogContent className={className} showCloseButton={showCloseButton} {...props}>{children}</D.DialogContent>
  return (
    <Drawer.Portal>
      <Drawer.Overlay className="fixed inset-0 z-50 bg-black/40" />
      <Drawer.Content data-slot="drawer-content"
        className="fixed inset-x-0 bottom-0 z-50 flex max-h-[94svh] flex-col rounded-t-2xl border-t bg-popover text-sm text-popover-foreground outline-none">
        <div aria-hidden className="mx-auto mt-2.5 mb-1 h-1.5 w-12 shrink-0 rounded-full bg-muted-foreground/30" />
        <div className="grid gap-4 overflow-y-auto overscroll-contain px-4 pt-2 pb-[calc(1rem+env(safe-area-inset-bottom))]">{children}</div>
      </Drawer.Content>
    </Drawer.Portal>
  )
}

function DialogHeader({ className, ...props }: React.ComponentProps<'div'>) {
  const sheet = React.useContext(Sheet)
  return <D.DialogHeader className={cn(sheet && 'text-left', className)} {...props} />
}

function DialogFooter({ className, ...props }: React.ComponentProps<'div'>) {
  const sheet = React.useContext(Sheet)
  // on a sheet: full-width buttons, the main action (last) on top — easy to reach with a thumb
  return <D.DialogFooter className={cn(sheet && 'flex-col-reverse gap-2 [&_button]:w-full [&>a]:w-full', className)} {...props} />
}

function DialogTitle({ className, ...props }: React.ComponentProps<typeof D.DialogTitle>) {
  if (!React.useContext(Sheet)) return <D.DialogTitle className={className} {...props} />
  return <Drawer.Title className={cn('text-base leading-none font-medium', className)} {...props} />
}

function DialogDescription({ className, ...props }: React.ComponentProps<typeof D.DialogDescription>) {
  if (!React.useContext(Sheet)) return <D.DialogDescription className={className} {...props} />
  return <Drawer.Description className={cn('text-sm text-muted-foreground', className)} {...props} />
}

export { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle }
