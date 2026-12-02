import { expect, test, type Locator, type Page } from '@playwright/test'
import { ac, ortusmeler, satiraTikla } from './yardimci'

/**
 * Tur 36-A — çekmece iskeleti K1 (Mesaj 25 "yükseklik kilidi"): çekmece pencere yüksekliğinde; başlık (tür, ad, kapsam)
 * ve sekme çubuğu SABİT, yalnız gövde (sekme içi) kayar; sayfa kaymaz. 1366 ve 390'da. Dock örtmez (35-A detektörü).
 */

async function kutu(l: Locator) {
  const b = await l.boundingBox()
  expect(b).not.toBeNull()
  return b!
}

async function iskeletKilitli(page: Page, w: number, h: number, yol = '/app/urunler') {
  // liste masaüstü genişliğinde açılır (telefonda liste kart düzenindedir), çekmece açıkken pencere hedef boya iner
  await page.setViewportSize({ width: 1366, height: 768 })
  await ac(page, yol, 1)
  await satiraTikla(page, 0)
  const ck = page.locator('.dui-drawer').first()
  await expect(ck).toBeVisible()
  await expect(ck.locator('h2.dui-drawer__title')).not.toHaveText(/#\d+$/)
  await page.setViewportSize({ width: w, height: h })
  await expect(ck).toBeVisible()
  await expect(ck.locator('.dui-drawer__tur')).toBeVisible()
  const govde = ck.locator('.dui-drawer__body')
  const sekmeler = ck.getByRole('tablist', { name: 'Çekmece sekmeleri' })
  await expect(sekmeler).toBeVisible()

  // çekmece pencere yüksekliğinde (taşmaz)
  const c = await kutu(ck)
  expect(Math.round(c.y)).toBeGreaterThanOrEqual(0)
  expect(Math.round(c.y + c.height)).toBeLessThanOrEqual(h)
  // gövde kayabiliyor olmalı (içerik pencereden uzun) — yoksa sınama anlamsız
  await expect.poll(() => govde.evaluate((e) => e.scrollHeight - e.clientHeight)).toBeGreaterThan(50)

  const baslikOnce = await kutu(ck.locator('h2.dui-drawer__title'))
  const sekmeOnce = await kutu(sekmeler)
  const sayfaOnce = await page.evaluate(() => document.scrollingElement?.scrollTop ?? 0)
  await govde.evaluate((e) => {
    e.scrollTop = e.scrollHeight
  })
  await expect.poll(() => govde.evaluate((e) => e.scrollTop)).toBeGreaterThan(50)
  // başlık ve sekme çubuğu yerinde; sayfa kaymadı
  const baslikSonra = await kutu(ck.locator('h2.dui-drawer__title'))
  const sekmeSonra = await kutu(sekmeler)
  expect(Math.round(baslikSonra.y)).toBe(Math.round(baslikOnce.y))
  expect(Math.round(sekmeSonra.y)).toBe(Math.round(sekmeOnce.y))
  expect(await page.evaluate(() => document.scrollingElement?.scrollTop ?? 0)).toBe(sayfaOnce)
  // gövde başlığın/sekmenin altında başlar, çekmecenin içinde biter
  const g = await kutu(govde)
  expect(g.y).toBeGreaterThanOrEqual(sekmeSonra.y + sekmeSonra.height - 1)
  expect(Math.round(g.y + g.height)).toBeLessThanOrEqual(Math.round(c.y + c.height))
  // açık sekme her zaman çubukta görünür
  await expect(sekmeler.getByRole('tab', { selected: true })).toBeVisible()
  // telefonda çekmece tam ekrandır (sayfa payı yok) → yalnız dock örtüşmesi sayılır (cekmece-duzeni ile aynı)
  const hatalar = (await ortusmeler(page)).hatalar
  expect(w < 768 ? hatalar.filter((x) => x.startsWith('dock')) : hatalar).toEqual([])
  return { ck, sekmeler }
}

test('Tur 36-A K1: 1366 — başlık + sekme sabit, yalnız gövde kayar', async ({ page }) => {
  await iskeletKilitli(page, 1366, 768)
})

test('Tur 36-A K1/K6: 390 — başlık + sekme sabit, yalnız gövde kayar; 390 ve 320 — sığmayan sekme "Diğer" menüsünde', async ({ page }) => {
  const { ck, sekmeler } = await iskeletKilitli(page, 390, 844, '/app/siparisler')
  // sekme çubuğu yatay taşmaz (sığmayanlar menüde)
  expect(await sekmeler.evaluate((e) => e.scrollWidth - e.clientWidth)).toBeLessThanOrEqual(1)
  // Tur 36-B2: Mesaj 25 r2 sipariş sekmeleri (Özet · Kalemler · Süreç · Teklifler · Tedarikçi geçmişi) 390'da SIĞMAZ →
  // "Diğer N" 390'da da GÖRÜNÜR (tasarım G·420 ile aynı). 320'de de görünür; menüden seçilen sekme çubuğa çıkar ve açık
  // olur (gerçek tarayıcı ölçüsüyle K6). Ölçüm koşusu: RAPOR-36B "Denetim düzeltmeleri".
  const diger = ck.getByRole('button', { name: /^Diğer/ })
  await expect(diger).toBeVisible()
  await expect(diger).toHaveText(/Diğer\s*\d+/)
  await page.setViewportSize({ width: 320, height: 700 })
  await expect(diger).toBeVisible()
  expect(await sekmeler.evaluate((e) => e.scrollWidth - e.clientWidth)).toBeLessThanOrEqual(1)
  await diger.click()
  const oge = page.getByRole('menuitem').last()
  const ad = ((await oge.locator('span').first().textContent()) ?? '').trim()
  await oge.click()
  await expect(page.getByRole('menu')).toHaveCount(0)
  await expect(sekmeler.getByRole('tab', { selected: true })).toContainText(ad)
  await expect(sekmeler.getByRole('tab', { selected: true })).toBeVisible()
})
