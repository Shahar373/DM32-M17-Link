// SPDX-License-Identifier: MIT
// DEVELOPMENT HARNESS ONLY. From gateway/frontend:
//   npx vite build --config src/features/lab/dev/vite.config.ts --outDir <somewhere outside the repository>
import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  root: fileURLToPath(new URL('.', import.meta.url)),
  css: { postcss: fileURLToPath(new URL('../../../..', import.meta.url)) },
  plugins: [react()],
  build: { emptyOutDir: true },
});
