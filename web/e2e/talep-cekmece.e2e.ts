import { expect, test } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { join } from 'node:path'

/**
 * Tur 36-B: sipariş çekmecesi → Özet "Talep no" (Varlık bağlantısı) → talep çekmecesi (zincirde) → Siparişler sekmesi →
 * bağlı sipariş → sipariş çekmecesi. Tohum UYDURMA (talep_tohum.py), test sonunda geri alınır; ortak tohum değişmez.
 */
const db = () => join(process.env.E2E_GECICI ?? '.', 'db', 'procurement.db')
// Tur 62-C: talep no bu dosyaya özel (yetki-ekran-uclari kendi no'sunu kullanır — eşzamanlı koşuda tohum silinmesin)
const TALEP_NO = 'E2E-TALEP-36B'
const tohum = (kip: 'ekle' | 'sil') =>
  JSON.parse(execFileSync(process.env.E2E_PYTHON ?? 'python', [join(import.meta.dirname, 'talep_tohum.py'), db(), kip, TALEP_NO, 'bagla']).toString()) as {
    siparis: number
    siparis_no: string
    talep: number | null
    talep_no: string
  }

let t: ReturnType<typeof tohum>
test.beforeAll(() => {
  t = tohum('ekle')
  expect(t.talep).not.toBeNull()
})
test.afterAll(() => {
  tohum('sil')
})

test('sipariş → talep no → talep çekmecesi → bağlı sipariş', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 900 })
  await page.goto(`/app/siparisler?cekmece=${encodeURIComponent(`siparis:${t.siparis}`)}`)
  const nolar = page.getByTestId('talep-nolari')
  await expect(nolar).toBeVisible()
  await nolar.getByRole('button', { name: t.talep_no }).click()
  await expect(page).toHaveURL(new RegExp(`cekmece=talep%3A${t.talep}`))

  const talep = page.locator('.dui-drawer').filter({ has: page.locator('h2.dui-drawer__title', { hasText: `Talep ${t.talep_no}` }) })
  await expect(talep).toBeVisible()
  await expect(talep.locator('.dui-drawer__tur')).toContainText('Talep')
  // Özet: durum ve onay her zaman veri yok; süreç satırı talep tarihinden
  await expect(talep.getByTestId('talep-surec')).toContainText('Talep')
  await talep.getByRole('tab', { name: /Siparişler/ }).click()
  const blok = talep.getByTestId('talep-siparisler')
  await expect(blok).toBeVisible()
  await blok.getByRole('button', { name: t.siparis_no }).first().click()
  // aynı sipariş zaten yığında: çekmece yöneticisi onu yeniden açar/öne alır (yığında tek kopya) — URL'de sipariş katmanı var
  await expect(page).toHaveURL(new RegExp(`cekmece=siparis%3A${t.siparis}`))
  await expect(page.locator('h2.dui-drawer__title', { hasText: t.siparis_no })).toBeVisible()
})
