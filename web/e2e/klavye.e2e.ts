import { expect, test } from '@playwright/test'
import { ac, cekmece, etkin, klavyeyleSec, kutu, odakTablodaMi, satiraTikla, seciliSayisi } from './yardimci'

// TARAMA-18D §1 · BULGU-18E KAPI kararları (klavye/seçim). 1440×900.
const SECIMLI = [
  { ad: 'Siparişler', yol: '/app/siparisler' },
  { ad: 'Kalem görünümü', yol: '/app/siparisler?gorunum=kalem' },
  { ad: 'Ürünler', yol: '/app/urunler' },
  { ad: 'Tedarikçiler', yol: '/app/tedarikciler' },
  { ad: 'Teklifler', yol: '/app/teklifler' },
]

for (const s of SECIMLI) {
  test.describe(s.ad, () => {
    test('j/k sayfa açılınca çalışır (odak tabloda)', async ({ page }) => {
      await ac(page, s.yol, 4)
      await expect.poll(() => odakTablodaMi(page)).toBe(true)
      for (const t of ['j', 'j', 'j']) await page.keyboard.press(t)
      expect(await etkin(page)).toBe(3)
      await page.keyboard.press('k')
      expect(await etkin(page)).toBe(2)
    })

    test('satır tık → çekmece → Esc → j/k sürer', async ({ page }) => {
      await ac(page, s.yol, 6)
      await satiraTikla(page, 3)
      await expect(cekmece(page)).toHaveCount(1)
      await page.keyboard.press('Escape')
      await expect(cekmece(page)).toHaveCount(0)
      await expect.poll(() => odakTablodaMi(page)).toBe(true)
      await page.keyboard.press('j')
      await page.keyboard.press('j')
      expect(await etkin(page)).toBe(5)
    })

    test('kutu tıklaması sonrası j, x tabloda çalışır', async ({ page }) => {
      await ac(page, s.yol, 3)
      await kutu(page, 0).click()
      await expect.poll(() => seciliSayisi(page)).toBe(1)
      await expect.poll(() => odakTablodaMi(page)).toBe(true)
      await page.keyboard.press('j')
      await page.keyboard.press('x')
      await expect.poll(() => seciliSayisi(page)).toBe(2)
    })

    test('Shift+tık aralık seçer, çekmece açmaz', async ({ page }) => {
      await ac(page, s.yol, 6)
      await kutu(page, 0).click()
      await kutu(page, 5).click({ modifiers: ['Shift'] })
      await expect.poll(() => seciliSayisi(page)).toBe(6)
      await expect(cekmece(page)).toHaveCount(0)
    })

    test('Esc seçimi temizler; çekmece açıkken önce çekmeceyi kapatır', async ({ page }) => {
      await ac(page, s.yol, 4)
      await klavyeyleSec(page, 3)
      await satiraTikla(page, 3)
      await expect(cekmece(page)).toHaveCount(1)
      await page.keyboard.press('Escape')
      await expect(cekmece(page)).toHaveCount(0)
      expect(await seciliSayisi(page)).toBe(3)
      await page.keyboard.press('Escape')
      await expect.poll(() => seciliSayisi(page)).toBe(0)
    })
  })
}

test('Bulgular: j/k açılışta, çekmece Esc ile kapanır', async ({ page }) => {
  await ac(page, '/app/bulgular', 2)
  await expect.poll(() => odakTablodaMi(page)).toBe(true)
  await page.keyboard.press('j')
  expect(await etkin(page)).toBe(1)
  await satiraTikla(page, 0)
  await expect(cekmece(page)).toHaveCount(1)
  await page.keyboard.press('Escape')
  await expect(cekmece(page)).toHaveCount(0)
  await expect.poll(() => odakTablodaMi(page)).toBe(true)
})
