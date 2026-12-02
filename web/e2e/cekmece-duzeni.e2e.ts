import { expect, test, type Page } from '@playwright/test'
import { join } from 'node:path'
import { ac, ortusmeler, satiraTikla, satirlar } from './yardimci'

/**
 * Tur 22-B — çekmece çalışma düzeni (mesaj18 §B): iki ilişkili çekmece yan yana → pencere daralınca en eski dock'a
 * çip olur → sayfa kapsamı değişince çip/çekmece kendi (açıldığı) kapsamını söyler; "Sayfaya uy" yalnız çekmeceyi çeker.
 * CEKMECE_EKRAN=<dizin> verilirse 1440 / 1920 / 390 ekran görüntüleri oraya yazılır.
 */
const EKRAN = process.env.CEKMECE_EKRAN

async function ekran(p: Page, ad: string) {
  if (EKRAN) await p.screenshot({ path: join(EKRAN, `${ad}.png`) })
}

const cekmeceler = (p: Page) => p.locator('.dui-drawer')
const dock = (p: Page) => p.getByRole('region', { name: 'Küçültülen çekmeceler' })

test('iki çekmece yan yana (zincir) + dock’a küçülme + kapsam farklı çip', async ({ page }) => {
  // Tur 37-E: tüm çekmeceler ORTAK 560; sığmazsa eskiler sıkışmaz, en eski dock'a iner
  await page.setViewportSize({ width: 1920, height: 1000 })
  await ac(page, '/app/urunler', 2)
  await satiraTikla(page, 0)
  const urun = cekmeceler(page).first()
  await expect(urun).toBeVisible()
  // başlık veri gelene kadar "Ürün #id" yedeğidir; adı veri gelince oku
  await expect(urun.locator('h2')).not.toHaveText(/#\d+$/)
  const urunAdi = (await urun.locator('h2').textContent())?.trim() ?? ''
  expect(urunAdi).not.toBe('')

  // ürün → tedarikçi: ilişkili zincir
  await urun.getByRole('tab', { name: /Tedarikçiler/ }).click()
  await urun.getByRole('grid', { name: 'Ürünün tedarikçileri' }).locator('[role=row]:not(.dui-table__row--head)').first().click({ position: { x: 40, y: 12 } })
  await expect(cekmeceler(page)).toHaveCount(2)
  await expect(page.locator('.dui-drawer-root')).toHaveClass(/dui-drawer-root--yan/)
  await expect(page.locator('.dui-drawer--zincir-teal')).toHaveCount(2)
  await expect(page.locator('.dui-drawer__bag')).toHaveCount(1)
  // yeni olan (tedarikçi) en solda, sayfanın yanında
  const [eski, yeni] = [await cekmeceler(page).nth(0).boundingBox(), await cekmeceler(page).nth(1).boundingBox()]
  expect(yeni!.x).toBeLessThan(eski!.x)
  expect(Math.round(yeni!.width)).toBe(560)
  expect(Math.round(eski!.width)).toBe(560)
  await expect(page.locator('.dui-drawer-backdrop')).toBeVisible() // odak modu
  await ekran(page, '22b-1920-iki-cekmece-zincir')

  // pencere daralır → en eski (ürün) dock'a çip olur. Tur 37-N: yalnız 2 × 420 bile sığmayınca (1100'de ikisi yan yana)
  await page.setViewportSize({ width: 820, height: 900 })
  await expect(cekmeceler(page)).toHaveCount(1)
  await expect(dock(page).getByRole('button', { name: new RegExp(`^${urunAdi.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}`) })).toBeVisible()

  // sayfa kapsamı değişir (adres; uygulama yeniden yüklenmez) → çip ve çekmece açıldıkları kapsamı söyler
  const yil = new Date().getFullYear()
  await page.evaluate((y) => {
    const u = new URL(location.href)
    u.searchParams.set('yil', String(y))
    history.pushState(history.state, '', u)
    dispatchEvent(new PopStateEvent('popstate', { state: history.state }))
  }, yil)
  const cip = dock(page).locator('.dui-dock__chip--farkli')
  await expect(cip).toHaveCount(1)
  await expect(cip).toContainText('Tüm yıllar · Tüm firmalar')
  const serit = cekmeceler(page).first().getByTestId('cekmece-kapsam-farkli')
  await expect(serit).toContainText(`Sayfa: ${yil}`)
  await ekran(page, '22b-820-dock-kapsam-farkli')
  // Tur 35-A: dock çekmece gövdesini örtmez (820 = 'üst' kip, tek çekmece sayfanın üstünde → sayfa payı yok)
  expect((await ortusmeler(page, 0)).hatalar).toEqual([])
  await serit.getByRole('button', { name: 'Sayfaya uy' }).click()
  await expect(serit).toBeHidden()
  await expect(cip).toHaveCount(1) // çip kendiliğinden değişmez
  expect(page.url()).toContain(`yil=${yil}`) // ters yön yok: sayfa kapsamı yerinde

  // pencere genişler → çip geri gelir: kök (ürün) + ikinci yuva (tedarikçi) yan yana
  await page.setViewportSize({ width: 1920, height: 1000 })
  await expect(cekmeceler(page)).toHaveCount(2)
  await expect(dock(page)).toBeHidden()
  await expect(page.locator('.dui-drawer--zincir-teal')).toHaveCount(2)

  // telefon: tek çekmece tam ekran — Tur 37-P: görünen ikinci yuva, kök dock çipinde
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(cekmeceler(page)).toHaveCount(1)
  await expect(dock(page).locator('.dui-dock__chip')).toHaveCount(1)
  await ekran(page, '22b-390-tam-ekran-dock')
  // Tur 35-A: telefonda da dock tam ekran çekmecenin gövdesini örtmez (sayfa payı telefonda yok → yalnız dock satırları)
  expect((await ortusmeler(page)).hatalar.filter((h) => h.startsWith('dock'))).toEqual([])

  await page.setViewportSize({ width: 1920, height: 1000 })
  await expect(cekmeceler(page)).toHaveCount(2)
  await page.locator('.dui-drawer-backdrop').click({ position: { x: 20, y: 400 } })
  await expect(page.locator('.dui-drawer-backdrop')).toBeHidden() // sayfaya tıklama odağı geri verir
  await satiraTikla(page, 1)
  // Tur 37-P (eskiden 37-E: üçüncü açılınca en eski dock'a): sayfadan açılan YENİ KÖK → eski kök + ikinci yuva kapanır;
  // en çok 2 çekmece, dock'a itme yok
  await expect(cekmeceler(page)).toHaveCount(1)
  await expect(dock(page)).toBeHidden()
  await expect(cekmeceler(page).first().locator('h2')).not.toHaveText(urunAdi)
  expect((await ortusmeler(page)).hatalar).toEqual([])
  await page.setViewportSize({ width: 2560, height: 1200 })
  await expect(cekmeceler(page)).toHaveCount(1)
  await expect(dock(page)).toBeHidden()
  // Tur 35-A: dock yokken gövde payı da yok
  expect(await page.evaluate(() => document.documentElement.style.getPropertyValue('--dui-dock-pay'))).toBe('')
  expect((await ortusmeler(page)).hatalar).toEqual([])
  await ekran(page, '37p-2560-yeni-kok')
})

test('Tur 22-D: çekmece istekleri açıldığı kapsamla; "Sayfaya uy" yeniler; odak sayfadayken Esc kapatır', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  const yil = new Date().getFullYear()
  await ac(page, '/app/urunler', 2)
  const ilk = page.waitForRequest((r) => /\/api\/analytics\/product\/\d+/.test(r.url()))
  await satiraTikla(page, 0)
  // kapsamsız açılış: parametre yok (geri uyum)
  expect(new URL((await ilk).url()).searchParams.has('year')).toBe(false)
  const urun = cekmeceler(page).first()
  await expect(urun).toBeVisible()
  await expect(urun.getByTestId('cekmece-kapsam-tum-donem')).toHaveCount(0)

  // sayfa kapsamı değişir → "Sayfaya uy" → ürün isteği yılla gider, çip "Tüm dönem" parçalarını söyler
  await page.evaluate((y) => {
    const u = new URL(location.href)
    u.searchParams.set('yil', String(y))
    history.pushState(history.state, '', u)
    dispatchEvent(new PopStateEvent('popstate', { state: history.state }))
  }, yil)
  const serit = urun.getByTestId('cekmece-kapsam-farkli')
  await expect(serit).toBeVisible()
  const yilli = page.waitForRequest((r) => /\/api\/analytics\/product\/\d+/.test(r.url()) && new URL(r.url()).searchParams.get('year') === String(yil))
  // Tur 23-A: içgörü de çekmecenin kapsamıyla yeniden alınır
  const icgoruYilli = page.waitForRequest((r) => /\/api\/icgoru\/urun\/\d+/.test(r.url()) && new URL(r.url()).searchParams.get('year') === String(yil))
  await serit.getByRole('button', { name: 'Sayfaya uy' }).click()
  await yilli
  await icgoruYilli
  await expect(urun.getByTestId('cekmece-kapsam-tum-donem')).toContainText('Tüm dönem: fiyat geçmişi, teklif bandı, tek kaynak')

  // odak sayfaya → Esc yine en yeni çekmeceyi kapatır (a11y)
  await page.locator('.dui-drawer-backdrop').click({ position: { x: 20, y: 400 } })
  await expect(page.locator('.dui-drawer-backdrop')).toBeHidden()
  await expect(cekmeceler(page)).toHaveCount(1)
  await page.keyboard.press('Escape')
  await expect(cekmeceler(page)).toHaveCount(0)
})

