/**
 * App toasts on Sonner: stacked, swipe to dismiss (phones), follow the theme. Same call shape everywhere:
 *   toast.success('Saved', { description: 'details' })
 *   const id = toast.loading('Working…');  toast.success('Done', { id })   // replaces the loading toast
 *   toast.info('New version', { duration: Infinity, action: { label: 'Reload', onClick } })
 */
import { useTheme } from 'next-themes'
import type { ReactNode } from 'react'
import { Toaster, toast as sonner } from 'sonner'
import { useIsMobile } from '@/hooks/use-mobile'

const DEFAULT_MS = 5000

export type Id = string | number
export interface ToastAction { label: string; onClick?: () => void }
export interface ToastOptions {
  description?: ReactNode
  action?: ToastAction
  /** replace this toast (e.g. turn a loading toast into success / error) */
  id?: Id
  /** ms; Infinity = stays until closed */
  duration?: number
}

const opts = ({ description, action, id, duration }: ToastOptions = {}, fallback = DEFAULT_MS) => ({
  description, id, duration: duration ?? fallback,
  action: action ? { label: action.label, onClick: () => action.onClick?.() } : undefined,
})

export const toast = {
  success: (title: ReactNode, o?: ToastOptions): Id => sonner.success(title, opts(o)),
  error: (title: ReactNode, o?: ToastOptions): Id => sonner.error(title, opts(o, 8000)),
  info: (title: ReactNode, o?: ToastOptions): Id => sonner.info(title, opts(o)),
  warning: (title: ReactNode, o?: ToastOptions): Id => sonner.warning(title, opts(o)),
  loading: (title: ReactNode, o?: ToastOptions): Id => sonner.loading(title, opts(o, Infinity)),
  dismiss: (id?: Id) => { sonner.dismiss(id) },
}

/** Mount once at the root. Top-centre on phones (swipe up / sideways to dismiss), bottom-right on desktop. */
export function Toasts() {
  const { resolvedTheme } = useTheme()
  const mobile = useIsMobile()
  return (
    <Toaster position={mobile ? 'top-center' : 'bottom-right'} theme={resolvedTheme === 'light' ? 'light' : 'dark'}
      richColors closeButton visibleToasts={4} offset={16}
      mobileOffset={{ top: 'calc(env(safe-area-inset-top) + 8px)', left: 8, right: 8 }}
      toastOptions={{ classNames: { toast: 'app-toast', description: 'break-words' } }} />
  )
}
