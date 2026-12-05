/** Service worker registration: offers a reload when a new version of the app is deployed. */
import { registerSW } from 'virtual:pwa-register'
import { toast } from '@/lib/toast'

export function registerPWA() {
  if (!('serviceWorker' in navigator)) return
  const update = registerSW({
    onNeedRefresh() {
      toast.info('A new version is available', {
        duration: Infinity,
        action: { label: 'Reload', onClick: () => update(true) },
      })
    },
    // check for a new version every hour while the app stays open (installed apps rarely reload)
    onRegisteredSW(_url, reg) {
      if (reg) setInterval(() => reg.update(), 60 * 60 * 1000)
    },
  })
}
