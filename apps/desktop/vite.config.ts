import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

export default defineConfig(({ mode }) => ({
  define: {
    __STUDIO_SERVER_URL__: JSON.stringify(
      loadEnv(mode, '../..', 'BESS_STUDIO_SERVER_URL').BESS_STUDIO_SERVER_URL?.trim() || 'https://localhost:8443',
    ),
  },
  plugins: [react(), tailwindcss()],
  clearScreen: false,
  server: { host: '127.0.0.1', port: 1420, strictPort: true },
  envPrefix: ['VITE_', 'TAURI_ENV_*'],
}));
