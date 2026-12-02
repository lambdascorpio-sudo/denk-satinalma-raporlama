import { expect, test } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { join } from 'node:path'
import { ac, indirVeSay, izgara, klavyeyleSec, menuOgesi } from './yardimci'

// TARAMA-18D §2 · KAPI kararı: seçim varsa `e` = düğme = çubuk = SEÇİM; seçim süzgeçten bağımsız; 401 → giriş ekranı.
// Tur 56: masaüstünde sayfanın Excel'i "⋯" menüsünde ("düğme" = menü öğesi); seçim varken öğe kapsam alt menüsünü açar
// (Tümü / Seçili (N)) — "Seçili (N)" eski "Seçimi Excel'e aktar (N)" düğmesinin yerinde.
// Uydurma veri: 60 sipariş · 8 tedarikçi · 12 ürün · 6 teklif grubu (e2e/sunucu_e2e.py), hepsi firma Z01.
// Tur 62-D: sayım vakaları genel süzgeç ?firma=Z01 ile koşar. Paralel işçideki dosyalar ortak DB'ye geçici veri ekler
// (m29b nakliye, cekmece-tiklama 47 ürün, yetki-profili Z02); bunlar KENDİ firmalarındadır → Z01 sayıları değişmez.
// Eski hâlde öbür işçinin eklediği ürün ekran okuması ile indirme arasına düşüp Harcama'da 13 ≠ 12 veriyordu.
let FIRMA = ''
test.beforeAll(() => {
  const db = join(process.env.E2E_GECICI ?? '.', 'db', 'procurement.db')
  const kod = "import sqlite3,sys; print(sqlite3.connect(sys.argv[1]).execute(\"SELECT id FROM companies WHERE code='Z01'\").fetchone()[0])"
  FIRMA = execFileSync(process.env.E2E_PYTHON ?? 'python', ['-c', kod, db]).toString().trim()
})
/** Yola genel firma süzgecini ekler (Z01 — ortak tohumun firması). */
const z01 = (yol: string) => `${yol}${yol.includes('?') ? '&' : '?'}firma=${FIRMA}`
const SAYFALAR = [
  { ad: 'sipariş', yol: '/app/siparisler', dugme: 'siparis-excel', tum: 60 },
  { ad: 'tedarikçi', yol: '/app/tedarikciler', dugme: 'tedarikci-excel', tum: 8 },
  { ad: 'ürün', yol: '/app/urunler', dugme: 'urun-excel', tum: 12 },
  { ad: 'kalem', yol: '/app/siparisler?gorunum=kalem', dugme: 'kalem-excel', tum: null },
  { ad: 'teklif', yol: '/app/teklifler', dugme: 'teklif-excel', tum: 6 },
]

for (const s of SAYFALAR) {
  test.describe(`Excel: ${s.ad}`, () => {
    test('seçim Excel’i satır sayısı = seçili (çubuk, düğme, e)', async ({ page }) => {
      await ac(page, z01(s.yol), 4)
      await klavyeyleSec(page, 3)
      expect(await indirVeSay(page, () => page.locator('[data-testid=secim-excel]').click(), `${s.dugme}-cubuk`)).toBe(3)
      await (await menuOgesi(page, `[data-testid=${s.dugme}]`)).click()
      const kapsam = page.getByTestId('excel-kapsam')
      const secili = kapsam.getByRole('menuitem', { name: 'Seçili (3)', exact: true })
      await expect(secili).toBeVisible()
      expect(await indirVeSay(page, () => secili.click(), `${s.dugme}-dugme`)).toBe(3)
      await izgara(page).focus()
      expect(await indirVeSay(page, () => page.keyboard.press('e'), `${s.dugme}-e`)).toBe(3)
    })

    if (s.tum !== null) {
      test('seçim yokken e = düğme = ekrandaki liste', async ({ page }) => {
        await ac(page, z01(s.yol), 1)
        const dugme = await menuOgesi(page, `[data-testid=${s.dugme}]`)
        expect(await indirVeSay(page, () => dugme.click(), `${s.dugme}-tum`)).toBe(s.tum)
        await izgara(page).focus()
        expect(await indirVeSay(page, () => page.keyboard.press('e'), `${s.dugme}-tum-e`)).toBe(s.tum)
      })
    }
  })
}

