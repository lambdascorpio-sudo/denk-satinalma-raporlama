import { expect, test } from '@playwright/test'

/**
 * Tur 72 (karar: "içeri aktarmada satırlar aşağı çok uzuyor, kendi içinde kaysın, dibi sayfanın tabanına otursun · üst
 * sütunlar satırların üzerine biniyor · sağa kaydırma çubuğu çok altta kalıyor"): eşleme ızgarası kendi kutusunda kayar,
 * kutu ekrana sığar (yatay çubuk ekranda), içeride kaydırınca başlık satırları birbirine ve satırlara binmez.
 * Uydurma CSV; yalnız önizleme, hiçbir şey yazılmaz.
 */
function csv() {
  const bas = Array.from({ length: 30 }, (_, i) => (i === 0 ? 'Sipariş No' : i === 1 ? 'Malzeme/Hizmet Adı' : `Ek Alan ${i}`))
  const satir = [bas.join(',')]
  for (let i = 0; i < 400; i++) satir.push([`E2E-T72-${i}`, `E2E Uzun Malzeme Adi ${i}`, ...Array.from({ length: 28 }, (_, k) => `d${(i + k) % 9}`)].join(','))
  return { name: 'uyd-t72.csv', mimeType: 'text/csv', buffer: Buffer.from(satir.join('\n'), 'utf-8') }
}

for (const [w, h] of [
  [1440, 900],
  [1366, 768],
]) {
  test(`${w}×${h}: eşleme ızgarası kendi kutusunda kayar, ekrana sığar, başlık binmez`, async ({ page }) => {
    await page.setViewportSize({ width: w, height: h })
    await page.goto('/app/iceri-aktar')
    await page.getByLabel('bilgisayardan seçin').setInputFiles(csv())
    const devam = page.getByRole('button', { name: 'Devam: veri türü' })
    await expect(devam).toBeEnabled({ timeout: 60_000 })
    await devam.click()
    const tur = page.getByRole('radiogroup', { name: 'Veri türü' }).getByRole('checkbox', { name: /^Sipariş/ })
    if (!(await tur.isChecked())) await tur.click()
    await page.getByRole('button', { name: 'Sütunları eşle' }).click()
    const izgara = page.getByTestId('izgara-tablo')
    await expect(izgara).toBeVisible({ timeout: 60_000 })
    await izgara.evaluate((e) => e.scrollIntoView({ block: 'end' }))
    await page.waitForTimeout(300)
    const o = await izgara.evaluate(async (wrap: HTMLElement) => {
      const kare = () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))
      wrap.scrollTop = 600
      await kare()
      const r = wrap.getBoundingClientRect()
      // yapışan HÜCRELERDİR (satır kutusu kayar): ölçüm hücreden
      const ust = wrap.querySelector('thead tr.dui-sheetgrid__top > td:nth-child(3)') as HTMLElement
      const bas = wrap.querySelector('thead tr:last-child > th:nth-child(3)') as HTMLElement
      const basR = bas.getBoundingClientRect()
      const x = basR.left + basR.width / 2
      const altindaki = document.elementFromPoint(x, basR.bottom + 4)
      const basOrtasi = document.elementFromPoint(x, basR.top + basR.height / 2)
      return {
        tasma: getComputedStyle(wrap).overflowY,
        dikeyKayar: wrap.scrollHeight > wrap.clientHeight + 1,
        dip: r.bottom,
        vh: innerHeight,
        ustBas: Math.abs(ust.getBoundingClientRect().bottom - basR.top),
        basKutuUstu: ust.getBoundingClientRect().top - r.top,
        altindakiGovde: !!altindaki?.closest('tbody'),
        basUstte: !!basOrtasi?.closest('thead'),
      }
    })
    console.log(`[t72 ${w}×${h}] ${JSON.stringify(o)}`)
    expect(['auto', 'scroll']).toContain(o.tasma)
    expect(o.dikeyKayar, 'ızgara kendi içinde dikey kayar').toBe(true)
    expect(o.dip, 'kutunun dibi (yatay çubuk) ekranda').toBeLessThanOrEqual(o.vh + 1)
    expect(o.basKutuUstu, 'denetim satırı kutunun üstüne yapışık').toBeLessThanOrEqual(1)
    expect(o.ustBas, 'denetim satırı ile başlık arasında binme yok').toBeLessThanOrEqual(1)
    expect(o.basUstte, 'başlık satırı gövdenin üstünde').toBe(true)
    expect(o.altindakiGovde, 'başlığın hemen altı gövde satırı').toBe(true)
  })
}