/** Tur 23-B — iki çekmecenin ekrandaki kutuları: ayrık mı, pencerenin içinde mi, sayfaya ≥ 480 px (Tur 34-A) kalıyor mu. */
async function kutular(p: Page) {
  return cekmeceler(p).evaluateAll((els) => els.map((e) => e.getBoundingClientRect()).map((b) => ({ sol: b.left, sag: b.right })))
}

// Tur 37-P: sayfadan açılan teklif grubu (sayfa çekmecesi) YENİ KÖKtür → önceden açık sipariş (eski kök) kapanır. Gruptan
// açılan sipariş ikinci yuvaya gelir: grup sağda yerinde, sipariş solunda; Esc ikinci yuvayı kapatır, grup kalır.
test('Tur 23-B/37-P: 1920 — sipariş açıkken teklif grubu açılır → yeni kök; gruptan sipariş → yan yana, üst üste binmez', async ({ page }) => {
  await page.setViewportSize({ width: 1920, height: 900 })
  await ac(page, '/app/siparisler', 1)
  await satiraTikla(page, 0)
  await expect(cekmeceler(page)).toHaveCount(1)
  const siparis = new URL(page.url()).searchParams.get('cekmece')
  expect(siparis).toMatch(/^siparis:\d+/)

  await ac(page, `/app/teklifler?cekmece=${encodeURIComponent(siparis!)}`, 1)
  await expect(cekmeceler(page)).toHaveCount(1)
  // odak sayfaya → bir teklif grubunu aç (sayfa çekmecesi = yeni kök)
  await page.locator('.dui-drawer-backdrop').click({ position: { x: 20, y: 400 } })
  await satiraTikla(page, 0)
  await expect.poll(() => new URL(page.url()).searchParams.getAll('cekmece').length).toBe(0)
  await expect(cekmeceler(page)).toHaveCount(1)
  expect(new URL(page.url()).searchParams.get('grup')).not.toBeNull()
  // gruptan varlık bağlantısı → ikinci yuva
  await icindenAc(page)
  await expect(cekmeceler(page)).toHaveCount(2)
  await expect(page.locator('.dui-drawer-root')).toHaveCount(1)
  await expect(page.locator('.dui-drawer-root')).toHaveClass(/dui-drawer-root--yan/)
  const [kok, ikinci] = await kutular(page)
  // kök (grup) sağda sabit; ikinci yuva solunda; aralıklar ayrık; toplam sayfaya ≥ 480 px bırakır
  expect(ikinci!.sag).toBeLessThanOrEqual(kok!.sol + 0.5)
  expect(Math.round(kok!.sag)).toBe(1920)
  expect(ikinci!.sol).toBeGreaterThanOrEqual(480)
  await expect(cekmeceler(page).first().locator('h2')).not.toHaveText(/^Sipariş/)
  await ekran(page, '23b-1920-grup-ve-siparis')

  // Esc ikinci yuvayı kapatır; kök grup kalır
  await page.keyboard.press('Escape')
  await expect(cekmeceler(page)).toHaveCount(1)
  expect(new URL(page.url()).searchParams.get('grup')).not.toBeNull()
  expect(new URL(page.url()).searchParams.getAll('cekmece')).toEqual([])
})

