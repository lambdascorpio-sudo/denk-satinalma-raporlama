import { expect, test, type Locator, type Page } from '@playwright/test'
import { veriSatirlari } from './yardimci'

/**
 * Mesaj 30 yayma (G4): Ayarlar ve İçeri aktar elle yazılmış tabloları (FiltreliElleTablo) — GERÇEK sunucuyla. Her
 * sayfada: başlık hunisinden değer listesi → ilk değer → Uygula: tablo satırı = sonuç satırı ("N / M satır"). Ortak
 * e2e tohumu (2 içe aktarma + elle yedekler + yerleşik yetki profilleri). Tohumda iki satırı olmayan tablo burada sınanmaz.
 */

// Tur 52–61: elle tablolar ortak DataTable'a geçti (rol `grid`); sunucu sayfalı Denetim kaydı HTML tablo (`table`)
const kap = (p: Page, tablo: string) =>
  p.locator('.dui-tf', { has: p.getByRole('grid', { name: tablo, exact: true }).or(p.getByRole('table', { name: tablo, exact: true })) })

async function ozetSayilari(k: Locator): Promise<[number, number]> {
  const oz = k.getByTestId('tablo-ozet')
  await expect(oz).toBeVisible()
  const m = /([\d.]+)\s*\/\s*([\d.]+)\s*satır/.exec((await oz.textContent()) ?? '')
  expect(m, 'sonuç satırı okunamadı').not.toBeNull()
  return [Number(m![1]!.replace(/\./g, '')), Number(m![2]!.replace(/\./g, ''))]
}

/** Değer listesi ≥2 değerli ilk sütunda ilk değeri seçip uygular; uygulanan sütunun adını döner. */
async function ilkDegerleFiltrele(p: Page, k: Locator): Promise<string> {
  const huniler = k.locator('.dui-tf-huni:not([disabled])')
  const n = await huniler.count()
  for (let i = 0; i < n; i++) {
    const h = huniler.nth(i)
    const ad = ((await h.getAttribute('aria-label')) ?? '').replace(/ filtresi$/, '')
    await h.click()
    const d = p.getByRole('dialog', { name: `${ad} filtresi` })
    await expect(d).toBeVisible()
    const kutular = d.getByRole('checkbox')
    await expect.poll(async () => (await kutular.count()) > 0 || (await d.getByLabel('Koşul').count()) > 0).toBe(true)
    if ((await kutular.count()) >= 2) {
      await kutular.first().check()
      await d.getByRole('button', { name: /^Uygula/ }).click()
      await expect(d).toBeHidden()
      return ad
    }
    await p.keyboard.press('Escape')
    await expect(d).toBeHidden()
  }
  throw new Error('iki değerli filtrelenir sütun yok — tohum kör')
}

async function sayfaKaniti(p: Page, adres: string, tablo: string) {
  await p.setViewportSize({ width: 1440, height: 900 })
  await p.goto(adres)
  const k = kap(p, tablo)
  await expect(k).toBeVisible({ timeout: 20_000 })
  const satir = veriSatirlari(k.getByRole('grid', { name: tablo, exact: true }))
  const [n0, tum] = await ozetSayilari(k)
  expect(n0).toBe(tum)
  expect(tum, `${tablo}: tohumda en az iki satır olmalı`).toBeGreaterThanOrEqual(2)
  await expect.poll(() => satir.count()).toBe(tum)
  const ad = await ilkDegerleFiltrele(p, k)
  await expect(k.getByRole('listitem').filter({ hasText: ad })).toHaveCount(1)
  const [n, tum2] = await ozetSayilari(k)
  expect(tum2).toBe(tum)
  expect(n).toBeGreaterThan(0)
  expect(n).toBeLessThan(tum)
  await expect.poll(() => satir.count()).toBe(n)
}

test('Ayarlar › Yedekler: filtre → satır = sonuç satırı', async ({ page }) => {
  // crud.e2e yedekleri siler (en yeni kalır) — sıradan bağımsız olmak için iki elle yedek alınır
  for (let i = 0; i < 2; i++) expect((await page.request.post('/api/settings/backups')).status()).toBe(200)
  await sayfaKaniti(page, '/app/ayarlar?bolum=yedekler', 'Yedekler')
})
test('Ayarlar › Yetki profilleri: filtre → satır = sonuç satırı', async ({ page }) => {
  // ekranın ve tablonun adı "Roller" oldu (adres aynı)
  await sayfaKaniti(page, '/app/ayarlar?bolum=yetki-profilleri', 'Roller')
})
test('İçeri aktar › Yükleme geçmişi: filtre → satır = sonuç satırı', async ({ page }) => {
  await sayfaKaniti(page, '/app/iceri-aktar?sekme=gecmis', 'Yükleme geçmişi')
})

// Z4: Denetim kaydı — tablo filtresi SUNUCUDA (katalog `denetim`); sayfa 50 satır, sonuç satırı tüm kümeyi sayar
test('Ayarlar › Denetim kaydı: sunucu tf → sonuç satırı = sunucu toplamı, sayfa satırı = min(N, 50)', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/app/ayarlar?bolum=denetim')
  const k = kap(page, 'Denetim kaydı')
  await expect(k).toBeVisible({ timeout: 20_000 })
  const satir = k.getByRole('table', { name: 'Denetim kaydı', exact: true }).locator('tbody tr')
  const [n0, tum] = await ozetSayilari(k)
  expect(n0).toBe(tum)
  expect(tum, 'denetim kaydında en az iki olay olmalı').toBeGreaterThanOrEqual(2)
  await expect.poll(() => satir.count()).toBe(Math.min(tum, 50))
  const ad = await ilkDegerleFiltrele(page, k)
  await expect(k.getByRole('listitem').filter({ hasText: ad })).toHaveCount(1)
  await expect(page).toHaveURL(/[?&]tf=/)
  await expect.poll(async () => (await ozetSayilari(k))[0]).toBeLessThan(tum)
  const [n, tum2] = await ozetSayilari(k)
  expect(n).toBeGreaterThan(0)
  expect(tum2).toBeGreaterThanOrEqual(tum)
  await expect.poll(() => satir.count()).toBe(Math.min(n, 50))
})
