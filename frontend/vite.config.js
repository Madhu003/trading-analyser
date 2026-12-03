import path from 'node:path'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { VitePWA } from 'vite-plugin-pwa'

// Installable app (desktop + mobile). The service worker only caches the app shell (JS/CSS/icons):
// API calls are never cached — prices, orders and holdings must always be live.
const pwa = VitePWA({
  registerType: 'prompt',                 // ask before swapping versions (never reload mid-order)
  injectRegister: false,                  // registered in src/pwa.js
  includeAssets: ['icons/apple-touch-icon.png', 'icons/favicon-64.png'],
  manifest: {
    id: '/',
    name: 'NIFTY 100 Breakouts',
    short_name: 'Breakouts',
    description: 'Weekly 52-week-high breakout scanner, backtests and Upstox orders.',
    start_url: '/',
    scope: '/',
    display: 'standalone',
    orientation: 'any',
    background_color: '#0a0a0a',
    theme_color: '#0a0a0a',
    categories: ['finance', 'business'],
    icons: [
      { src: '/icons/icon-192.png', sizes: '192x192', type: 'image/png', purpose: 'any' },
      { src: '/icons/icon-512.png', sizes: '512x512', type: 'image/png', purpose: 'any' },
      { src: '/icons/maskable-512.png', sizes: '512x512', type: 'image/png', purpose: 'maskable' },
    ],
    shortcuts: [
      { name: 'Buy candidates', url: '/#/scanner', icons: [{ src: '/icons/icon-192.png', sizes: '192x192' }] },
      { name: 'Orders', url: '/#/orders', icons: [{ src: '/icons/icon-192.png', sizes: '192x192' }] },
      { name: 'Holdings', url: '/#/holdings', icons: [{ src: '/icons/icon-192.png', sizes: '192x192' }] },
    ],
  },
  workbox: {
    globPatterns: ['**/*.{js,css,html,png,svg,woff2}'],
    navigateFallback: '/index.html',
    // /api = backend, /__/ = Firebase Hosting's sign-in handler: always go to the network
    navigateFallbackDenylist: [/^\/api\//, /^\/__\//],
    runtimeCaching: [{ urlPattern: ({ url }) => url.pathname.startsWith('/api/'), handler: 'NetworkOnly' }],
    cleanupOutdatedCaches: true,
    maximumFileSizeToCacheInBytes: 4 * 1024 * 1024,
  },
  devOptions: { enabled: false },
})

export default defineConfig({
  plugins: [react(), tailwindcss(), pwa],
  resolve: {
    alias: { '@': path.resolve(__dirname, './src') },
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks: {
          charts: ['lightweight-charts'],
          tanstack: ['@tanstack/react-query', '@tanstack/react-table'],
          ui: ['radix-ui', 'sonner', 'next-themes', 'react-icons/lu'],
        },
      },
    },
  },
  server: {
    port: 5173,
    proxy: {
      // all /api/* requests go to the FastAPI backend during dev
      '/api': { target: 'http://localhost:8000', changeOrigin: true },
    },
  },
})