for (const s of [
  { ad: 'sipariş', yol: '/app/siparisler', ara: 'siparis-ara' },
  { ad: 'ürün', yol: '/app/urunler', ara: 'urun-ara' },
]) {
  test(`Excel: ${s.ad} seçimi süzgeç değişse de seçimde kalır`, async ({ page }) => {
    await ac(page, s.yol, 4)
    await klavyeyleSec(page, 3)
    await page.locator(`[data-testid=${s.ara}]`).first().fill('zzzz-hic-yok')
    await expect(page.locator('[data-testid=secim-cubugu]')).toContainText(/görünmüyor/)
    expect(await indirVeSay(page, () => page.locator('[data-testid=secim-excel]').click(), `${s.ara}-suzgec`)).toBe(3)
  })
}

for (const yol of ['düğme', 'e'] as const) {
  test(`oturum düşünce indirme (${yol}) → giriş ekranı, ham JSON sayfası değil`, async ({ page, context }) => {
    await ac(page, '/app/siparisler', 1)
    const once = new URL(page.url()).pathname
    await context.clearCookies()
    if (yol === 'düğme') await (await menuOgesi(page, '[data-testid=siparis-excel]')).click()
    else {
      await izgara(page).focus()
      await page.keyboard.press('e')
    }
    await expect(page.locator('input[type=password]')).toBeVisible()
    expect(new URL(page.url()).pathname).toBe(once)
    expect(await page.locator('body').innerText()).not.toContain('"detail"')
  })
}

// Tur 19A1 — ekran tablosu Excel'i (Risk, Süreç ve uyum, Performans, Mali İşler): indirilen VERİ sayfası satırı =
// ekrandaki tablonun satırı. DataTable sanal liste çizdiği için ekrandaki satır `aria-rowcount − 1`'den okunur;
// tablo boşsa (gerçek sıfır kartı) 0. Mali İşler'in ana tablosu "Peşin ve kart" kartının çubuk satırlarıdır.
async function tabloSatiri(page: import('@playwright/test').Page, etiket: string): Promise<number> {
  const g = page.locator(`[role=grid][aria-label="${etiket}"]`)
  if ((await g.count()) === 0) return 0
  // Tur 59: sayfalı tabloda ızgara o sayfanın satırını çizer; tablonun satırı gezgindeki "a–b / N"nin N'i (Excel tümünü verir)
  const gezgin = page.locator(`nav[aria-label="${etiket} sayfaları"]`)
  if ((await gezgin.count()) > 0) {
    const m = /\/\s*([\d.]+)/.exec((await gezgin.first().locator('.dui-num').first().textContent()) ?? '')
    expect(m, 'sayfa gezgini toplamı okunamadı').not.toBeNull()
    return Number(m![1]!.replace(/\./g, ''))
  }
  return Number(await g.first().getAttribute('aria-rowcount')) - 1
}

