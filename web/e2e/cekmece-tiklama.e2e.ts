import { expect, test } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { join } from 'node:path'

/**
 * Tur 35-D — tedarikçi çekmecesi › Ürünler: sessiz kesme yok + ürün tıklanır. 47 ürünlü uydurma tedarikçi
 * (urun47_tohum.py, test sonunda geri alınır): "10 / 47" → tabloyu sona kaydır → "47 / 47"; ürün satırı → ürün çekmecesi.
 */
type Tohum = { supplier_id: number; urun: number }
const db = () => join(process.env.E2E_GECICI ?? '.', 'db', 'procurement.db')
const tohum = (kip: 'ekle' | 'sil'): Tohum =>
  JSON.parse(execFileSync(process.env.E2E_PYTHON ?? 'python', [join(import.meta.dirname, 'urun47_tohum.py'), db(), kip]).toString()) as Tohum

let t: Tohum
test.beforeAll(() => {
  t = tohum('ekle')
})
test.afterAll(() => {
  tohum('sil')
})

// Tur 36-C: Ürünler sekmesi Toplamlı liste (Mesaj 25 K4) — ilk 20, tabloyu sona kaydırdıkça 20'şer; başlıkta "N / GERÇEK toplam"
test('tedarikçi → Ürünler → "20 / 47", kaydırınca 47; ürün tıkla → ürün çekmecesi', async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 })
  expect(t.urun).toBe(47)
  // Tur 61-G: işlemci yavaşken (tam koşu yükü) de ilk sayfadan sonra KENDİLİĞİNDEN yükleme yok. Eski kod her çizimde
  // sonraki sayfayı çekiyordu (TotalList "kısa içerik" ölçüsü sayfa kipinde hep doğruydu): ağ durulunca 47 / 47 olurdu.
  // Tur 62-C: yavaşlatma yalnız ÇEKMECE çizimini kapsar. Eskiden sayfa açılışından (500 satırlık tedarikçi listesi +
  // göstergeler) önce açılıyordu: makine de yüklüyken yanıtlar 1 sn'de gelse bile sayfa açılışının çizimi 10 sn'lik
  // bekleme penceresini yiyor, çekmece "Ürünler yükleniyor"da kalıyordu (62-B tam koşu izi). Sayfa önce yavaşlatmasız
  // açılır ve oturur; sonra yavaşlatılır ve çekmece uygulama içi gezinmeyle (yeniden yükleme yok) açılır.
  await page.goto('/app/tedarikciler')
  await expect(page.getByRole('grid').first()).toBeVisible()
  await page.waitForLoadState('networkidle')
  const cdp = await page.context().newCDPSession(page)
  await cdp.send('Emulation.setCPUThrottlingRate', { rate: 4 })
  const istekler: string[] = []
  page.on('request', (r) => {
    if (/\/api\/suppliers\/\d+\/urunler/.test(r.url())) istekler.push(r.url())
  })
  await page.evaluate((c) => {
    const u = new URL(location.href)
    u.searchParams.set('cekmece', c)
    history.pushState(history.state, '', u)
    dispatchEvent(new PopStateEvent('popstate', { state: history.state }))
  }, `tedarikci:${t.supplier_id}:urunler`)
  const grid = page.getByRole('grid', { name: 'Tedarikçinin ürünleri' })
  const liste = page.locator('section.dui-tlist').filter({ has: grid })
  await expect(liste).toContainText(/20\s*\/\s*47/)
  await page.waitForLoadState('networkidle')
  await expect(liste.locator('.dui-shead')).toContainText(/20\s*\/\s*47/)
  expect(istekler).toHaveLength(1)
  await cdp.send('Emulation.setCPUThrottlingRate', { rate: 1 })
  await expect(page.getByText(/kimliği bu uçta yok/)).toHaveCount(0)
  // kullanıcı kaydırması: GERÇEK tekerlek (çekmece gövdesi kayar; tablo kendi içinde dikey kaymaz — Mesaj 40)
  await grid.hover()
  await expect
    .poll(
      async () => {
        await page.mouse.wheel(0, 2000)
        return (await liste.textContent()) ?? ''
      },
      { timeout: 15000 },
    )
    .toMatch(/47\s*\/\s*47/)
  expect(istekler).toHaveLength(3) // offset 0, 20, 40 — her sayfa TEK kez
  await grid.locator('xpath=ancestor::*[contains(@class,"dui-drawer__body")]').evaluate((el) => el.scrollTo({ top: 0 }))
  // kimlik hücresi Varlık bağlantısı: adı tıklamak çekmeceyi açar (satırın geri kalanı K7 dar kipte ayrıntıyı açar)
  await grid.getByRole('button', { name: 'E2E 47U Urun 45', exact: true }).click()
  await expect(page).toHaveURL(/cekmece=urun%3A\d+/)
  await expect(page.locator('.dui-drawer h2').filter({ hasText: 'E2E 47U Urun 45' })).toBeVisible()
})

// Tur 36-C zinciri: tedarikçi → Ürünler → ürün → Tedarikçiler → tedarikçi (her adım çekmece yığınına eklenir)
test('zincir: tedarikçi → Ürünler → ürün → Tedarikçiler → tedarikçi', async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1000 })
  await page.goto(`/app/tedarikciler?cekmece=${encodeURIComponent(`tedarikci:${t.supplier_id}:urunler`)}`)
  const grid = page.getByRole('grid', { name: 'Tedarikçinin ürünleri' })
  await grid.getByRole('button', { name: 'E2E 47U Urun 45', exact: true }).click()
  await expect(page).toHaveURL(/cekmece=urun%3A\d+/)
  const urun = page.getByRole('dialog', { name: 'E2E 47U Urun 45' })
  await expect(urun).toBeVisible()
  // Özet: üst şerit + Sekmelerde dizini → Tedarikçiler
  await expect(urun.getByRole('group', { name: 'Ürün üst şerit' })).toBeVisible()
  await urun.getByRole('tab', { name: /Tedarikçiler/ }).click()
  const tgrid = urun.getByRole('grid', { name: 'Ürünün tedarikçileri' })
  await expect(tgrid).toBeVisible()
  await tgrid.locator('.dui-entity').first().click()
  // Ürünün tek tedarikçisi zincirin başındaki tedarikçidir = KÖK. Tur 37-P: kök yerinde kalır, ikinci yuvaya kopyası
  // açılmaz; adres değişmez (kök tedarikçi + ikinci yuvada ürün).
  await expect(page).toHaveURL(new RegExp(`cekmece=tedarikci%3A${t.supplier_id}(%3A[a-z]+)?&cekmece=urun%3A[0-9]+(%3A[a-z]+)?$`))
  const ted = page.getByRole('dialog', { name: 'E2E Tedarikci 47U' })
  await expect(ted).toBeVisible()
  await expect(ted.getByRole('tablist', { name: 'Çekmece sekmeleri' })).toBeVisible()
  await expect(page.locator('.dui-drawer')).toHaveCount(2)
})
