import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// During development Vite serves the screen and passes these paths to Python.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/ws': { target: 'ws://127.0.0.1:8941', ws: true },
      '/icons': 'http://127.0.0.1:8941',
      '/desktops': 'http://127.0.0.1:8941',
      '/shelf': 'http://127.0.0.1:8941',
      '/clipboard': 'http://127.0.0.1:8941',
      '/api': { target: 'http://127.0.0.1:8941', changeOrigin: true },
    },
  },
})