/** Tur 37-P: kök çekmecenin (DOM'da ilk) içindeki ilk varlık bağlantısını (tedarikçi/ürün/sipariş) açar → ikinci yuva. */
async function icindenAc(page: Page) {
  const kok = cekmeceler(page).first()
  // teklif grubunun Özet sekmesinde varlık bağlantısı yok → Teklifler sekmesindeki tedarikçi
  const sekme = kok.getByRole('tab', { name: /^Teklifler/ })
  if (await sekme.count()) await sekme.first().click()
  await kok.locator('button.dui-entity').first().click()
  await expect.poll(() => new URL(page.url()).searchParams.getAll('cekmece').length).toBe(1)
}

/** Çekmece gövdesinde yatay kaydırılan kutular (scrollWidth > clientWidth): [{ ad, px }] */
async function kaydirmalar(p: Page) {
  return cekmeceler(p).evaluateAll((els) =>
    els.flatMap((d) => {
      const ad = d.querySelector('h2')?.textContent?.trim() ?? ''
      return Array.from(d.querySelectorAll<HTMLElement>('.dui-drawer__body *'))
        .filter((e) => {
          const ox = getComputedStyle(e).overflowX
          return (ox === 'auto' || ox === 'scroll') && e.scrollWidth > e.clientWidth + 1
        })
        .map((e) => ({ ad, kutu: e.getAttribute('aria-label') ?? e.className, px: e.scrollWidth - e.clientWidth }))
    }),
  )
}

