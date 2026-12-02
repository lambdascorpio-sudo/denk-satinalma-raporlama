import { expect, test } from '@playwright/test'

/**
 * Tur 75 (karar: "hâlâ en alta inip exceli sola kaydırıp tekrar yukarı çıkıyoruz · sağdaki alan aşağı uzuyor, kendi içinde
 * kaymıyor · seçili sütun yeşilken başlık gene üstüne biniyor · üstteki başlığı ve açıklamayı kaldır, kilidi sütun
 * eşlemeye koy"): sayfa EN ÜSTTEYKEN ızgaranın dibi (yatay çubuk) ve sağ ray alt çubuğun üstünde; ray kendi içinde kayar;
 * görünür sayfa başlığı/açıklaması yok, "yalnız yönetici" eşleme başlığında; seçili sütunun yapışık başlığı opak.
 * Uydurma CSV; yalnız önizleme, hiçbir şey yazılmaz.
 */
function csv() {
  const bas = Array.from({ length: 30 }, (_, i) => (i === 0 ? 'Sipariş No' : i === 1 ? 'Malzeme/Hizmet Adı' : `Ek Alan ${i}`))
  const satir = [bas.join(',')]
  for (let i = 0; i < 400; i++) satir.push([`E2E-T75-${i}`, `E2E Uzun Malzeme Adi ${i}`, ...Array.from({ length: 28 }, (_, k) => `d${(i + k) % 9}`)].join(','))
  return { name: 'uyd-t75.csv', mimeType: 'text/csv', buffer: Buffer.from(satir.join('\n'), 'utf-8') }
}

for (const [w, h] of [
  [1920, 1000],
  [1536, 864],
]) {
  test(`${w}×${h}: eşleme ekrana oturur (sayfa kaydırmadan çubuk ve ray görünür), başlık opak`, async ({ page }) => {
    await page.setViewportSize({ width: w, height: h })
    await page.goto('/app/iceri-aktar')
    await expect(page.getByText('Excel ya da CSV dosyasını sütun eşleyerek')).toHaveCount(0)
    await page.getByLabel('bilgisayardan seçin').setInputFiles(csv())
    const devam = page.getByRole('button', { name: 'Devam: veri türü' })
    await expect(devam).toBeEnabled({ timeout: 60_000 })
    await devam.click()
    const tur = page.getByRole('radiogroup', { name: 'Veri türü' }).getByRole('checkbox', { name: /^Sipariş/ })
    if (!(await tur.isChecked())) await tur.click()
    await page.getByRole('button', { name: 'Sütunları eşle' }).click()
    const izgara = page.getByTestId('izgara-tablo')
    await expect(izgara).toBeVisible({ timeout: 60_000 })
    await expect(page.locator('h1', { hasText: 'İçeri aktar' })).toHaveClass(/dui-sr/)
    const kalan = page.getByTestId('kalan-alan')
    await expect(kalan.locator('xpath=..').getByText('yalnız yönetici')).toBeVisible()
    await page.evaluate(() => window.scrollTo(0, 0))
    await page.waitForTimeout(400)
    const o = await page.evaluate(() => {
      const r = (s: string) => document.querySelector(s)!.getBoundingClientRect()
      const ray = document.querySelector('[data-testid=alanlar-ray]') as HTMLElement
      return {
        sy: scrollY,
        izgaraDip: r('[data-testid=izgara-tablo]').bottom,
        rayDip: r('[data-testid=alanlar-ray]').bottom,
        altUst: r('[data-testid=pano-alt-bar]').top,
        rayTasma: getComputedStyle(ray).overflowY,
        rayKayar: ray.scrollHeight > ray.clientHeight + 1,
      }
    })
    console.log(`[t75 ${w}×${h}] ${JSON.stringify(o)}`)
    expect(o.sy).toBe(0)
    expect(o.izgaraDip, 'ızgaranın dibi alt çubuğun üstünde').toBeLessThanOrEqual(o.altUst + 1)
    expect(o.rayDip, 'sağ ray alt çubuğun üstünde').toBeLessThanOrEqual(o.altUst + 1)
    expect(o.rayTasma).toBe('auto')
    expect(o.rayKayar, 'ray kendi içinde kayar').toBe(true)

    // seçili sütun: yapışık başlık hücresi opak zemin üstüne boyanır (altından satır görünmez)
    const th = izgara.locator('thead tr:last-child > th:nth-child(3)')
    await th.click()
    await expect(th).toHaveAttribute('data-vurgu', 'true')
    const zemin = await th.evaluate((e) => {
      const s = getComputedStyle(e)
      return { renk: s.backgroundColor, resim: s.backgroundImage }
    })
    expect(zemin.resim).toContain('gradient')
    expect(zemin.renk).not.toMatch(/\/ 0\.|rgba\(.*, 0(\.\d+)?\)$|transparent/)
  })
}