for (const s of [
  { sekme: 'tek', etiket: 'Tek kaynaklı ürünler' },
  { sekme: 'gecikmis', etiket: 'Gecikmiş siparişler' },
  { sekme: 'faturasiz', etiket: 'Faturası gelmemiş tedarikçiler' },
  { sekme: 'oynak_tek_kaynak', etiket: 'Oynak tek kaynak' },
  // Tur 61-E3: tohumda dolu (onay eşiği 1.500 TL → 3 sipariş) — dolu indirme yolu düğme ve `e` ile koşar
  { sekme: 'onay', etiket: 'Onay kaydı boş siparişler', dolu: true },
]) {
  test(`Excel: Risk › ${s.sekme} — indirilen satır = ekrandaki satır (düğme ve e)`, async ({ page }) => {
    await page.goto(z01(`/app/risk?tur=${s.sekme}`))
    await expect(page.locator('[role=tabpanel] :is([role=grid], .dui-notice, .dui-nodata, .dui-empty-state)').first()).toBeVisible()
    const ekran = await tabloSatiri(page, s.etiket)
    if (s.dolu) expect(ekran, 'tohumda dolu sekme').toBeGreaterThan(0)
    if (ekran > 0) {
      const dugme = await menuOgesi(page, '[data-testid=risk-excel]')
      expect(await indirVeSay(page, () => dugme.click(), `risk-${s.sekme}`)).toBe(ekran)
      await page.locator('body').click({ position: { x: 5, y: 5 } })
      expect(await indirVeSay(page, () => page.keyboard.press('e'), `risk-${s.sekme}-e`)).toBe(ekran)
    } else {
      // Tur 52a-P1b: ekrandaki tablo boşsa menü öğesi kilitli + neden (boş dosya indirilmez); Tur 61-E3: `e` de aynı
      // kilide uyar — indirme olmaz
      const dugme = await menuOgesi(page, '[data-testid=risk-excel]', { kilitli: true })
      await expect(dugme).toHaveAttribute('title', /İndirilecek satır yok/)
      await page.keyboard.press('Escape')
      await page.locator('body').click({ position: { x: 5, y: 5 } })
      const istekler: string[] = []
      const dinle = (r: import('@playwright/test').Request) => {
        if (new URL(r.url()).pathname.startsWith('/api/export/')) istekler.push(r.url())
      }
      page.on('request', dinle)
      await page.keyboard.press('e')
      // `e` işleyicisi keydown içinde eşzamanlı istek açar; iki kare sonra açılmadıysa açılmayacak (sabit bekleme yok)
      await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
      page.off('request', dinle)
      expect(istekler, '`e` boş sekmede dışa aktarma isteği açmaz').toEqual([])
    }
  })
}

test('Excel: Risk › Kilitli sekmesinde Excel kilitli (neden yazılı), indirme yok', async ({ page }) => {
  await page.goto('/app/risk?tur=kilitli')
  await expect(page.locator('[data-testid=risk-kilitli], .dui-notice').first()).toBeVisible()
  // Mesaj 40 (Tur 52 P1): kapalı eylem gizlenmez — "⋯" menüsünde kilitli + neden; seçilince bir şey yapmaz
  const dugme = await menuOgesi(page, '[data-testid=risk-excel]', { kilitli: true })
  await expect(dugme).toHaveAttribute('title', /Kilitli türlerde tablo yok/)
  await expect(dugme).not.toHaveAttribute('data-url', /.+/)
})

test('Excel: Süreç ve uyum — Onay kaydı boş tablosu = ekrandaki satır', async ({ page }) => {
  await page.goto(z01('/app/analizler/surec-uyum'))
  const dugme = await menuOgesi(page, '[data-testid=uyum-excel]')
  await expect(page.locator('.dui-card', { hasText: 'onay kaydı boş' }).first()).toBeVisible()
  const ekran = await tabloSatiri(page, 'Eşik üstü onay kaydı boş siparişler')
  expect(await indirVeSay(page, () => dugme.click(), 'uyum')).toBe(ekran)
})

test('Excel: Performans — Tedarikçi karnesi = ekrandaki satır; analiz kilitliyken ekranda da Excel’de de tablo yok', async ({ page }) => {
  // Uydurma veride teslim durumu sütunu yok → OTIF analizi kilitli: ekran karneyi çizmez (kilit kartı), Excel 0 satır.
  // Kapsam (≥N kalem / Tümü) adrese geçişi vitest'te (t19a1), satır = API pytest'te (test_t19a1_ekran_excel).
  await page.goto(z01('/app/analizler/performans'))
  const dugme = await menuOgesi(page, '[data-testid=performans-excel]')
  await expect(page.locator(':is([role=grid][aria-label="Tedarikçi karnesi"], .dui-locked)').first()).toBeVisible()
  const ekran = await tabloSatiri(page, 'Tedarikçi karnesi')
  expect(await indirVeSay(page, () => dugme.click(), 'performans')).toBe(ekran)
  await page.locator('body').click({ position: { x: 5, y: 5 } })
  expect(await indirVeSay(page, () => page.keyboard.press('e'), 'performans-e')).toBe(ekran)
})

