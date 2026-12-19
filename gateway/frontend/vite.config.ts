// SPDX-License-Identifier: MIT
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// In development the API runs separately: `python -m m17link_vgw sim --port 8480 --data <dir>`.
const target = process.env.M17GW_API ?? 'http://127.0.0.1:8480';

export default defineConfig({
  plugins: [react()],
  build: { outDir: 'dist', sourcemap: false, chunkSizeWarningLimit: 700 },
  server: {
    proxy: {
      '/api': { target, ws: true, changeOrigin: false },
      '/tiles': { target },
    },
  },
});
