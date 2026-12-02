import { expect, test, type Locator, type Page } from '@playwright/test'
import { indirVeSay } from './yardimci'

/**
 * Mesaj 30 yayma (G2): tam verisi istemcide olan analiz / izleme tabloları — GERÇEK sunucuyla. Her sayfada: başlık
 * hunisinden değer listesi → ilk değer → Uygula: tablo satırı = sonuç satırı ("N / M satır") = Excel satırı (Excel'i
 * olan sayfada; ekran Excel'i `satir_suz=dahil` + satır anahtarlarıyla ekrandaki filtreyi izler). Ortak e2e tohumu.
 */

const kap = (p: Page, grid: string) => p.locator('.dui-tf', { has: p.getByRole('grid', { name: grid, exact: true }) })

/** Tablonun çatısı (sayım + çipler). Sayfanın ilk tablosunun çatısı sayfadaki çatı yuvasına taşınır (kabın dışında). */
async function cati(p: Page, k: Locator): Promise<Locator> {
  const disarida = await k.evaluate((el) => el.classList.contains('dui-tf--cati-disarida'))
  return disarida ? p.locator('[data-testid=tablo-cati]:not(.dui-tf [data-testid=tablo-cati])') : k.getByTestId('tablo-cati')
}

/** Excel masaüstünde "⋯" menüsünün öğesidir (Tur 56): öğe görünmüyorsa "⋯" menülerini sırayla açıp bulur. */
async function menudenTikla(p: Page, testId: string): Promise<void> {
  const oge = p.getByTestId(testId)
  if (await oge.isVisible()) return oge.click()
  for (const t of await p.locator('button.dui-vmenu__trigger:visible').all()) {
    await t.click()
    if (await oge.waitFor({ timeout: 1_000 }).then(() => true, () => false)) return oge.click()
    await p.keyboard.press('Escape')
  }
  throw new Error(`${testId}: "⋯" menülerinde yok`)
}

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

async function sayfaKaniti(p: Page, adres: string, grid: string, excelId: string | null, hazirla?: () => Promise<void>) {
  await p.setViewportSize({ width: 1440, height: 900 })
  await p.goto(adres)
  if (hazirla) await hazirla()
  const k = kap(p, grid)
  await expect(k).toBeVisible({ timeout: 20_000 })
  const c = await cati(p, k)
  const [n0, tum] = await ozetSayilari(c)
  expect(n0).toBe(tum)
  expect(tum, `${grid}: tohumda en az iki satır olmalı`).toBeGreaterThanOrEqual(2)
  const ad = await ilkDegerleFiltrele(p, k)
  await expect(c.getByRole('listitem').filter({ hasText: ad })).toHaveCount(1)
  const [n, tum2] = await ozetSayilari(c)
  expect(tum2).toBe(tum)
  expect(n).toBeGreaterThan(0)
  expect(n).toBeLessThan(tum)
  const satir = k.getByRole('grid', { name: grid, exact: true }).locator('[role=row]:not(.dui-table__row--head)')
  await expect.poll(() => satir.count()).toBe(n)
  if (excelId) expect(await indirVeSay(p, () => menudenTikla(p, excelId), `y2-${excelId}`)).toBe(n)
}

// Risk: onay eşiği 1.500 TL ile (Tur 61-E3) ortak tohumda "Onay kaydı boş" sekmesi 3 satır → gerçek istemci filtresi
// kanıtı aşağıda. Diğer risk sekmeleri tohumda <2 satır; onların kanıtı tests/test_tf_istemci_esitlik.py (9 sekmede Excel
// satır eşitliği) + vitest.
// Performans karnesi: ortak e2e tohumunda OTIF kilitli (termin yok) → tablo çizilmez; kanıt pytest (Excel satır eşitliği).
test('Harcama › Ürünler: filtre → satır = sonuç satırı = Excel', async ({ page }) => {
  await sayfaKaniti(page, '/app/analizler/harcama', 'Ürünler (harcamaya göre)', 'harcama-excel')
})
test('Keşfet › Kırılım: filtre → satır = sonuç satırı = Excel', async ({ page }) => {
  await page.goto('/app/analizler/kesfet?boyut=tedarikci')
  const grid = page.locator('.dui-tf [role=grid]').first()
  await expect(grid).toBeVisible({ timeout: 20_000 })
  const ad = (await grid.getAttribute('aria-label')) ?? 'Kırılım'
  await sayfaKaniti(page, '/app/analizler/kesfet?boyut=tedarikci', ad, 'kesfet-excel')
})
test('Risk › Onay kaydı boş: filtre → satır = sonuç satırı = Excel', async ({ page }) => {
  await sayfaKaniti(page, '/app/risk?tur=onay', 'Onay kaydı boş siparişler', 'risk-excel')
})
test('Bulgular: filtre → satır = sonuç satırı', async ({ page }) => {
  await sayfaKaniti(page, '/app/bulgular', 'Bulgular', null)
})
// Süreç ve uyum (onay kaydı boş) ve Fiyat (kardeş firma): ortak e2e tohumunda satır yok → kör test yazılmaz; kanıt pytest/vitest.