test('Excel: Mali İşler — Peşin ve kart satırı = ekrandaki çubuk satırı', async ({ page }) => {
  await page.goto(z01('/app/analizler/nakit-vade'))
  const kart = page.locator('.dui-card', { hasText: 'Peşin ve kartla ödeme payı' }).first()
  await expect(kart.locator('.dui-hbar').first()).toBeVisible()
  const ekran = await kart.locator('.dui-hbar').count()
  expect(ekran).toBeGreaterThan(0)
  expect(await indirVeSay(page, async () => (await menuOgesi(page, '[data-testid=mali-isler-excel]')).click(), 'mali-isler')).toBe(ekran)
})

// Tur 19A2 — Harcama (Analiz), Fiyat, Tedarikçi portföyü, Keşfet: indirilen ANA veri sayfası satırı = ekrandaki tablo
// satırı (tablo kilitli ya da boşsa ekranda da Excel'de de 0). Kart sayfalarının satır = API eşitliği pytest'te
// (test_t19a2_ekran_excel), adres/görünüm seçimi vitest'te (t19a2).
test('Excel: Harcama — Ürünler tablosu = ekrandaki satır (düğme ve e)', async ({ page }) => {
  await page.goto(z01('/app/analizler/harcama'))
  const dugme = await menuOgesi(page, '[data-testid=harcama-excel]')
  await expect(page.locator(':is([role=grid][aria-label="Ürünler (harcamaya göre)"], .dui-locked, .dui-notice)').first()).toBeVisible()
  const ekran = await tabloSatiri(page, 'Ürünler (harcamaya göre)')
  expect(await indirVeSay(page, () => dugme.click(), 'harcama')).toBe(ekran)
  await page.locator('body').click({ position: { x: 5, y: 5 } })
  expect(await indirVeSay(page, () => page.keyboard.press('e'), 'harcama-e')).toBe(ekran)
})

test('Excel: Fiyat — Kardeş firma fiyat farkı = ekrandaki satır', async ({ page }) => {
  await page.goto(z01('/app/analizler/fiyat'))
  const kart = page.locator('.dui-card', { hasText: 'Kardeş firma fiyat farkı' }).first()
  await expect(kart.locator(':is([role=grid], .dui-notice)').first()).toBeVisible()
  const ekran = await tabloSatiri(page, 'Kardeş firma fiyat farkı')
  expect(await indirVeSay(page, async () => (await menuOgesi(page, '[data-testid=fiyat-excel]')).click(), 'fiyat')).toBe(ekran)
})

test('Excel: Tedarikçi portföyü — Segmentler = ekrandaki çubuk satırı', async ({ page }) => {
  await page.goto(z01('/app/analizler/tedarikci-portfoyu'))
  // mesaj18: alt başlık (i) içinde — kart başlığından bulunur
  const kart = page.locator('.dui-card', { has: page.locator('.dui-card__title', { hasText: 'Segmentler' }) }).first()
  await expect(kart.locator('.dui-hbar').first()).toBeVisible()
  const ekran = await kart.locator('.dui-hbar').count()
  expect(ekran).toBeGreaterThan(0)
  expect(await indirVeSay(page, async () => (await menuOgesi(page, '[data-testid=portfoy-excel]')).click(), 'portfoy')).toBe(ekran)
})

for (const g of [
  { yol: '', ad: 'firma × harcama' },
  { yol: '?boyut=tedarikci&olcu=siparis_sayisi', ad: 'tedarikçi × sipariş' },
  { yol: '?boyut=firma&olcu=harcama&boyut2=tedarikci', ad: 'firma × tedarikçi' },
]) {
  test(`Excel: Keşfet ${g.ad} — kırılım tablosu = ekrandaki satır (düğme ve e)`, async ({ page }) => {
    await page.goto(z01(`/app/analizler/kesfet${g.yol}`))
    const dugme = await menuOgesi(page, '[data-testid=kesfet-excel]')
    const grid = page.locator('[role=grid]').last()
    await expect(grid).toBeVisible()
    const ekran = Number(await grid.getAttribute('aria-rowcount')) - 1
    expect(ekran).toBeGreaterThan(0)
    expect(await indirVeSay(page, () => dugme.click(), 'kesfet')).toBe(ekran)
    await page.locator('body').click({ position: { x: 5, y: 5 } })
    expect(await indirVeSay(page, () => page.keyboard.press('e'), 'kesfet-e')).toBe(ekran)
  })
}
