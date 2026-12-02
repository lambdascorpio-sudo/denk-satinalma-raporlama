import { expect, test, type Page } from '@playwright/test'
import { essiz } from './yardimci'

// Tur 41 — Mesaj 31 rapor sihirbazı uçtan uca: masaüstü 1440 (ray, 6 adım, kaydet → Paylaş/Zamanla, Gelişmiş görünüm
// iki yönlü) ve telefon 390 (kart seçimi ilerler, alt çubuk, Excel cepte, Gelişmiş görünüm "masaüstünde açın").
// Uydurma veri: e2e/sunucu_e2e.py.

const soru = (p: Page) => p.getByTestId('sihirbaz-soru')
const ileri = (p: Page) => p.getByTestId('rapor-sihirbazi').getByRole('button', { name: 'İleri' }).click()
// Mesaj 31 karar 12: sihirbaz ekranlarında teknik ad yok. Liste src/pages/raporlar/sihirbaz.ts YASAK_KELIMELER ile aynı
// (e2e Node'da koşar; ui/ css içe aktarımı yüzünden modül buraya alınmaz).
const YASAK = ['taban', 'kayıt türü', 'ölçü', 'boyut', 'pivot', 'ç1', 'ç2', 'alan süzgeci', 'tanım', 'beyaz liste', 'additive', 'kapsam dışı']
const yasakBul = (metin: string) => YASAK.filter((w) => new RegExp(String.raw`(^|[^\p{L}\p{N}])` + w, 'u').test(metin.toLocaleLowerCase('tr-TR').replace(/ölçü birim/gu, 'birim')))  // "ölçü birimi" serbest (Tur 43)
async function yasakYok(p: Page, yer: string, testId = 'rapor-sihirbazi') {
  const metin = await p.getByTestId(testId).innerText()
  const satirlar = metin.split('\n').filter((s) => yasakBul(s).length > 0)
  expect(yasakBul(metin), `yasak kelime · ${yer} · ${satirlar.join(' ¦ ')}`).toEqual([])
}

/** Excel eylemi hazır ve satır sayılı (Mesaj 39/Tur 56: adı hep "Excel", sayı ipucunda; masaüstünde "⋯" menüsünde,
 *  telefonda "Eylemler" alt sayfasında). Menüyü açıp öğeyi doğrular, sonra kapatır. */
async function excelSayiliHazir(p: Page): Promise<void> {
  const oge = p.locator('[data-eylem=excel]').filter({ visible: true }).first()
  const acicilar = p.locator('button.dui-vmenu__trigger').or(p.getByRole('button', { name: 'Eylemler', exact: true }))
  let bulundu = await oge.isVisible()
  for (const t of bulundu ? [] : await acicilar.filter({ visible: true }).all()) {
    await t.click()
    if (await oge.waitFor({ timeout: 1_000 }).then(() => true, () => false)) {
      bulundu = true
      break
    }
    await p.keyboard.press('Escape')
  }
  expect(bulundu, 'Excel eylemi yok').toBe(true)
  await expect(oge).not.toHaveAttribute('data-kilitli', 'true')
  await expect(oge).toHaveAttribute('title', /^[\d.]+ satır$/)
  await p.keyboard.press('Escape')
  await expect(oge).toBeHidden()
}

// Tur 62-B (BORC B12): kaydedilen rapor vakaya özgü adla yazılır ve vaka sonunda (kırmızı da olsa) silinir — sabit ad
// tekrar koşusunda ikinci "Sihirbaz e2e" kaydı bırakıyordu.
let raporId: string | null = null
test.afterEach(async ({ page }) => {
  if (raporId) expect((await page.request.delete(`/api/raporlar/${raporId}`)).status()).toBe(200)
  raporId = null
})

