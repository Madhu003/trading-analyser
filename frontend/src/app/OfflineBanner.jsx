import { useEffect, useState } from 'react'
import { LuWifiOff } from 'react-icons/lu'

/** Thin strip while the device is offline (prices and orders need the network). */
export default function OfflineBanner() {
  const [online, setOnline] = useState(() => navigator.onLine)
  useEffect(() => {
    const on = () => setOnline(true)
    const off = () => setOnline(false)
    window.addEventListener('online', on)
    window.addEventListener('offline', off)
    return () => { window.removeEventListener('online', on); window.removeEventListener('offline', off) }
  }, [])
  if (online) return null
  return (
    <div className="flex items-center justify-center gap-2 bg-warning/15 px-3 py-1.5 text-xs text-warning">
      <LuWifiOff className="size-3.5" /> You’re offline — prices, orders and Upstox need a connection.
    </div>
  )
}
