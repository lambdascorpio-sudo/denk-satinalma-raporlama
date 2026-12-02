import { expect, test, type Page } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { mkdirSync } from 'node:fs'
import { join } from 'node:path'

/**
 * m29a (Mesaj 29 · m29-teklif-sartlar): teklif karşılaştırma pop-up'ında "Ticari şartlar" bloğu + Sırala; teklif grubu
 * çekmecesinde fiyat → toplam maliyet ve "Ticari şartlar" sekmesi; Bulgular kanıtı. Tohum UYDURMA (teklif_tohum.py +
 * yükleme tipi), test sonunda geri alınır. E2E_EKRAN verilirse 1280 / 390 · açık / koyu ekran görüntüsü yazılır.
 */
type Tohum = { order_id: number }
const db = () => join(process.env.E2E_GECICI ?? '.', 'db', 'procurement.db')
const py = (args: string[]) => execFileSync(process.env.E2E_PYTHON ?? 'python', args).toString()
const tohum = (kip: 'ekle' | 'sil'): Tohum => JSON.parse(py([join(import.meta.dirname, 'teklif_tohum.py'), db(), kip])) as Tohum
// seçilen (TRY) nakliye dahil · USD (fiyatta en ucuz) nakliye hariç · EUR kargo; ödeme koşulu ve teslim günü kısmen
const SARTLAR = `
import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
for pb, yt, ok, gun in (("TRY", "nakliye_dahil", "60 GÜN", 14), ("USD", "nakliye_haric", "30 GÜN", None), ("EUR", "kargo", None, None)):
    c.execute("UPDATE quotes SET yukleme_tipi = ?, odeme_kosulu = ?, teslim_gunu = ? WHERE rfq_key = 'E2E-RFQ-30B' AND currency = ?", (yt, ok, gun, pb))
# teklif grubu E2E-TLP-001 (ortak tohum): en ucuz Tedarikci 01 nakliye hariç, diğeri dahil — afterAll'da NULL'a döner
c.execute("UPDATE quotes SET yukleme_tipi = CASE WHEN supplier_id = (SELECT id FROM suppliers WHERE name = 'E2E Tedarikci 01') THEN 'nakliye_haric' ELSE 'nakliye_dahil' END, odeme_kosulu = CASE WHEN supplier_id = (SELECT id FROM suppliers WHERE name = 'E2E Tedarikci 01') THEN '30 GÜN' ELSE '60 GÜN' END WHERE internal_req_no = 'E2E-TLP-001'")
c.commit()
`
const GERI = `
import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
c.execute("UPDATE quotes SET yukleme_tipi = NULL, odeme_kosulu = NULL WHERE internal_req_no = 'E2E-TLP-001'")
c.commit()
`
const EKRAN = process.env.E2E_EKRAN
async function ekran(p: Page, ad: string): Promise<void> {
  if (!EKRAN) return
  mkdirSync(EKRAN, { recursive: true })
  await p.screenshot({ path: join(EKRAN, `${ad}.png`), fullPage: false })
}
async function tema(p: Page, t: 'acik' | 'koyu') {
  await p.evaluate((x) => (document.documentElement.dataset.tema = x), t)
}

let t: Tohum
test.beforeAll(() => {
  t = tohum('ekle')
  py(['-c', SARTLAR, db()])
})
test.afterAll(() => {
  tohum('sil')
  py(['-c', GERI, db()])
})

const popup = (p: Page) => p.getByTestId('teklif-karsilastirma')

