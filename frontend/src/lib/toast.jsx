/**
 * App toasts on react-toastify. Same call shape everywhere:
 *   toast.success('Saved', { description: 'details' })
 *   const id = toast.loading('Working…');  toast.success('Done', { id })   // replaces the loading toast
 *   toast.info('New version', { duration: Infinity, action: { label: 'Reload', onClick } })
 */
import { useTheme } from 'next-themes'
import { Slide, ToastContainer, toast as rt } from 'react-toastify'
import 'react-toastify/dist/ReactToastify.css'
import { useIsMobile } from '@/hooks/use-mobile'

const DEFAULT_MS = 5000

function Body({ title, description, action, closeToast }) {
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

function show(type, title, opts = {}) {
  const { description, action, id, duration } = opts
  const render = (props) => <Body title={title} description={description} action={action} {...props} />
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
  success: (title, opts) => show('success', title, opts),
  error: (title, opts) => show('error', title, { duration: 8000, ...opts }),
  info: (title, opts) => show('info', title, opts),
  warning: (title, opts) => show('warning', title, opts),
  loading: (title, opts) => show('loading', title, opts),
  dismiss: (id) => rt.dismiss(id),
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
