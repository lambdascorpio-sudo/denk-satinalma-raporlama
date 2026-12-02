import { expect, test } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { join } from 'node:path'

// Tur 42 K1: dönem özeti geçen çeyrekle Raporlarım'a KAYAN çeyrek olarak kaydedilir ve aynı parametrelerle açılır;
// parçalı alım ve teslim süresi raporları parametreleriyle açılır (Dayanak'ta yazılı). Tohum UYDURMA (donem_tohum.py),
// test sonunda geri alınır.
const db = () => join(process.env.E2E_GECICI ?? '.', 'db', 'procurement.db')
const tohum = (kip: 'ekle' | 'sil') => execFileSync(process.env.E2E_PYTHON ?? 'python', [join(import.meta.dirname, 'donem_tohum.py'), db(), kip])

function gecenCeyrek() {
  const b = new Date()
  const q = Math.floor(b.getMonth() / 3)
  const yil = q === 0 ? b.getFullYear() - 1 : b.getFullYear()
  const n = q === 0 ? 4 : q
  const ay = (n - 1) * 3 + 1
  const son = [31, 30, 30, 31][n - 1]
  const iki = (x: number) => String(x).padStart(2, '0')
  return { bas: `${yil}-${iki(ay)}-01`, bit: `${yil}-${iki(ay + 2)}-${son}` }
}

test.beforeAll(() => {
  tohum('ekle')
})
test.afterAll(() => {
  tohum('sil')
})

// Tur 62-B (BORC B12): vakanın kaydettiği rapor vaka sonunda (kırmızı da olsa) silinir — Raporlarım'da birikmez.
let kayitAdi: string | null = null
test.afterEach(async ({ page }) => {
  if (!kayitAdi) return
  const r = (await (await page.request.get('/api/raporlar')).json()) as { id: number; name: string }[]
  for (const x of r.filter((y) => y.name === kayitAdi)) expect((await page.request.delete(`/api/raporlar/${x.id}`)).status()).toBe(200)
  kayitAdi = null
})

test('dönem özeti → Raporlarım’a kayan "Geçen çeyrek" kaydı → aynı parametrelerle açılır', async ({ page }) => {
  const c = gecenCeyrek()
  const ad = `K1 geçen çeyrek ${Date.now()}`
  kayitAdi = ad
  await page.goto(`/app/raporlar/hazir/donem-ozeti?bas=${c.bas}&bit=${c.bit}&n=5`)
  await expect(page.getByTestId('rapor-cevap')).toBeVisible()
  // Tur 52+: kaydetme sayfa eylem çubuğunun "Kaydet" eylemi (ipucu "Raporlarım’a kaydet")
  await page.locator('button[data-eylem=kaydet][title="Raporlarım’a kaydet"]').click()
  const d = page.getByTestId('hazir-kaydet')
  await expect(d.getByRole('combobox', { name: 'Kayıt dönemi' })).toHaveValue('kayan')
  await d.getByLabel('Rapor adı').fill(ad)
  await page.getByRole('dialog').getByRole('button', { name: 'Kaydet', exact: true }).click()
  await expect(page.getByText('Kaydedildi')).toBeVisible()
  await page.getByRole('button', { name: 'Tamam' }).click()
  await page.goto('/app/raporlar')
  // kütüphane "Tümü" görünümünde kayıtlı raporları listelemez
  const benim = page.getByRole('radio', { name: 'Raporlarım', exact: true })
  await benim.click()
  await expect(benim).toBeChecked()
  const bag = page.getByRole('link', { name: ad })
  await expect(bag).toBeVisible()
  // Tur 50-B: kütüphane satırı bütünüyle bağlantı; tür ve kayan dönem satırın açıklamasında ("Hazır rapor · Geçen çeyrek · Benim")
  await expect(bag).toContainText(`${ad}Hazır rapor · Geçen çeyrek ·`)
  await bag.click()
  await expect(page).toHaveURL(new RegExp(`/raporlar/hazir/donem-ozeti\\?.*bas=${c.bas}&bit=${c.bit}.*n=5`))
  await expect(page.getByLabel('İlk N ürün')).toHaveValue('5')
  await expect(page.getByTestId('rapor-parametreler')).toContainText('İlk N ürün: 5')
})

test('parçalı alım: pencere / en az sipariş adreste ve Dayanak’ta; teslim süresi kırılımı', async ({ page }) => {
  await page.goto('/app/raporlar/hazir/parcali-alim')
  await expect(page.getByTestId('rapor-cevap')).toBeVisible()
  await expect(page.getByTestId('rapor-parametreler')).toContainText('Pencere (gün): 7 · Pencerede en az sipariş: 2')
  const gun = page.getByLabel('Pencere (gün)')
  await gun.fill('30')
  await gun.press('Enter')
  await expect(page).toHaveURL(/gun=30/)
  await expect(page.getByTestId('rapor-parametreler')).toContainText('Pencere (gün): 30')
  await expect(page.getByTestId('rapor-parametreler')).toContainText('30 günlük pencerede en az 2 sipariş')
  await page.goto('/app/raporlar/hazir/teslim-sozu')
  await expect(page.getByTestId('rapor-cevap')).toBeVisible()
  await page.getByRole('combobox', { name: 'Kırılım' }).selectOption('urun')
  await expect(page).toHaveURL(/kirilim=urun/)
  await expect(page.getByTestId('rapor-parametreler')).toContainText('Kırılım: Ürün')
})
