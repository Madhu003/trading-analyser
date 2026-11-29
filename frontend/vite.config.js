import path from 'node:path'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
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