/** Tur 37-P: teklif grubunu (sayfa çekmecesi = KÖK) açar, içinden varlık → ikinci yuva. */
async function siparisVeGrup(page: Page) {
  await ac(page, '/app/teklifler', 1)
  await satiraTikla(page, 0)
  await expect(cekmeceler(page)).toHaveCount(1)
  await icindenAc(page)
}

test('Tur 26-A/37-E/37-N: 1920 — iki çekmece 560 px yan yana örtüşmez; Genişlet ORTAK değeri 860 yapar (ikisi birlikte); hatırlanır; tablolar kaymaz', async ({ page }) => {
  await page.setViewportSize({ width: 1920, height: 1000 })
  await siparisVeGrup(page)
  await expect(cekmeceler(page)).toHaveCount(2)
  let [eski, yeni] = await kutular(page)
  expect(Math.round(yeni!.sag - yeni!.sol)).toBe(560)
  expect(Math.round(eski!.sag - eski!.sol)).toBe(560)
  expect(yeni!.sag).toBeLessThanOrEqual(eski!.sol + 0.5)
  expect(yeni!.sol).toBeGreaterThanOrEqual(480)
  // teklif grubu tablosu 560'ta yatay kaymaz (23-B'de 420'de 79 px kayıyordu)
  expect(await kaydirmalar(page)).toEqual([])

  // ikinci yuva (en solda) genişletilir → ORTAK 860 (Tur 37-E). Tur 37-N: 1920'de 2 × 860 = 1720 pencereye sığar →
  // ikisi yan yana 860 (sayfa payı 200), dock yok; 1440'ta ikisi birlikte eşit daralır (720 + 720)
  const grup = cekmeceler(page).nth(1)
  await grup.getByRole('button', { name: 'Genişlet' }).click()
  await expect.poll(async () => (await kutular(page)).map((b) => Math.round(b.sag - b.sol))).toEqual([860, 860])
  await expect(dock(page)).toBeHidden()
  expect((await ortusmeler(page, 200)).hatalar).toEqual([])
  await page.setViewportSize({ width: 1440, height: 1000 })
  await expect.poll(async () => (await kutular(page)).map((b) => Math.round(b.sag - b.sol))).toEqual([720, 720])
  expect((await ortusmeler(page, 0)).hatalar).toEqual([])

  // hatırlama: sayfa yeniden yüklenir → ortak değer yine 860; 2560'ta ikisi de 860 yan yana ("Daralt" görünür)
  await page.reload()
  await page.setViewportSize({ width: 2560, height: 1000 })
  await expect(cekmeceler(page)).toHaveCount(2)
  await expect.poll(async () => (await kutular(page)).map((b) => Math.round(b.sag - b.sol))).toEqual([860, 860])
  await cekmeceler(page).nth(1).getByRole('button', { name: 'Daralt' }).click()
  await expect.poll(async () => (await kutular(page)).map((b) => Math.round(b.sag - b.sol))).toEqual([560, 560])
  await page.setViewportSize({ width: 1920, height: 1000 })
  await expect.poll(async () => (await kutular(page)).map((b) => Math.round(b.sag - b.sol))).toEqual([560, 560])
  ;[eski, yeni] = await kutular(page)
  expect(yeni!.sag).toBeLessThanOrEqual(eski!.sol + 0.5)

  // sürükleme: en yeni çekmecenin sol kenarı sola çekilir → ORTAK değer genişler (ikisi birlikte), sayfaya ≥ 480 kalır
  const tut = cekmeceler(page).nth(1).locator('.dui-drawer__resize')
  const k = (await tut.boundingBox())!
  await page.mouse.move(k.x + k.width / 2, k.y + 300)
  await page.mouse.down()
  await page.mouse.move(k.x - 100, k.y + 300, { steps: 5 })
  await page.mouse.up()
  // kutular DOM sırasında (eskiden yeniye): [1] = en yeni (grup)
  await expect.poll(async () => {
    const g = (await kutular(page))[1]
    return g ? Math.round(g.sag - g.sol) : 0
  }).toBeGreaterThan(600)
  await expect(cekmeceler(page)).toHaveCount(2)
  const gs = (await kutular(page)).map((b) => Math.round(b.sag - b.sol))
  expect(gs[0]).toBe(gs[1]) // Tur 37-E: hepsi aynı genişlik
  for (const b of await kutular(page)) expect(b.sol).toBeGreaterThanOrEqual(480)
  // ayrık
  const bs = await kutular(page)
  for (let i = 1; i < bs.length; i++) expect(bs[i]!.sag).toBeLessThanOrEqual(bs[i - 1]!.sol + 0.5)
})