test('masaüstü: Kendim kurayım → 6 adım → önizleme → kaydet → Paylaş/Zamanla; Gelişmiş görünüm aynı rapor', async ({ page }) => {
  await page.goto('/app/raporlar/yeni')
  await expect(soru(page)).toContainText('Ne öğrenmek istiyorsun?')
  await expect(page.getByRole('navigation', { name: 'Adımlar' })).toBeVisible()
  await yasakYok(page, 'adım 1')
  await page.getByTestId('sihirbaz-kendim').click()
  await expect(soru(page)).toContainText('Neyin raporu?')
  await page.getByTestId('sihirbaz-tur-tedarikci').click()
  await expect(page.getByTestId('rapor-cumlesi')).toHaveText('Tedarikçilere göre')
  await expect(page.getByTestId('sihirbaz-canli-sayi')).toContainText(/Bu seçimle \d+ tedarikçi/)
  await yasakYok(page, 'adım 2')
  await ileri(page)
  await expect(soru(page)).toContainText('Hangi dönem?')
  await page.getByRole('radio', { name: 'Tüm dönem' }).click()
  await page.getByTestId('sihirbaz-daralt').locator('summary').click()
  await yasakYok(page, 'adım 3 (Daralt açık)')
  await ileri(page)
  await expect(soru(page)).toContainText('Ne görmek istiyorsun?')
  await yasakYok(page, 'adım 4')
  await page.getByTestId('sihirbaz-sayi-siparis_sayisi').click()
  await expect(page.getByTestId('rapor-cumlesi')).toContainText('harcama ve sipariş sayısı')
  await ileri(page)
  await expect(soru(page)).toContainText('Nasıl gösterelim?')
  await yasakYok(page, 'adım 5')
  await ileri(page)
  await expect(soru(page)).toContainText('Önizleme ve kaydet')
  const tablo = page.getByRole('table', { name: 'Rapor tablosu' })
  await expect(tablo).toBeVisible()
  await yasakYok(page, 'adım 6')
  await expect.poll(() => tablo.locator('tbody tr').count()).toBeGreaterThan(0) // tablo önce boş gövdeyle çizilir; satırlar yanıtla gelir
  await excelSayiliHazir(page)
  // kaydet → kayıtlı rapor: Paylaş ve Zamanla açılır
  await page.locator('button[data-eylem=kaydet]').click() // Mesaj 39: sayfanın eylem çubuğundaki Kaydet
  const dlg = page.getByRole('dialog')
  await dlg.getByRole('textbox', { name: 'Rapor adı' }).fill(`Sihirbaz e2e ${essiz()}`)
  await dlg.getByRole('button', { name: 'Yeni kaydet' }).click()
  await expect(page).toHaveURL(/\/raporlar\/\d+/)
  raporId = new URL(page.url()).pathname.match(/\/raporlar\/(\d+)/)![1]!
  await expect(page.getByRole('button', { name: 'Paylaş' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Zamanla' })).toBeVisible()
  // Gelişmiş görünüm: aynı rapor nesnesi; geri dönünce 6 adım dolu
  await page.getByRole('radio', { name: 'Gelişmiş görünüm' }).click()
  await expect(page.getByRole('combobox', { name: 'Neyin raporu' })).toHaveValue('tedarikci')
  for (const ad of ['Kaynak ve dönem', 'Sayılar ve gösterim']) expect(yasakBul(await page.getByRole('complementary', { name: ad }).innerText()), `yasak kelime · Gelişmiş ${ad}`).toEqual([])
  await expect(page.getByRole('checkbox', { name: 'Sipariş sayısı' })).toBeChecked()
  await page.getByRole('radio', { name: 'Sihirbaz' }).click()
  await expect(page.getByRole('navigation', { name: 'Adımlar' })).toContainText('Harcama · Sipariş sayısı')
})

test.describe('telefon 390', () => {
  test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })

  test('tam akış: kart seçimi ilerler, alt çubuk, önizleme + Excel cepte; taşma yok; Gelişmiş görünüm masaüstünde', async ({ page }) => {
    await page.goto('/app/raporlar/yeni')
    await expect(page.getByRole('group', { name: 'Adım 1 / 6' })).toBeVisible()
    await yasakYok(page, 'telefon adım 1')
    await page.getByTestId('sihirbaz-kendim').click()
    await expect(page.getByRole('group', { name: 'Adım 2 / 6' })).toBeVisible()
    await yasakYok(page, 'telefon adım 2')
    await page.getByTestId('sihirbaz-tur-firma').click()
    // karar 6: telefonda kart seçimi bir sonraki adıma geçer
    await expect(page.getByRole('group', { name: 'Adım 3 / 6' })).toBeVisible()
    await expect(page.getByTestId('rapor-cumlesi')).toContainText('Firmalara göre')
    await yasakYok(page, 'telefon adım 3')
    await page.getByRole('radio', { name: 'Tüm dönem' }).click()
    await page.getByTestId('rapor-sihirbazi').getByRole('button', { name: 'Önizle' }).click()
    await expect(page.getByRole('group', { name: 'Adım 6 / 6' })).toBeVisible()
    await expect(page.getByRole('table', { name: 'Rapor tablosu' })).toBeVisible()
    await excelSayiliHazir(page)
    await yasakYok(page, 'telefon adım 6')
    const tasma = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
    expect(tasma).toBeLessThanOrEqual(1)
    // dokunma hedefi: alt çubuk düğmeleri ≥ 44 px
    const kutu = await page.getByTestId('rapor-sihirbazi').getByRole('button', { name: 'Bitir' }).boundingBox()
    expect(kutu?.height ?? 0).toBeGreaterThanOrEqual(44)
    await expect(page.getByRole('radio', { name: 'Gelişmiş görünüm' })).toHaveCount(0)
    await page.goto('/app/raporlar/yeni?gorunum=gelismis')
    await expect(page.getByText('Gelişmiş görünüm masaüstünde açın')).toBeVisible()
  })
})
