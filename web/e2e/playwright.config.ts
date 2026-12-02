import { defineConfig, devices } from '@playwright/test'
import { existsSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const BURASI = dirname(fileURLToPath(import.meta.url))

/**
 * Kalıcı tarayıcı testleri (Tur 18E5). `npm run e2e` → arayüzü derler, bu yapılandırmayla koşar.
 * Sunucu: e2e/sunucu_e2e.py — BOŞ geçici DB + uydurma veri, kendi portunda (E2E_PORT, varsayılan 9255).
 * Python: PYTHON ortam değişkeni → yoksa proje venv'i → yoksa python/python3.
 * Tarayıcı: Playwright'ın kurulu Chromium'u (yerelde İNDİRİLMEZ; CI kendi kurar).
 */
const PORT = Number(process.env.E2E_PORT ?? 9255)
const KOK = resolve(BURASI, '..', '..')
const venv = process.platform === 'win32' ? join(KOK, 'venv', 'Scripts', 'python.exe') : join(KOK, 'venv', 'bin', 'python')
const PYTHON = process.env.PYTHON ?? (existsSync(venv) ? venv : process.platform === 'win32' ? 'python' : 'python3')
const GEC = process.env.E2E_GECICI ?? join(tmpdir(), `denk-e2e-${PORT}`)
process.env.E2E_PYTHON = PYTHON
process.env.E2E_GECICI = GEC

export default defineConfig({
  testDir: '.',
  testMatch: /.*\.e2e\.ts$/,
  outputDir: join(GEC, 'sonuc'),
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  reporter: process.env.CI ? [['list'], ['github']] : [['list']],
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    acceptDownloads: true,
    trace: 'retain-on-failure',
  },
  projects: [
    { name: 'kurulum', testMatch: /kurulum\.e2e\.ts$/ },
    {
      name: 'masaustu',
      testIgnore: [/kurulum\.e2e\.ts$/, /telefon\.e2e\.ts$/, /izgara-buyuk\.e2e\.ts$/],
      dependencies: ['kurulum'],
      use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 900 }, storageState: join(GEC, 'oturum.json') },
    },
    {
      // Hız ölçümü (4× yavaş işlemci, kare p95) paralel yükte şişer (tek başına 18–21 ms, tarama yanında 76 ms):
      // masaüstü testleri BİTİNCE tek başına koşar.
      name: 'olcum',
      testMatch: /izgara-buyuk\.e2e\.ts$/,
      dependencies: ['masaustu'],
      use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 900 }, storageState: join(GEC, 'oturum.json') },
    },
    {
      name: 'telefon',
      testMatch: /telefon\.e2e\.ts$/,
      dependencies: ['kurulum'],
      use: { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, storageState: join(GEC, 'oturum.json') },
    },
  ],
  webServer: {
    command: `"${PYTHON}" e2e/sunucu_e2e.py "${join(GEC, 'db')}" ${PORT}`,
    cwd: resolve(BURASI, '..'),
    url: `http://127.0.0.1:${PORT}/app/`,
    reuseExistingServer: false,
    timeout: 120_000,
    stdout: 'pipe',
    stderr: 'pipe',
    env: { PYTHONIOENCODING: 'utf-8' },
  },
})
