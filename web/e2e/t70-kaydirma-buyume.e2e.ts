import { expect, test } from '@playwright/test'

/**
 * Tur 70 (karar: "Analizler'de dibe inince yukarı çıkılmıyor"): sayfa kipindeki sanal tablonun üst dolgusu, tablo görünür
 * bandın üstüne kaydığında satır sayısını aşıp büyüyordu → sayfa kaydırdıkça uzuyor, dip gelmiyordu (Harcama 2.258 →
 * 250.000 px). Gerçek tekerlekle aşağı + yukarı: sayfa boyu sabit kalır, en üste dönülür.
 */
const SAYFALAR = ['/app/analizler/harcama', '/app/analizler/fiyat', '/app/analizler/surec-uyum', '/app/analizler/tedarikci-portfoyu', '/app/siparisler', '/app/ozet']

for (const yol of SAYFALAR) {
  test(`${yol}: tekerlekle dibe inip geri çıkılır, sayfa uzamaz`, async ({ page }) => {
    await page.setViewportSize({ width: 1920, height: 900 })
    await page.goto(yol)
    await page.waitForLoadState('networkidle')
    await page.waitForTimeout(800)
    const h0 = await page.evaluate(() => document.documentElement.scrollHeight)
    await page.mouse.move(900, 500)
    for (let i = 0; i < 30; i++) {
      await page.mouse.wheel(0, 500)
      await page.waitForTimeout(40)
    }
    await page.waitForTimeout(500)
    const h1 = await page.evaluate(() => document.documentElement.scrollHeight)
    expect(h1, `sayfa kaydırınca uzadı: ${h0} → ${h1}`).toBeLessThanOrEqual(h0 + 400)
    for (let i = 0; i < 60; i++) {
      await page.mouse.wheel(0, -500)
      await page.waitForTimeout(25)
    }
    await page.waitForTimeout(500)
    expect(await page.evaluate(() => Math.round(window.scrollY))).toBe(0)
  })
}