test('Tur 26-A: Ürünün tedarikçileri tablosu 560 px çekmecede yatay kaymaz', async ({ page }) => {
  await page.setViewportSize({ width: 1920, height: 1000 })
  await ac(page, '/app/urunler', 1)
  await satiraTikla(page, 0)
  const urun = cekmeceler(page).first()
  await urun.getByRole('tab', { name: /Tedarikçiler/ }).click()
  await expect(urun.getByRole('grid', { name: 'Ürünün tedarikçileri' })).toBeVisible()
  expect(Math.round((await kutular(page))[0]!.sag - (await kutular(page))[0]!.sol)).toBe(560)
  expect(await kaydirmalar(page)).toEqual([])
})

/** Tur 26-A önce/sonra: 2560 / 1920 / 1440 / 1280 ekran görüntüsü + çekmece genişliği + yatay kaydırma ölçümü. */
test('Tur 26-A ölçüm: dört genişlikte sipariş + teklif grubu, ürün tedarikçileri', async ({ page }) => {
  test.skip(!EKRAN, 'yalnız CEKMECE_EKRAN verilince')
  const olcum: Record<string, unknown> = {}
  const etiket = process.env.CEKMECE_ETIKET ?? 'sonra'
  for (const w of [2560, 1920, 1440, 1280]) {
    await page.setViewportSize({ width: w, height: 1000 })
    await siparisVeGrup(page)
    await expect.poll(() => cekmeceler(page).count()).toBeGreaterThanOrEqual(1)
    await page.waitForTimeout(400)
    olcum[`${w}-siparis-grup`] = { kutular: await kutular(page), kaydirma: await kaydirmalar(page) }
    await ekran(page, `26a-${etiket}-${w}-siparis-grup`)
    await ac(page, '/app/urunler', 1)
    await satiraTikla(page, 0)
    const urun = cekmeceler(page).first()
    await urun.getByRole('tab', { name: /Tedarikçiler/ }).click()
    await expect(urun.getByRole('grid', { name: 'Ürünün tedarikçileri' })).toBeVisible()
    await page.waitForTimeout(300)
    olcum[`${w}-urun-tedarikciler`] = { kutular: await kutular(page), kaydirma: await kaydirmalar(page) }
    await ekran(page, `26a-${etiket}-${w}-urun-tedarikciler`)
  }
  const { writeFileSync } = await import('node:fs')
  writeFileSync(join(EKRAN!, `26a-${etiket}-olcum.json`), JSON.stringify(olcum, null, 1))
})

// ── Tur 34-A (karar 2026-10-03): "çekmeceler üst üste açılıyor, yan yana değil" — 1366 / 1440 ────────────────────

/** Sipariş çekmecesini açar, `yol` sayfasına onu taşıyarak gider; sipariş anahtarını döner. */
async function siparisTasi(page: Page, yol: string): Promise<string> {
  await ac(page, '/app/siparisler', 1)
  await satiraTikla(page, 0)
  await expect(cekmeceler(page)).toHaveCount(1)
  const siparis = new URL(page.url()).searchParams.get('cekmece')!
  expect(siparis).toMatch(/^siparis:\d+/)
  await ac(page, `${yol}?cekmece=${encodeURIComponent(siparis)}`, 2)
  await expect(cekmeceler(page)).toHaveCount(1)
  return siparis
}

