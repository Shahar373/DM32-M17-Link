// SPDX-License-Identifier: MIT
// The Studio app: `npx vite build --config src/features/cps/studio/vite.config.ts` from gateway/frontend.
import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  root: fileURLToPath(new URL('.', import.meta.url)),
  plugins: [react()],
  build: { outDir: fileURLToPath(new URL('../../../../../../build/studio-web', import.meta.url)), emptyOutDir: true, sourcemap: false },
});
