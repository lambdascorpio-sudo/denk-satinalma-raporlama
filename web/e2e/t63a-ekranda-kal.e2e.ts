import { expect, test, type Locator, type Page } from '@playwright/test'

/**
 * Tur 63-A (karar: Raporlar › Yeni rapor › Gelişmiş görünümde Dönem takvimi ekranın solundan dışarı açılıyordu; Dönem
 * kutusu kartından taşıyordu) — ortak katmanın açılır öğeleri ekranın İÇİNDE kalır (ui/ekrandaTut). 412 / 768 / 1366'da
 * sol kenar, sağ kenar ve alt kenar yakınındaki birer açılır öğe açılınca kutusu tamamen ekranda. Ortak e2e tohumu;
 * hiçbir veri yazılmaz.
 */

const PANEL = '.dui-pop__panel, .dui-vmenu__panel, .dui-bilgi__panel, .dui-usermenu__panel, .dui-tf-katman, .dui-tf-menu, .dui-navgroup__menu'

async function ekranda(page: Page, ne: string): Promise<void> {
  const panel = page.locator(PANEL).filter({ visible: true }).last()
  await expect(panel, `${ne}: panel açıldı`).toBeVisible()
  // kayma ölçümden sonra yazılır: bir kare bekle
  await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
  const r = (await panel.boundingBox())!
  const v = page.viewportSize()!
  const vw = await page.evaluate(() => document.documentElement.clientWidth)
  expect.soft(r.x, `${ne}: sol kenar`).toBeGreaterThanOrEqual(-0.5)
  expect.soft(r.x + r.width, `${ne}: sağ kenar`).toBeLessThanOrEqual(vw + 0.5)
  expect.soft(r.y, `${ne}: üst kenar`).toBeGreaterThanOrEqual(-0.5)
  expect.soft(r.y + r.height, `${ne}: alt kenar`).toBeLessThanOrEqual(v.height + 0.5)
}

async function kapat(page: Page): Promise<void> {
  await page.keyboard.press('Escape')
  await page.mouse.click(2, 2)
}

/** Öğeyi ekranın alt kenarına (4 px yukarı) getirir — sayfa yetiyorsa. */
async function altaGetir(l: Locator): Promise<void> {
  await l.evaluate((el) => {
    const r = el.getBoundingClientRect()
    window.scrollBy(0, r.bottom - (window.innerHeight - 4))
  })
}

for (const [w, h] of [
  [412, 800],
  [768, 800],
  [1366, 768],
] as const) {
  test(`${w} px: sol, sağ ve alt kenardaki açılır öğeler ekranın içinde`, async ({ page }) => {
    await page.setViewportSize({ width: w, height: h })
    // SOL kenar: Raporlar › Yeni rapor › Gelişmiş görünüm › Dönem (telefonda gelişmiş görünüm yok → sihirbaz)
    await page.goto('/app/raporlar/yeni?gorunum=gelismis')
    if (w >= 768) {
      const tetik = page.getByTestId('rapor-donem-etiket').locator('xpath=ancestor::button[1]')
      await expect(tetik).toBeVisible({ timeout: 20_000 })
      // Dönem kutusu kartından taşmaz
      const kart = tetik.locator('xpath=ancestor::*[contains(concat(" ", normalize-space(@class), " "), " dui-card ")][1]')
      const tb = (await tetik.boundingBox())!
      const kb = (await kart.boundingBox())!
      expect.soft(tb.x + tb.width, 'Dönem kutusu kartın içinde').toBeLessThanOrEqual(kb.x + kb.width + 0.5)
      await tetik.click()
      await ekranda(page, 'Dönem takvimi')
      await kapat(page)
    }
    // SAĞ kenar: sayfanın "⋯" menüsü (yoksa kullanıcı menüsü)
    await page.goto('/app/siparisler')
    await expect(page.getByRole('grid', { name: 'Sipariş listesi' })).toBeVisible({ timeout: 20_000 })
    const uc = page.locator('button.dui-vmenu__trigger').filter({ visible: true }).last()
    if (await uc.count()) {
      await uc.click()
      await ekranda(page, '⋯ menüsü')
      await kapat(page)
    }
    const kisi = page.locator('.dui-usermenu__btn').filter({ visible: true })
    if (await kisi.count()) {
      await kisi.click()
      await ekranda(page, 'kullanıcı menüsü')
      await kapat(page)
    }
    // ALT kenar: ekranın altına getirilmiş (i) ipucu
    const bilgi = page.locator('.dui-bilgi__btn').filter({ visible: true }).last()
    await expect(bilgi).toBeVisible()
    await altaGetir(bilgi)
    await bilgi.click()
    await ekranda(page, '(i) ipucu')
    await kapat(page)
  })
}
