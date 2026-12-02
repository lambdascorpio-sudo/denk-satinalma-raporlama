import { expect, test, type Page } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { join } from 'node:path'
import { indirVeSay, menuOgesi } from './yardimci'

/**
 * Tur 30-B (Mesaj 20): sipariş çekmecesi › Teklifler › "Karşılaştırmayı göster" pop-up'ı — aç/kapat (Esc, X, dış tık),
 * odak düğmeye döner, Küçült → çip → geri, tedarikçi başlığı → çip + tedarikçi çekmecesi, Excel indirme, kur şüpheli
 * başlık. Tohum UYDURMA (teklif_tohum.py), test sonunda geri alınır (ortak e2e sayıları değişmez).
 */
type Tohum = { order_id: number; secilen_toplam: number; usd_toplam_tl: number; kalem: number }
const db = () => join(process.env.E2E_GECICI ?? '.', 'db', 'procurement.db')
const tohum = (kip: 'ekle' | 'sil'): Tohum =>
  JSON.parse(execFileSync(process.env.E2E_PYTHON ?? 'python', [join(import.meta.dirname, 'teklif_tohum.py'), db(), kip]).toString()) as Tohum
const tl = (v: number) => `${new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 0 }).format(Math.round(v))} TL`

let t: Tohum
test.beforeAll(() => {
  t = tohum('ekle')
})
test.afterAll(() => {
  tohum('sil')
})

const popup = (p: Page) => p.getByTestId('teklif-karsilastirma')
const dugme = (p: Page) => p.getByTestId('karsilastirmayi-goster')

async function sekmeyiAc(p: Page) {
  await p.goto(`/app/siparisler?cekmece=${encodeURIComponent(`siparis:${t.order_id}:teklifler`)}`)
  await expect(dugme(p)).toBeEnabled()
  await expect(p.getByTestId('teklifler-baslik')).toContainText(`${t.kalem * 3} teklif`)
}

test('aç → tablo · kur şüpheli başlık · toplam elle hesapla aynı; Esc kapatır, odak düğmeye döner', async ({ page }) => {
  await sekmeyiAc(page)
  await dugme(page).click()
  await expect(popup(page)).toBeVisible()
  const kutu = await popup(page).boundingBox()
  expect(kutu!.width).toBeLessThanOrEqual(1280)
  // sıra sunucudan: USD (TL karşılığı daha ucuz) → seçilen (TRY) → kur şüpheli (EUR, en sağda)
  await expect(page.getByTestId('tk-sutun-ad')).toHaveText(['E2E Tedarikci 07', 'E2E Tedarikci 04', 'E2E Tedarikci 08'])
  const kur = page.getByTestId('tk-sutun-kur')
  await expect(kur.nth(0)).toContainText('kur 40,0000')
  await expect(kur.nth(2)).toHaveAttribute('data-kur', 'supheli')
  await expect(kur.nth(2)).toContainText('kur şüpheli')
  await expect(page.getByTestId('tk-toplam')).toHaveText([`≈ ${tl(t.usd_toplam_tl)}`, tl(t.secilen_toplam), /^kur şüpheli · [\d.]+ EUR$/])
  await page.keyboard.press('Escape')
  await expect(popup(page)).toHaveCount(0)
  await expect(page.locator('.dui-drawer')).toHaveCount(1) // Esc yalnız pop-up'ı kapattı
  await expect.poll(() => page.evaluate(() => document.activeElement?.getAttribute('data-testid'))).toBe('karsilastirmayi-goster')
})

test('X ve dış tıklama kapatır; Küçült → çip → geri açılır', async ({ page }) => {
  await sekmeyiAc(page)
  await dugme(page).click()
  await popup(page).getByRole('button', { name: 'Kapat' }).click()
  await expect(popup(page)).toHaveCount(0)
  await dugme(page).click()
  await expect(popup(page)).toBeVisible()
  await page.mouse.click(4, 400) // örtü (pencerenin dışı)
  await expect(popup(page)).toHaveCount(0)
  await dugme(page).click()
  await page.getByTestId('teklif-karsilastirma-kucult').click()
  await expect(popup(page)).toHaveCount(0)
  const cip = page.locator('.dui-dock__chip', { hasText: 'Teklif karşılaştırması · E2E-SIP-0060' })
  await expect(cip).toBeVisible()
  await cip.locator('.dui-dock__open').click()
  await expect(popup(page)).toBeVisible()
  await expect(cip).toHaveCount(0)
})

test('tedarikçi başlığı → pop-up çipe iner, tedarikçi çekmecesi açılır', async ({ page }) => {
  await sekmeyiAc(page)
  await dugme(page).click()
  await popup(page).getByTitle('E2E Tedarikci 07 · çekmeceyi aç').click()
  await expect(popup(page)).toHaveCount(0)
  await expect(page.locator('.dui-dock__chip', { hasText: 'Teklif karşılaştırması' })).toBeVisible()
  // Tur 37-N: 1440 px'te iki çekmece yan yana (560 + 560); yeni (tedarikçi) DOM'da son (en solda), sipariş yanında
  await expect.poll(() => decodeURIComponent(new URL(page.url()).search)).toMatch(/cekmece=siparis:\d+:teklifler&cekmece=tedarikci:\d+/)
  await expect(page.locator('.dui-drawer')).toHaveCount(2)
  await expect(page.locator('.dui-drawer').last()).toContainText('E2E Tedarikci 07')
})

test('Excel’e aktar: kalem satırları + 3 alt toplam satırı', async ({ page }) => {
  await sekmeyiAc(page)
  await dugme(page).click()
  await expect(page.getByTestId('tk-sutun-ad')).toHaveCount(3)
  // Tur 56: Excel pop-up'ın kendi "⋯" menüsünde (çubukta ayrı düğme yok)
  const excel = await menuOgesi(page, '[data-testid=tk-excel]', { kapsam: popup(page) })
  expect(await indirVeSay(page, () => excel.click(), 'teklif-karsilastirma')).toBe(t.kalem + 3)
})

test('Tur 36-D: Teklifler → teklif grubu çekmecesi (sekmeler) → Teklifler → tedarikçi çekmecesi yanına açılır', async ({ page }) => {
  await page.goto('/app/teklifler')
  const tablo = page.getByRole('grid', { name: 'Teklif grupları' })
  await expect(tablo).toBeVisible()
  await tablo.getByRole('row').nth(1).click()
  const sekmeler = page.getByRole('tablist', { name: 'Teklif grubu sekmeleri' })
  await expect(sekmeler).toBeVisible()
  await expect(page.getByTestId('teklif-grubu').getByRole('group', { name: 'Teklif grubu şeridi' })).toBeVisible()
  await sekmeler.getByRole('tab', { name: /^Teklifler/ }).click()
  await page.getByRole('grid', { name: 'Gruptaki teklifler' }).locator('.dui-link').first().click()
  await expect.poll(() => decodeURIComponent(new URL(page.url()).search)).toMatch(/cekmece=tedarikci:\d+/)
  await expect(sekmeler).toBeVisible()
})
