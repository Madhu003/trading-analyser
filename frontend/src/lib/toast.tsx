/**
 * App toasts on react-toastify. Same call shape everywhere:
 *   toast.success('Saved', { description: 'details' })
 *   const id = toast.loading('Working…');  toast.success('Done', { id })   // replaces the loading toast
 *   toast.info('New version', { duration: Infinity, action: { label: 'Reload', onClick } })
 */
import { useTheme } from 'next-themes'
import type { ReactNode } from 'react'
import { Slide, ToastContainer, toast as rt, type Id, type ToastContentProps, type TypeOptions } from 'react-toastify'
import 'react-toastify/dist/ReactToastify.css'
import { useIsMobile } from '@/hooks/use-mobile'

const DEFAULT_MS = 5000

export interface ToastAction { label: string; onClick?: () => void }
export interface ToastOptions {
  description?: ReactNode
  action?: ToastAction
  /** replace this toast (e.g. turn a loading toast into success / error) */
  id?: Id
  /** ms; Infinity = stays until closed */
  duration?: number
}
type Kind = TypeOptions | 'loading'

interface BodyProps { title: ReactNode; description?: ReactNode; action?: ToastAction; closeToast?: () => void }

function Body({ title, description, action, closeToast }: BodyProps) {
  return (
    <div className="flex min-w-0 flex-1 items-start gap-3">
      <div className="min-w-0 flex-1">
        <div className="text-sm font-medium leading-snug">{title}</div>
        {description && <div className="mt-0.5 break-words text-xs opacity-80">{description}</div>}
      </div>
      {action && (
        <button type="button" onClick={() => { action.onClick?.(); closeToast?.() }}
          className="shrink-0 rounded-md bg-primary px-2.5 py-1 text-xs font-medium text-primary-foreground hover:opacity-90">
          {action.label}
        </button>
      )}
    </div>
  )
}

function show(type: Kind, title: ReactNode, opts: ToastOptions = {}): Id {
  const { description, action, id, duration } = opts
  const render = (props: Partial<ToastContentProps>) => (
    <Body title={title} description={description} action={action} closeToast={props.closeToast ? () => props.closeToast?.() : undefined} />
  )
  const autoClose = type === 'loading' || duration === Infinity ? false : (duration ?? DEFAULT_MS)
  if (id != null && rt.isActive(id)) {
    rt.update(id, { render, type: type === 'loading' ? 'default' : type, isLoading: type === 'loading', autoClose,
      closeOnClick: type !== 'loading', closeButton: type !== 'loading' })
    return id
  }
  if (type === 'loading') return rt.loading(render, { toastId: id })
  return rt(render, { type, autoClose, toastId: id })
}

export const toast = {
  success: (title: ReactNode, opts?: ToastOptions) => show('success', title, opts),
  error: (title: ReactNode, opts?: ToastOptions) => show('error', title, { duration: 8000, ...opts }),
  info: (title: ReactNode, opts?: ToastOptions) => show('info', title, opts),
  warning: (title: ReactNode, opts?: ToastOptions) => show('warning', title, opts),
  loading: (title: ReactNode, opts?: ToastOptions) => show('loading', title, opts),
  dismiss: (id?: Id) => rt.dismiss(id),
}

/** Mount once at the root. Follows the app theme; top-center on phones, top-right on desktop. */
export function Toasts() {
  const { resolvedTheme } = useTheme()
  const mobile = useIsMobile()
  return (
    <ToastContainer position={mobile ? 'top-center' : 'top-right'} theme={resolvedTheme === 'light' ? 'light' : 'dark'}
      transition={Slide} newestOnTop pauseOnFocusLoss={false} draggable limit={4} hideProgressBar={false}
      toastClassName="app-toast" />
  )
}
