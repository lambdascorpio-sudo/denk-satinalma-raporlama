import { expect, test, type Page } from '@playwright/test'
import { mkdirSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { ac, ortusmeler, satiraTikla, yerlesimOtursun, satirlar } from './yardimci'

/**
 * Tur 37-E (kullanıcı ekran görüntüsü 2026-10-03 17:24): (1) TÜM çekmeceler tek ORTAK genişlikte — ikinci çekmece açılınca
 * birincisi daralmaz; Tur 37-N: orta ekranda da (1280…1536) ikisi yan yana, eşit; örtüşme 0. (2) Ürün çekmecesi ›
 * Fiyat hikâyesi: x ekseni etiketleri üst üste binmez, kutudan taşmaz; 420 ve 560 genişlikte okunur (yazı 12 px
 * kalır); altındaki numaralı listede çift numara yok. CEKMECE_EKRAN=<dizin> → ekran görüntüleri + ölçüm JSON.
 */
const EKRAN = process.env.CEKMECE_EKRAN
const ETIKET = process.env.CEKMECE_ETIKET ?? 'sonra'
const olcum: Record<string, unknown> = {}

async function ekran(p: Page, ad: string) {
  if (!EKRAN) return
  mkdirSync(EKRAN, { recursive: true })
  await p.screenshot({ path: join(EKRAN, `37e-${ETIKET}-${ad}.png`) })
}
test.afterAll(() => {
  if (!EKRAN) return
  mkdirSync(EKRAN, { recursive: true })
  writeFileSync(join(EKRAN, `37e-${ETIKET}-olcum.json`), JSON.stringify(olcum, null, 1))
})

const cekmeceler = (p: Page) => p.locator('.dui-drawer')
const dock = (p: Page) => p.getByRole('region', { name: 'Küçültülen çekmeceler' })
/** çekmece kutuları DOM sırasında (eskiden yeniye) */
async function genislikler(p: Page): Promise<number[]> {
  await yerlesimOtursun(p)
  return cekmeceler(p).evaluateAll((els) => els.map((e) => Math.round(e.getBoundingClientRect().width)))
}

// Tur 37-N (karar 2026-10-03, cihaz ≈1333 CSS px: "çekmeceler üst üste açılıyor, yana açılmıyor"): orta ekranda
// da ikinci çekmece YANA açılır — ikisi 560, eşit; sayfa payı 480'in altına iner (1280'de 160). 37-E'de 1280 / 1440'ta
// ikinci dock'a iniyordu.
for (const [w, h] of [
  [1280, 800],
  [1333, 800],
  [1366, 768],
  [1440, 900],
  [1536, 864],
  [1920, 1000],
  [2000, 1100],
] as const) {
  test(`Tur 37-E/37-N: ${w} — ürün + tedarikçi YAN YANA: ikisi de 560; birincisi daralmaz; dock yok; örtüşme 0`, async ({ page }) => {
    await page.setViewportSize({ width: w, height: h })
    await ac(page, '/app/urunler', 1)
    await satiraTikla(page, 0)
    await expect(cekmeceler(page)).toHaveCount(1)
    const once = await genislikler(page)
    expect(once).toEqual([560])
    const urun = cekmeceler(page).first()
    await urun.getByRole('tab', { name: /Tedarikçiler/ }).click()
    await urun.getByRole('grid', { name: 'Ürünün tedarikçileri' }).locator('[role=row]:not(.dui-table__row--head)').first().click({ position: { x: 40, y: 12 } })
    await expect.poll(() => new URL(page.url()).searchParams.getAll('cekmece').length).toBe(2)
    await expect(cekmeceler(page)).toHaveCount(2)
    await expect(page.locator('.dui-drawer-root')).toHaveClass(/dui-drawer-root--yan/)
    const sonra = await genislikler(page)
    expect(sonra).toEqual([560, 560])
    await expect(dock(page)).toBeHidden()
    // sayfa payı: 480 ya da (37-N) pencereden iki çekmece sonra kalan
    const o = await ortusmeler(page, Math.min(480, w - 1120))
    expect(o.hatalar).toEqual([])
    olcum[`${w}-urun-tedarikci`] = { once, sonra, ortusme: o }
    await ekran(page, `${w}-urun-tedarikci`)
  })
}

// Tur 37-P (eskiden 37-N "3 açık → en eski dock'a"): en çok 2 çekmece — kök + ikinci yuva; sayfadan yeni kök ikinci yuvayı kapatır
test('Tur 37-N/37-P: kök + ikinci yuva 1333’te 560 + 560; 800’de ikinci yuva görünür, kök çipte; 1000’de 500 + 500; sayfadan yeni kök → tek', async ({ page }) => {
  await page.setViewportSize({ width: 1920, height: 1000 })
  await ac(page, '/app/urunler', 2)
  await satiraTikla(page, 0)
  const urun = cekmeceler(page).first()
  await expect(urun.locator('h2')).not.toHaveText(/#\d+$/)
  const urunAdi = (await urun.locator('h2').textContent())?.trim() ?? ''
  await urun.getByRole('tab', { name: /Tedarikçiler/ }).click()
  await urun.getByRole('grid', { name: 'Ürünün tedarikçileri' }).locator('[role=row]:not(.dui-table__row--head)').first().click({ position: { x: 40, y: 12 } })
  await expect(cekmeceler(page)).toHaveCount(2)

  await page.setViewportSize({ width: 1333, height: 800 })
  await expect(cekmeceler(page)).toHaveCount(2)
  expect(await genislikler(page)).toEqual([560, 560])
  await expect(dock(page)).toBeHidden()
  expect((await ortusmeler(page, 1333 - 1120)).hatalar).toEqual([])
  await ekran(page, '1333-kok-ikinci')

  // 800: tek görünür yuva = ikinci yuva (tedarikçi); kök (ürün) dock çipinde; çipten köke dönülür, adres değişmez
  await page.setViewportSize({ width: 800, height: 800 })
  await expect(cekmeceler(page)).toHaveCount(1)
  await expect(dock(page).locator('.dui-dock__chip')).toHaveCount(1)
  await expect(cekmeceler(page).first().locator('h2')).not.toHaveText(urunAdi)
  const adres = page.url()
  await dock(page).locator('.dui-dock__open').first().click()
  await expect(cekmeceler(page).first().locator('h2')).toHaveText(urunAdi)
  expect(page.url()).toBe(adres)

  await page.setViewportSize({ width: 1000, height: 800 })
  await expect(cekmeceler(page)).toHaveCount(2)
  expect(await genislikler(page)).toEqual([500, 500])
  expect((await ortusmeler(page, 0)).hatalar).toEqual([])

  await page.setViewportSize({ width: 1333, height: 800 })
  await expect.poll(() => genislikler(page)).toEqual([560, 560])

  // sayfadan yeni kök → ikinci yuva kapanır
  await page.locator('.dui-drawer-backdrop').click({ position: { x: 20, y: 400 } })
  await expect(page.locator('.dui-drawer-backdrop')).toBeHidden()
  // satıra sayfa payı içinden tıklanır (1333 − 2 × 560 = 213 px)
  await satirlar(page).nth(1).click({ position: { x: 100, y: 12 } })
  await expect.poll(() => new URL(page.url()).searchParams.getAll('cekmece').length).toBe(1)
  await expect(cekmeceler(page)).toHaveCount(1)
  await expect(dock(page)).toBeHidden()
})

// Tur 37-P (karar 2026-10-03): kökten art arda iki sipariş → kök (ürün) yerinde, ikinci yuva son sipariş; ikinci
// yuvanın geri oku masaüstünde görünür ve yuvanın kendi geçmişinde geri gider
test('Tur 37-P: 1440 — kök ürün sabit; içinden iki sipariş ikinci yuvada üst üste; geri oku önceki siparişe döner', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await ac(page, '/app/urunler', 1)
  await satiraTikla(page, 0)
  const kok = cekmeceler(page).first()
  await expect(kok.locator('h2.dui-drawer__title')).not.toHaveText(/#\d+$/)
  const urunAdi = (await kok.locator('h2.dui-drawer__title').textContent())?.trim() ?? ''
  await kok.getByRole('tab', { name: /Sipariş/ }).first().click()
  const satir = kok.getByRole('grid', { name: 'Ürünün sipariş kalemleri' }).locator('[role=row]:not(.dui-table__row--head)')
  await satir.first().click({ position: { x: 40, y: 12 } })
  await expect(cekmeceler(page)).toHaveCount(2)
  const ikinci = cekmeceler(page).nth(1)
  await expect(ikinci.locator('h2.dui-drawer__title')).not.toHaveText(/#\d+$/)
  const ilkSiparis = (await ikinci.locator('h2.dui-drawer__title').textContent())?.trim() ?? ''
  // ikinci sipariş: farklı numaralı ilk satır
  const sonraki = await satir.evaluateAll((els, ilk) => els.findIndex((e) => !(e.textContent ?? '').includes(ilk)), ilkSiparis)
  expect(sonraki).toBeGreaterThan(-1)
  await satir.nth(sonraki).click({ position: { x: 40, y: 12 } })
  await expect(ikinci.locator('h2.dui-drawer__title')).not.toHaveText(ilkSiparis)
  await expect(cekmeceler(page)).toHaveCount(2)
  await expect(dock(page)).toBeHidden()
  await expect(cekmeceler(page).first().locator('h2.dui-drawer__title')).toHaveText(urunAdi) // kök değişmedi
  const k = await cekmeceler(page).evaluateAll((els) => els.map((e) => e.getBoundingClientRect()).map((b) => ({ sol: b.left, sag: b.right })))
  expect(Math.round(k[0]!.sag)).toBe(1440) // kök sağda sabit
  expect(k[1]!.sag).toBeLessThanOrEqual(k[0]!.sol + 0.5)
  expect(await genislikler(page)).toEqual([560, 560])
  // Tur 37-P2 (KAPI ekran incelemesi): kök yalnız kendini gösterir — kırıntı tek öğe, geri denetimi yok; ikinci yuvada TEK
  // görünür geri denetimi; ikinci yuvanın kırıntısı kök adıyla başlar, tekrar yok; "Genişlet" yazılı (geri oku sanılmaz)
  const kokKirinti = cekmeceler(page).first().locator('.dui-drawer__crumbs .dui-crumb')
  await expect(kokKirinti).toHaveText([urunAdi])
  await expect(cekmeceler(page).first().locator('.dui-drawer__back:visible')).toHaveCount(0)
  await expect(cekmeceler(page).first().getByRole('button', { name: 'Genişlet' })).toHaveText('Genişlet')
  await expect(ikinci.locator('.dui-drawer__back:visible')).toHaveCount(1)
  const ikinciKirinti = await ikinci.locator('.dui-drawer__crumbs .dui-crumb').allTextContents()
  expect(ikinciKirinti.map((x) => x.trim())).toEqual([urunAdi, ilkSiparis, (await ikinci.locator('h2.dui-drawer__title').textContent())?.trim() ?? ''])
  await ekran(page, '1440-kok-urun-ikinci-siparis-2')
  const geri = ikinci.locator('.dui-drawer__back')
  await expect(geri).toBeVisible()
  await expect(geri).toContainText(ilkSiparis)
  await geri.click()
  await expect(ikinci.locator('h2.dui-drawer__title')).toHaveText(ilkSiparis)
  await expect(cekmeceler(page).first().locator('h2.dui-drawer__title')).toHaveText(urunAdi)
  await expect(geri).toBeHidden() // geçmiş bitti: masaüstünde geri oku yok, kapat düğmesi var
  // ikinci yuvanın kırıntısındaki kök adı: ikinci yuva kapanır, kök kalır
  await ikinci.locator('.dui-drawer__crumbs').getByRole('button', { name: urunAdi }).click()
  await expect(cekmeceler(page)).toHaveCount(1)
  await expect(cekmeceler(page).first().locator('h2.dui-drawer__title')).toHaveText(urunAdi)
})

/** Fiyat hikâyesi grafiğinin x etiketleri / y tikleri / svg kutusu (ekran px) ve yazı yüksekliği. */
async function fiyatGrafigi(p: Page) {
  const svg = p.locator('.dui-drawer').first().getByRole('img', { name: /Fiyat hikâyesi/ })
  await expect(svg).toBeVisible()
  await yerlesimOtursun(p)
  return svg.evaluate((s) => {
    const k = s.getBoundingClientRect()
    const kutu = (e: Element) => {
      const b = e.getBoundingClientRect()
      return { metin: e.textContent ?? '', sol: b.left - k.left, sag: b.right - k.left, yuk: b.height }
    }
    return {
      svg: { genislik: Math.round(k.width), yukseklik: Math.round(k.height), viewBox: s.getAttribute('viewBox') },
      x: Array.from(s.querySelectorAll('.dui-line__xlabel')).map(kutu),
      y: Array.from(s.querySelectorAll('.dui-plot__tick--y')).map(kutu),
      yaziPx: Number.parseFloat(getComputedStyle(s.querySelector('.dui-plot__tick')!).fontSize) * (k.width / Number(s.getAttribute('viewBox')!.split(' ')[2])),
    }
  })
}

for (const ortak of [560, 420]) {
  test(`Tur 37-E: ürün çekmecesi ${ortak} px — Fiyat hikâyesi etiketleri kesişmez, kutuda; yazı okunur; liste tek numaralı`, async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 1000 })
    await ac(page, '/app/urunler', 1)
    // ortak anahtar (37-E) + eski tür anahtarı (26-A; yalnız "önce" ölçümünde eski kodu aynı genişliğe getirir, yenisi yok sayar)
    await page.evaluate((g) => {
      localStorage.setItem('denk-cekmece-ortak-genislik', String(g))
      localStorage.setItem('denk-cekmece-genislik', JSON.stringify({ urun: g }))
    }, ortak)
    await page.reload()
    await ac(page, '/app/urunler', 1)
    await satiraTikla(page, 0)
    await expect(cekmeceler(page)).toHaveCount(1)
    expect(await genislikler(page)).toEqual([ortak])
    const g = await fiyatGrafigi(page)
    const x = g.x.filter((b) => b.metin !== '').sort((a, b) => a.sol - b.sol)
    expect(x.length).toBeGreaterThanOrEqual(1)
    for (let i = 1; i < x.length; i++) expect(x[i]!.sol, `${x[i - 1]!.metin} / ${x[i]!.metin}`).toBeGreaterThanOrEqual(x[i - 1]!.sag)
    for (const b of [...x, ...g.y]) {
      expect(b.sol, b.metin).toBeGreaterThanOrEqual(-0.5)
      expect(b.sag, b.metin).toBeLessThanOrEqual(g.svg.genislik + 0.5)
    }
    // ay etiketi kısa Türkçe ("Eki 23"), ham "2023-10" değil
    for (const b of x) expect(b.metin).not.toMatch(/^\d{4}-\d{2}$/)
    // yazı küçülmez/şişmez: 12 px tik yazısı ekranda 11–13 px
    expect(g.yaziPx).toBeGreaterThanOrEqual(11)
    expect(g.yaziPx).toBeLessThanOrEqual(13)
    const liste = cekmeceler(page).first().getByRole('list', { name: 'Değişim noktaları' })
    const satirlar = (await liste.count()) ? await liste.getByRole('listitem').allTextContents() : []
    for (const s of satirlar) expect(s).not.toMatch(/^\d+ · /)
    olcum[`urun-${ortak}`] = { ...g, liste: satirlar }
    await ekran(page, `urun-fiyat-hikayesi-${ortak}`)
    await page.evaluate(() => {
      localStorage.removeItem('denk-cekmece-ortak-genislik')
      localStorage.removeItem('denk-cekmece-genislik')
    })
  })
}
