import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';

const backend = process.env.BACKEND_URL ?? 'http://localhost:8000';

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { '/projects': backend, '/run': backend, '/health': backend },
  },
  test: { environment: 'node' },
});
