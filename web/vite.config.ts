/// <reference types="vitest/config" />
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Üretimde FastAPI bu derlemeyi /app altında sunar (app/main.py).
export default defineConfig({
  base: '/app/',
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': { target: 'http://127.0.0.1:9000', changeOrigin: false },
    },
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    sourcemap: false,
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
    css: false,
    restoreMocks: true,
    // Kök neden (2026-09-25): uzun akış testleri (tam giriş yolu ~1,6 sn, ESLint örneği ~1,3 sn) CPU'ya bağlı;
    // paralel ajanlar makineyi yüklerken 5 sn varsayılanı aştı ve bir koşu kırmızı verdi.
    // --testTimeout=1200 ile aynı iki test zaman aşımıyla düşürülerek mekanizma kanıtlandı. Pay: ~12×.
    testTimeout: 20_000,
  },
})
