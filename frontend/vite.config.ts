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
  includeAssets: ['icons/apple-touch-icon.png', 'icons/favicon-64.png', 'brand/upstox.png', 'brand/mudrex.png', 'push-sw.js'],
  manifest: {
    id: '/',
    name: 'Trading desk',
    short_name: 'Trading',
    description: 'Trading systems (52-week breakout, 9/21 EMA), order tracking and books, on Upstox.',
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
      { name: 'Order tracker', url: '/#/orders', icons: [{ src: '/icons/icon-192.png', sizes: '192x192' }] },
      { name: 'Books', url: '/#/books', icons: [{ src: '/icons/icon-192.png', sizes: '192x192' }] },
      { name: '52W buy candidates', url: '/#/s/52w/signals', icons: [{ src: '/icons/icon-192.png', sizes: '192x192' }] },
      { name: 'EMA live signal', url: '/#/s/ema/signal', icons: [{ src: '/icons/icon-192.png', sizes: '192x192' }] },
    ],
  },
  workbox: {
    importScripts: ['push-sw.js'],        // push + notification click handlers (public/push-sw.js)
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

const BUILD = new Date(Date.now() + 5.5 * 3600e3).toISOString().slice(0, 16).replace('T', ' ')   // IST wall clock

export default defineConfig({
  define: { __APP_BUILD__: JSON.stringify(BUILD) },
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
          ui: ['radix-ui', 'sonner', 'vaul', 'next-themes', 'react-icons/lu'],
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
