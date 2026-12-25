import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// 5174 and 8001 keep this project clear of other local projects.
const server = {
  host: '127.0.0.1',
  port: 5174,
  strictPort: true,
  proxy: { '/api': { target: 'http://127.0.0.1:8001', changeOrigin: true } },
}

export default defineConfig({ plugins: [react()], server, preview: server })