for (const [w, h] of [
  [1333, 800],
  [1366, 768],
  [1440, 900],
] as const) {
  // Tur 37-N (karar 2026-10-03, ≈1333 px cihaz: "çekmeceler üst üste açılıyor, yana açılmıyor"): ikinci çekmece
  // artık dock'a İNMEZ — ikisi yan yana 560 + 560, sayfa payı w − 1120. Tur 37-P: ikinci çekmece kökün İÇİNDEN açılır
  // (sipariş → tedarikçi); sayfadan yeni kök açılınca ikinci yuva kapanır, dock'a itme yok.
  test(`Tur 34-A/37-E/37-N/37-P: ${w}×${h} — Tedarikçiler: kök sipariş + içinden tedarikçi YAN YANA 560 + 560; sayfadan yeni kök → tek çekmece; Rapor oluşturucu aynı`, async ({ page }) => {
    const pay = w - 1120
    await page.setViewportSize({ width: w, height: h })
    const siparis = await siparisTasi(page, '/app/tedarikciler')
    await cekmeceler(page).first().locator('[title="Tedarikçi çekmecesini aç"]').first().click()
    await expect.poll(() => new URL(page.url()).searchParams.getAll('cekmece').length).toBe(2)
    await expect(cekmeceler(page)).toHaveCount(2)
    await expect(page.locator('.dui-drawer-root')).toHaveClass(/dui-drawer-root--yan/)
    await expect(dock(page)).toBeHidden()
    let o = await ortusmeler(page, pay)
    expect(o).toEqual({ adet: 2, hatalar: [] })
    const [eski, yeni] = await kutular(page)
    expect(Math.round(eski!.sag)).toBe(w)
    expect(Math.round(eski!.sag - eski!.sol)).toBe(560)
    expect(Math.round(yeni!.sag - yeni!.sol)).toBe(560)
    expect(yeni!.sag).toBeLessThanOrEqual(eski!.sol + 0.5)
    await ekran(page, `37n-${w}-tedarikci-siparis`)
    const tedarikci = new URL(page.url()).searchParams.getAll('cekmece').find((c) => c.startsWith('tedarikci:'))!
    expect(tedarikci).toBeTruthy()

    expect(new URL(page.url()).searchParams.getAll('cekmece')[0]).toBe(siparis) // kök yerinde

    // Tur 37-P: sayfadan başka tedarikçi = YENİ KÖK → eski kök + ikinci yuva kapanır; tek çekmece, dock yok.
    // Satıra sayfa payı içinden tıklanır.
    await page.locator('.dui-drawer-backdrop').click({ position: { x: 20, y: 400 } })
    await satirlar(page).nth(1).click({ position: { x: Math.min(120, pay - 60), y: 12 } })
    await expect.poll(() => new URL(page.url()).searchParams.getAll('cekmece').length).toBe(1)
    await expect(cekmeceler(page)).toHaveCount(1)
    await expect(dock(page)).toBeHidden()
    expect(new URL(page.url()).searchParams.getAll('cekmece')[0]).toMatch(/^tedarikci:/)
    await ekran(page, `37p-${w}-yeni-kok`)

    // Rapor oluşturucu: aynı iki çekmece derin bağlantıyla → yan yana, dock yok, örtüşme yok
    await page.goto(`/app/raporlar/yeni?cekmece=${encodeURIComponent(tedarikci)}&cekmece=${encodeURIComponent(siparis)}`)
    await expect(cekmeceler(page)).toHaveCount(2)
    await expect(dock(page)).toBeHidden()
    o = await ortusmeler(page, pay)
    expect(o).toEqual({ adet: 2, hatalar: [] })
    await ekran(page, `37n-${w}-rapor-olusturucu`)

    // detektörün kendi sınaması: çekmece yüzeyi dışında sağ kenara sabit bir yan panel → örtüşme YAKALANIR
    await page.evaluate(() => {
      const a = document.createElement('aside')
      a.id = 'sahte-panel'
      a.setAttribute('aria-label', 'sahte panel')
      a.style.cssText = 'position:fixed;top:0;bottom:0;right:0;width:300px'
      document.body.appendChild(a)
    })
    expect((await ortusmeler(page)).hatalar.some((h) => h.includes('sahte panel'))).toBe(true)
    await page.evaluate(() => document.getElementById('sahte-panel')?.remove())
  })
}
