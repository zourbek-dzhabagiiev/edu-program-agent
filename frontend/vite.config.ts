import { defineConfig } from 'vitest/config';
import { loadEnv } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';
import path from 'node:path';

const backend = process.env.BACKEND_URL ?? 'http://localhost:8000';

export default defineConfig(({ mode }) => {
  const demo = loadEnv(mode, import.meta.dirname).VITE_DEMO === '1';
  return {
    // в public лежат только файлы демо: обычная сборка их не получает
    publicDir: demo ? 'public' : false,
    // относительные пути: демо открывается из подпапки GitHub Pages с любым именем
    base: demo ? './' : '/',
    plugins: [react(), tailwindcss()],
    resolve: { alias: { '@': path.resolve(import.meta.dirname, 'src') } },
    server: {
      port: 5173,
      proxy: { '/projects': backend, '/run': backend, '/health': backend, '/auth': backend },
    },
    test: { environment: 'node' },
  };
});