test('pop-up: Ticari şartlar bloğu fiyatın altında, bilinmeyen taralı, Sırala: Toplam maliyet', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 })
  await page.goto(`/app/siparisler?cekmece=${encodeURIComponent(`siparis:${t.order_id}:teklifler`)}`)
  await page.getByTestId('karsilastirmayi-goster').click()
  await expect(popup(page)).toBeVisible()
  await expect(page.getByTestId('tk-ticari-bas')).toContainText('yükleme tipi 3 / 3')
  await expect(page.getByTestId('tk-yukleme-tipi')).toHaveText(['Nakliye hariç', 'Nakliye dahil', 'Kargo'])
  // EUR sütunu kur şüpheli: yükleme tipi (Kargo) yine yazılır; Ödeme şekli / Teslim şekli her sütunda taralı
  await expect(popup(page).locator('.dui-pivot__bos--tarali').first()).toBeVisible()
  await expect(page.getByTestId('tk-ticari-cumle')).toContainText('toplam maliyeti bilinmiyor')
  await expect(page.getByTestId('tk-sutun-etiket').first()).toHaveText('En ucuz fiyat')
  await page.getByTestId('tk-tablo').locator('tfoot').scrollIntoViewIfNeeded()
  await ekran(page, '1280-acik-popup')
  await tema(page, 'koyu')
  await ekran(page, '1280-koyu-popup')
  await tema(page, 'acik')
  await page.getByTestId('tk-sirala').getByRole('radio', { name: 'Toplam maliyet' }).click()
  // toplam sırası sunucudan: yalnız seçilenin (nakliye dahil) toplamı bilinir → ilk o; bilinmeyen ve kur şüpheli sonda
  await expect(page.getByTestId('tk-sutun-ad').first()).toHaveText('E2E Tedarikci 04')
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(page.getByTestId('tk-ticari-kartlar')).toBeVisible()
  await page.getByTestId('tk-ticari-kartlar').scrollIntoViewIfNeeded()
  await ekran(page, '390-acik-popup')
  await tema(page, 'koyu')
  await ekran(page, '390-koyu-popup')
})

test('teklif grubu çekmecesi: fiyat → toplam maliyet ve Ticari şartlar sekmesi', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 })
  const r = await page.request.get('/api/quotes/comparisons')
  const gruplar = ((await r.json()) as { data: { key: string; winner: unknown }[] }).data
  const g = gruplar.find((x) => x.winner) ?? gruplar[0]
  expect(g).toBeTruthy()
  await page.goto(`/app/teklifler?grup=${encodeURIComponent(g!.key)}`)
  const cek = page.getByTestId('teklif-grubu')
  await expect(cek).toBeVisible()
  await expect(cek.getByText('Nakliye bedeli')).toBeVisible()
  await ekran(page, '1280-acik-grup-ozet')
  await page.getByRole('tab', { name: /^Ticari şartlar/ }).click()
  await expect(page.getByTestId('grup-sart-tablosu')).toBeVisible()
  await ekran(page, '1280-acik-grup-sartlar')
  await tema(page, 'koyu')
  await ekran(page, '1280-koyu-grup-sartlar')
  await page.setViewportSize({ width: 390, height: 844 })
  await ekran(page, '390-koyu-grup-sartlar')
  await tema(page, 'acik')
  await ekran(page, '390-acik-grup-sartlar')
})

test('Bulgular: En ucuz teklif seçilmedi iki sayı (varsa)', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 })
  const v = (await (await page.request.get('/api/bulgular/')).json()) as { items: { kural: string; hesap: string; toplam_maliyet?: unknown }[] }
  const b = v.items.find((x) => x.kural === 'en-ucuz-teklif')
  expect(b).toBeTruthy()
  if (b!.hesap !== 'bulgu') return // e2e tohumunda bulgu yoksa ekran yok — sayı uydurulmaz
  expect(b!.toplam_maliyet).toBeTruthy()
  await page.goto('/app/bulgular')
  await page.getByText('En ucuz teklif seçilmedi · kalem').first().click()
  await expect(page.getByTestId('bulgu-toplam-maliyet')).toBeVisible()
  await ekran(page, '1280-acik-bulgu')
  await tema(page, 'koyu')
  await ekran(page, '1280-koyu-bulgu')
  await page.setViewportSize({ width: 390, height: 844 })
  await ekran(page, '390-koyu-bulgu')
  await tema(page, 'acik')
  await ekran(page, '390-acik-bulgu')
})
