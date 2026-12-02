import { expect, test, type Page } from '@playwright/test'
import { writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { ac, satiraTikla } from './yardimci'

/**
 * Tur 38 (karar 2026-10-05, canlı dizüstü: "çekmeceler üst üste açılıyor, yan yana açmıyor") — sipariş çekmecesi →
 * içinden tedarikçi: 1280 ve üstünde İKİ çekmece HER ZAMAN yan yana; kaydedilmiş geniş ortak genişlik de bunu bozmaz.
 * CEKMECE_OLCUM=<dizin> verilirse ölçüm tablosu (genişlik × durum) oraya JSON yazılır.
 */
const OLCUM = process.env.CEKMECE_OLCUM
const ANAHTAR = 'denk-cekmece-ortak-genislik'

const cekmeceler = (p: Page) => p.locator('.dui-drawer')
const dock = (p: Page) => p.getByRole('region', { name: 'Küçültülen çekmeceler' })

async function ortakYaz(p: Page, px: number | null) {
  await p.evaluate(
    ([k, v]) => {
      if (v === null) localStorage.removeItem(k as string)
      else localStorage.setItem(k as string, JSON.stringify(v))
    },
    [ANAHTAR, px] as const,
  )
}

/** Sipariş listesinden sipariş çekmecesi → içinden tedarikçi çekmecesi. */
async function siparisVeTedarikci(page: Page) {
  await ac(page, '/app/siparisler', 1)
  await satiraTikla(page, 0)
  await expect(cekmeceler(page)).toHaveCount(1)
  await cekmeceler(page).first().locator('[title="Tedarikçi çekmecesini aç"]').first().click()
  await expect.poll(() => new URL(page.url()).searchParams.getAll('cekmece').length).toBe(2)
}

async function durum(page: Page) {
  await page.waitForTimeout(150)
  return page.evaluate(() => {
    const kutular = Array.from(document.querySelectorAll('.dui-drawer')).map((e) => {
      const b = e.getBoundingClientRect()
      return { sol: Math.round(b.left), sag: Math.round(b.right), w: Math.round(b.width) }
    })
    const root = document.querySelector('.dui-drawer-root')?.className.replace('dui-drawer-root ', '') ?? '-'
    const cip = document.querySelectorAll('.dui-dock__chip').length
    return { pencere: window.innerWidth, kip: root, adet: kutular.length, kutular, cip }
  })
}

/** İki çekmece görünür, kesişmez, ikisi de pencere içinde ve ≥ 420 px. */
async function yanYanaDogrula(page: Page, w: number) {
  await expect(cekmeceler(page)).toHaveCount(2)
  await expect(page.locator('.dui-drawer-root')).toHaveClass(/dui-drawer-root--yan/)
  await expect(dock(page)).toBeHidden()
  const d = await durum(page)
  const [kok, ikinci] = d.kutular
  expect(kok!.sag).toBe(w)
  expect(ikinci!.sag).toBeLessThanOrEqual(kok!.sol)
  expect(ikinci!.sol).toBeGreaterThanOrEqual(0)
  expect(kok!.w).toBeGreaterThanOrEqual(420)
  expect(ikinci!.w).toBeGreaterThanOrEqual(420)
  expect(kok!.w).toBe(ikinci!.w)
  return d
}

for (const [w, h] of [
  [1280, 720],
  [1366, 768],
  [1440, 900],
  [1536, 864],
] as const) {
  for (const ortak of [null, 860, 960] as const) {
    test(`Tur 38: ${w}×${h}, ortak ${ortak ?? 'varsayılan'} — sipariş + içinden tedarikçi YAN YANA, kalıcı ayar ezilmez`, async ({ page }) => {
      await page.setViewportSize({ width: w, height: h })
      await page.goto('/app/')
      await ortakYaz(page, ortak)
      await siparisVeTedarikci(page)
      await yanYanaDogrula(page, w)
      // kalıcı tercih yerinde: iki çekmeceye sığdırmak için daraltma ayarı EZMEZ
      const kayit = await page.evaluate((k) => localStorage.getItem(k), ANAHTAR)
      expect(kayit).toBe(ortak === null ? null : String(ortak))
      // ikinci yuva kapanınca tek çekmece kaydedilen genişliğe döner (alan yetiyorsa)
      await page.keyboard.press('Escape')
      await expect(cekmeceler(page)).toHaveCount(1)
      const tek = (await durum(page)).kutular[0]!
      expect(tek.w).toBe(Math.min(ortak ?? 560, w - 480))
    })
  }
}

test('Tur 38: ölçüm tablosu (CEKMECE_OLCUM)', async ({ page }) => {
  test.skip(!OLCUM, 'yalnız ölçümde')
  test.setTimeout(600_000)
  const satirlar: unknown[] = []
  const boyutlar: [number, number, string][] = [
    [1280, 720, '1280'],
    [1366, 768, '1366'],
    [1440, 900, '1440'],
    [1536, 864, '1536'],
    [1920, 1080, '1920'],
    [1164, 655, '1280@110'],
    [1024, 576, '1280@125'],
    [1242, 698, '1366@110'],
    [1093, 614, '1366@125'],
    [1396, 785, '1536@110'],
    [1229, 691, '1536@125'],
  ]
  for (const [w, h, ad] of boyutlar)
    for (const ortak of [null, 860, 960]) {
      await page.setViewportSize({ width: w, height: h })
      await page.goto('/app/')
      await ortakYaz(page, ortak)
      await siparisVeTedarikci(page)
      satirlar.push({ ad, ortak: ortak ?? 560, ...(await durum(page)) })
    }
  writeFileSync(join(OLCUM!, 'olcum.json'), JSON.stringify(satirlar, null, 1))
})
