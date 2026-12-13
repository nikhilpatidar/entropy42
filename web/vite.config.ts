import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  base: '/entropy42/',
  build: {
    outDir: 'dist',
    assetsInlineLimit: 0,
  },
})