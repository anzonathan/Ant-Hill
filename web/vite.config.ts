import path from 'node:path';

import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import {defineConfig} from 'vite';

// The FastAPI server (`anthill run --web`) serves the built app from anthill/web_dist.
// In development, `pnpm dev` proxies /api (HTTP + WebSocket) to that server.
const API_TARGET = process.env.ANTHILL_API ?? 'http://127.0.0.1:8000';

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {'@': path.resolve(import.meta.dirname, './src')},
  },
  build: {
    outDir: '../anthill/web_dist',
    emptyOutDir: true,
  },
  server: {
    proxy: {
      '/api': {target: API_TARGET, changeOrigin: true, ws: true},
    },
  },
});
