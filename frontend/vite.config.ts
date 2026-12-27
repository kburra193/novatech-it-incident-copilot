import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// 5174 and 8001 keep this project clear of other local projects.
// The browser checks override both to run a separate, throwaway copy of the app.
declare const process: { env: Record<string, string | undefined> }

const server = {
  host: '127.0.0.1',
  port: Number(process.env.WEB_PORT ?? 5174),
  strictPort: true,
  proxy: { '/api': { target: `http://127.0.0.1:${process.env.API_PORT ?? 8001}`, changeOrigin: true } },
}

export default defineConfig({ plugins: [react()], server, preview: server })
