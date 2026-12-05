import { useEffect, useState } from 'react'
import { toast } from '@/lib/toast'
import { LuDownload } from 'react-icons/lu'
import { SidebarMenuButton, SidebarMenuItem } from '@/components/ui/sidebar'

const standalone = () =>
  window.matchMedia('(display-mode: standalone)').matches || window.navigator.standalone === true
// iPhone / iPad Safari has no install prompt: the user adds it from the Share menu
const isIOS = () => /iphone|ipad|ipod/i.test(navigator.userAgent) ||
  (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1)

/** "Install app" in the sidebar — hidden once the app runs installed. */
export default function InstallAppButton() {
  const [prompt, setPrompt] = useState(null)
  const [installed, setInstalled] = useState(standalone)

  useEffect(() => {
    const onPrompt = (e) => { e.preventDefault(); setPrompt(e) }
    const onInstalled = () => { setInstalled(true); setPrompt(null) }
    window.addEventListener('beforeinstallprompt', onPrompt)
    window.addEventListener('appinstalled', onInstalled)
    return () => {
      window.removeEventListener('beforeinstallprompt', onPrompt)
      window.removeEventListener('appinstalled', onInstalled)
    }
  }, [])

  if (installed || (!prompt && !isIOS())) return null

  const install = async () => {
    if (prompt) {
      prompt.prompt()
      const { outcome } = await prompt.userChoice
      if (outcome === 'accepted') setPrompt(null)
    } else {
      toast.info('Install on iPhone / iPad', {
        description: 'In Safari tap Share (the square with the arrow), then “Add to Home Screen”.',
        duration: 10000,
      })
    }
  }

  return (
    <SidebarMenuItem>
      <SidebarMenuButton onClick={install} tooltip="Install app">
        <LuDownload /><span>Install app</span>
      </SidebarMenuButton>
    </SidebarMenuItem>
  )
}
