import { useEffect, useState } from 'react'
import { isIOS as isIOSDevice, isStandalone } from '@/lib/push'

/** Chrome / Edge / Android: the event behind the browser's own install prompt. */
interface BeforeInstallPromptEvent extends Event {
  prompt: () => Promise<void>
  userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }>
}
import { toast } from '@/lib/toast'
import { LuDownload } from 'react-icons/lu'
import { SidebarMenuButton, SidebarMenuItem } from '@/components/ui/sidebar'

const standalone = isStandalone
// iPhone / iPad Safari has no install prompt: the user adds it from the Share menu
const isIOS = isIOSDevice

/** "Install app" in the sidebar — hidden once the app runs installed. */
export default function InstallAppButton() {
  const [prompt, setPrompt] = useState<BeforeInstallPromptEvent | null>(null)
  const [installed, setInstalled] = useState(standalone)

  useEffect(() => {
    const onPrompt = (e: Event) => { e.preventDefault(); setPrompt(e as BeforeInstallPromptEvent) }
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
