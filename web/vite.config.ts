import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  base: './',
  // ES-module workers: the encoding worker and Monaco's workers both use dynamic import
  // (the cl100k ranks are loaded on demand), which a classic/iife worker cannot do.
  worker: { format: 'es' },
  build: {
    outDir: 'dist',
    assetsInlineLimit: 0,
  },
})