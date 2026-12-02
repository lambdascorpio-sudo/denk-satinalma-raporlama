import { expect, test } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { join } from 'node:path'
import { ortusmeler } from './yardimci'

/**
 * Tur 31-B (Mesaj 21): Ekip sayfası → rol değiştir → satır → kişi çekmecesi → İşler'den sipariş çekmecesi (yan yana)
 * → Ayarlar › Kişi eşleme birleştir / geri al. Tohum UYDURMA (ekip_tohum.py), test sonunda geri alınır.
 */
const db = () => join(process.env.E2E_GECICI ?? '.', 'db', 'procurement.db')
const tohum = (kip: 'ekle' | 'sil') =>
  JSON.parse(execFileSync(process.env.E2E_PYTHON ?? 'python', [join(import.meta.dirname, 'ekip_tohum.py'), db(), kip]).toString()) as { kisi: number; siparis: number }

test.beforeAll(() => {
  expect(tohum('ekle').siparis).toBe(60)
})
test.afterAll(() => {
  tohum('sil')
})

test('Ekip: rol → satır → kişi çekmecesi → İşler → sipariş çekmecesi zinciri', async ({ page }) => {
  // tasarım C 1920: kişi + sipariş çekmecesi yan yana sığar (Tur 37-N: 1333/1366/1440'ta da yan yana; aşağıdaki test)
  await page.setViewportSize({ width: 1920, height: 1080 })
  await page.goto('/app/ekip')
  const tablo = page.getByRole('grid', { name: /Kişiler/ })
  await expect(tablo).toBeVisible()
  // varsayılan sıra hacim: 24 · 24 · 8 sipariş; 8 kayıtlı kişi az veri (eşik 20)
  await expect(tablo.getByTestId('kisi-ad').first()).toHaveText(/Deneme Kurt|Ornek Satinalmaci/)
  await expect(tablo.getByText('az veri')).toHaveCount(1)
  // 3 kişi < ekip eşiği 5 → medyan çizgisi yok
  await expect(page.getByText(/kişiden az · medyan çizgisi yok/)).toBeVisible()
  await expect(tablo.getByTestId('konum-isareti')).toHaveCount(0)
  await expect(page.getByText(/olası tekrarlı ad/)).toBeVisible()

  // rol değiştir: talepçi (e2e tohumunda talep yok → sakin boş durum) ve geri
  // rol seçimi sayfa sekmelerinde (Tabs "Rol")
  const roller = page.getByRole('tablist', { name: 'Rol' })
  await roller.getByRole('tab', { name: /^Talepçi/ }).click()
  await expect(page).toHaveURL(/rol=talepci/)
  await expect(tablo).toHaveCount(0)
  await roller.getByRole('tab', { name: /^Satınalmacı/ }).click()
  await expect(tablo).toBeVisible()

  await tablo.getByTestId('kisi-ad').filter({ hasText: 'Deneme Kurt' }).click()
  const sekmeler = page.getByRole('tablist', { name: 'Kişi sekmeleri' })
  await expect(sekmeler).toBeVisible()
  // Tur 36-D (m25-kisi-r): Özet · 12 ay · İşler · Portföy · Süreç (dar çekmecede fazlası "Diğer" menüsünde)
  await expect(page.getByTestId('kisi-cekmece').getByRole('group', { name: 'Kişi şeridi' })).toBeVisible()
  await sekmeler.getByRole('tab', { name: /12 ay/ }).click()
  await expect(page.getByTestId('kisi-12ay').locator('svg.dui-line').first()).toBeVisible()
  await sekmeler.getByRole('tab', { name: /İşler/ }).click()
  // gerçek toplam rozet + liste başlığında (sessiz 50 kesme yok)
  const toplam = ((await sekmeler.getByRole('tab', { name: /İşler/ }).textContent()) ?? '').replace(/\D/g, '')
  expect(Number(toplam)).toBeGreaterThan(0)
  await expect(page.getByTestId('kisi-isler')).toContainText(`/ ${toplam}`)
  const isler = page.getByRole('grid', { name: 'Kişinin işleri' })
  await expect(isler).toBeVisible()
  await isler.getByRole('button', { name: /E2E-SIP-/ }).first().click()
  await expect(page).toHaveURL(/cekmece=siparis/)
  // kişi çekmecesi açık kalır; sipariş çekmecesi yanına açılır
  await expect(sekmeler).toBeVisible()
  await expect(page.locator('.dui-drawer')).toHaveCount(2)
})

for (const [w, h] of [
  [1333, 800],
  [1366, 768],
  [1440, 900],
] as const) {
  test(`Tur 34-A/37-E/37-N: ${w}×${h} — kişi çekmecesi (sayfa çekmecesi) + sipariş YAN YANA 560 + 560 (dock yok, sıkışma yok), örtüşme yok`, async ({ page }) => {
    await page.setViewportSize({ width: w, height: h })
    await page.goto('/app/ekip')
    const tablo = page.getByRole('grid', { name: /Kişiler/ })
    await expect(tablo).toBeVisible()
    await tablo.getByTestId('kisi-ad').filter({ hasText: 'Deneme Kurt' }).click()
    const sekmeler = page.getByRole('tablist', { name: 'Kişi sekmeleri' })
    await sekmeler.getByRole('tab', { name: /İşler/ }).click()
    await page.getByRole('grid', { name: 'Kişinin işleri' }).getByRole('button', { name: /E2E-SIP-/ }).first().click()
    await expect(page).toHaveURL(/cekmece=siparis/)
    // Tur 37-N: ortak genişlik 560; 2 × 560 pencereye sığar → ikisi yan yana (sayfa payı w − 1120), dock yok
    await expect(page.locator('.dui-drawer')).toHaveCount(2)
    await expect(page.getByRole('region', { name: 'Küçültülen çekmeceler' })).toBeHidden()
    expect(await page.locator('.dui-drawer').evaluateAll((els) => els.map((e) => Math.round(e.getBoundingClientRect().width)))).toEqual([560, 560])
    expect(await ortusmeler(page, w - 1120)).toEqual({ adet: 2, hatalar: [] })
  })
}

test('Ayarlar › Kişi eşleme: birleştir → geri al', async ({ page }) => {
  await page.goto('/app/ayarlar?bolum=kisi-esleme')
  // Mesaj 38: ad birleştirmenin tek yeri Veri düzeltme › Benzer adlar › Tür: Kişi; Kişi eşleme oraya yönlendirir
  await page.getByTestId('kisi-tek-yer').getByRole('link', { name: 'Veri düzeltme › Benzer adlar' }).click()
  await page.getByRole('radiogroup', { name: 'Küme türü' }).getByRole('radio', { name: /^Kişi/ }).click()
  const oneri = page.getByTestId('esleme-oneri').first()
  await expect(oneri).toBeVisible()
  await expect(oneri).toContainText('DKURT')
  await oneri.getByRole('button', { name: 'Birleştir' }).click()
  const geri = page.getByRole('button', { name: 'Geri al' }).first()
  await expect(geri).toBeVisible()
  await expect(page.getByText(/yazım birleşti/)).toBeVisible()
  await geri.click()
  await expect(page.getByTestId('esleme-oneri').first()).toContainText('DKURT')
})
