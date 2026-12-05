import { Component } from 'react'
import { LuRefreshCw, LuRotateCcw, LuTriangleAlert } from 'react-icons/lu'
import { Button } from '@/components/ui/button'

/** After a deploy an open tab may ask for JS files that no longer exist: a reload fixes that. */
const isStaleBundle = (e) => /Failed to fetch dynamically imported module|Importing a module script failed|Loading chunk .* failed/i.test(String(e?.message))

/**
 * Catches a render error so one broken page can't blank the whole app.
 * `resetKey` (the route) clears the error when you navigate somewhere else.
 */
export default class ErrorBoundary extends Component {
  state = { error: null }

  static getDerivedStateFromError(error) {
    return { error }
  }

  componentDidCatch(error, info) {
    console.error('[ErrorBoundary]', this.props.name || '', error, info?.componentStack)
    if (isStaleBundle(error) && !sessionStorage.getItem('reloaded-for-stale-bundle')) {
      sessionStorage.setItem('reloaded-for-stale-bundle', '1')
      window.location.reload()
    }
  }

  componentDidUpdate(prev) {
    if (this.state.error && prev.resetKey !== this.props.resetKey) this.setState({ error: null })
  }

  render() {
    const { error } = this.state
    if (!error) return this.props.children
    const full = this.props.fullScreen
    return (
      <div className={full ? 'flex min-h-svh items-center justify-center bg-background p-4 text-foreground' : ''}>
        <div className="mx-auto flex max-w-lg flex-col items-start gap-3 rounded-xl border border-destructive/40 bg-destructive/5 p-5">
          <div className="flex items-center gap-2 font-semibold text-destructive"><LuTriangleAlert /> This page hit an error</div>
          <p className="text-sm text-muted-foreground">The rest of the app still works — pick another page from the menu, or try again.</p>
          <code className="max-w-full overflow-x-auto whitespace-pre-wrap break-words rounded bg-muted px-2 py-1 text-xs">{String(error?.message || error)}</code>
          <div className="flex gap-2">
            <Button size="sm" variant="outline" onClick={() => this.setState({ error: null })}><LuRotateCcw /> Try again</Button>
            <Button size="sm" onClick={() => window.location.reload()}><LuRefreshCw /> Reload app</Button>
          </div>
        </div>
      </div>
    )
  }
}
