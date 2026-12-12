/**
 * Service worker registration. A new deploy is applied by itself while the app is in the background
 * (never in front of you mid-order), or straight away with the "Reload" button. Checked on every return.
 */
import { registerSW } from 'virtual:pwa-register'
import { toast } from '@/lib/toast'

export function registerPWA() {
  if (!('serviceWorker' in navigator)) return
  let waiting = false
  const update = registerSW({
    immediate: true,
    onNeedRefresh() {
      waiting = true
      toast.info('A new version is available', {
        duration: Infinity,
        action: { label: 'Reload', onClick: () => update(true) },
      })
    },
    onRegisteredSW(_url, reg) {
      if (!reg) return
      setInterval(() => reg.update(), 60 * 60 * 1000)
      // installed apps rarely reload: look for a new version each time the app comes back to the front
      document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') reg.update() })
    },
  })
  // apply a waiting version while the app is hidden, so the next time you open it you are on the latest build
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden' && waiting) update(true) })
}
