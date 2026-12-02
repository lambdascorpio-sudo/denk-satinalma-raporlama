import { expect, test } from '@playwright/test'
import { join } from 'node:path'
import { ADMIN } from './yardimci'

// Giriş bir kez yapılır; oturum çerezi diğer projelere storageState ile geçer.
test('yönetici girişi → oturum kaydı', async ({ request }) => {
  const r = await request.post('/api/auth/login', { data: { username: ADMIN.kullanici, password: ADMIN.sifre } })
  expect(r.status()).toBe(200)
  await request.storageState({ path: join(process.env.E2E_GECICI ?? '.', 'oturum.json') })
})
