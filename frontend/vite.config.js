import { env } from 'node:process';
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const backend = env.AI_SALE_BACKEND_UPSTREAM || 'http://127.0.0.1:8000';

export default defineConfig({
  plugins: [react()],
  server: {
    port: 3000,
    host: '0.0.0.0',
    proxy: {
      '/api/v1/live/ws': { target: backend, ws: true },
      '/api': {
        target: backend,
        changeOrigin: true,
        secure: false,
      },
      '/health': {
        target: backend,
        changeOrigin: true,
        secure: false,
      },
    },
  },
})
