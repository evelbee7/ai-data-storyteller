import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    proxy: {
      '/api': 'http://localhost:8000',
    },
  },
  build: {
    rollupOptions: {
      output: {
        // plotly.js важкий (~4 МБ) — окремий чанк, вантажиться лише на екрані звіту
        manualChunks(id) {
          if (id.includes('plotly')) return 'plotly'
        },
      },
    },
  },
})
