import { expect, test, type Page } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { join } from 'node:path'
import { satirlar, yatayTasma } from './yardimci'

/**
 * Mesaj 30 (C): tablo filtresi GERÇEK sunucuyla — Siparişler › Kalem (tutar > X + tedarikçi listeden + gizli serbest
 * alan) satır = sonuç satırı = Excel; sütun seçiciden serbest alan; görünüm kaydet → yeniden aç; Talepler durum filtresi;
 * 1280 + 390. Tohum UYDURMA (m30c_tohum.py), test sonunda geri alınır; ortak tohum değişmez.
 */
const PY = process.env.E2E_PYTHON ?? 'python'
const TOHUM = join(import.meta.dirname, 'm30c_tohum.py')
const db = () => join(process.env.E2E_GECICI ?? '.', 'db', 'procurement.db')
const tohum = (kip: 'ekle' | 'sil') => JSON.parse(execFileSync(PY, [TOHUM, db(), kip]).toString()) as { talepler: string[] }

test.describe.configure({ mode: 'serial' })
test.beforeAll(() => {
  tohum('ekle')
})
test.afterAll(() => {
  tohum('sil')
})
// Tur 62-B (BORC B12): Kalem vakasının kaydettiği "varsayılanım" görünümü vaka sonunda (kırmızı da olsa) silinir —
// kalırsa yöneticinin Siparişler › Kalem varsayılanı olup sonraki koşuları/dosyaları süzgeçli açıyordu.
const GORUNUM = 'E2E Proje A'
test.afterEach(async ({ page }) => {
  const r = await page.request.get('/api/views')
  expect(r.status()).toBe(200)
  for (const v of ((await r.json()) as { id: number; name: string }[]).filter((x) => x.name === GORUNUM))
    expect((await page.request.delete(`/api/views/${v.id}`)).status()).toBe(200)
})

const serit = (p: Page) => p.getByRole('region', { name: 'Bu tablo' })
/** Tur 39: liste sayfasında tablo denetimleri araç satırında ("Tablo araçları"); küçük/istemci tabloda şeritte */
const araclar = (p: Page) => p.getByRole('group', { name: 'Tablo araçları' }).or(serit(p))
const ozet = (p: Page) => serit(p).getByTestId('tablo-ozet')
/** sonuç satırı "N / M satır …" → [N, M] */
async function ozetSayilari(p: Page): Promise<[number, number]> {
  await expect(ozet(p)).not.toHaveAttribute('aria-busy', 'true')
  const m = /([\d.]+)\s*\/\s*([\d.]+)\s*satır/.exec((await ozet(p).textContent()) ?? '')
  expect(m, 'sonuç satırı okunamadı').not.toBeNull()
  return [Number(m![1]!.replace(/\./g, '')), Number(m![2]!.replace(/\./g, ''))]
}
/** Excel masaüstünde "⋯" menüsünün öğesidir (Tur 56): öğe görünmüyorsa "⋯" menülerini sırayla açıp bulur. */
async function menudenTikla(p: Page, testId: string): Promise<void> {
  const oge = p.getByTestId(testId)
  if (await oge.isVisible()) return oge.click()
  for (const t of await p.locator('button.dui-vmenu__trigger').filter({ visible: true }).all()) {
    await t.click()
    if (await oge.waitFor({ timeout: 1_000 }).then(() => true, () => false)) return oge.click()
    await p.keyboard.press('Escape')
  }
  throw new Error(`${testId}: "⋯" menülerinde yok`)
}
async function excelSay(p: Page, testId: string, ad: string): Promise<number> {
  const [dl] = await Promise.all([p.waitForEvent('download', { timeout: 30_000 }), menudenTikla(p, testId)])
  const yol = join(process.env.E2E_GECICI ?? '.', 'indir', `${ad}-${Date.now()}-${dl.suggestedFilename()}`)
  await dl.saveAs(yol)
  return Number(execFileSync(PY, [TOHUM, yol, 'say']).toString().trim())
}
/** "+ Filtre ekle" → alan → pencere (gizli sütun dahil; başlık hunisi yatay kaydırmada ekran dışında kalabilir). */
async function alanAc(p: Page, ad: string) {
  await araclar(p).getByRole('button', { name: 'Filtre ekle' }).click()
  const alan = p.getByRole('dialog', { name: 'Filtre ekle' })
  await alan.getByLabel('Alan ara').fill(ad)
  await alan.getByRole('button', { name: new RegExp(`^${ad}`) }).first().click()
  return p.getByRole('dialog', { name: `${ad} filtresi` })
}
async function listedenSec(d: ReturnType<Page['getByRole']>, degerler: string[]) {
  for (const v of degerler) await d.getByRole('checkbox', { name: new RegExp(`^${v}`) }).check()
  await d.getByRole('button', { name: /^Uygula/ }).click()
  await expect(d).toBeHidden()
}

test('Kalem: tutar > X + tedarikçi listeden + gizli serbest alan → satır = sonuç satırı = Excel; sütun seçici; görünüm', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 })
  await page.goto('/app/siparisler?gorunum=kalem')
  // Mesaj 37 tablo çatısı: sayım + denetimler TEK satırda ("Bu tablo" çatısı); ayrı bir araç/şerit satırı yok
  await expect(araclar(page).getByRole('button', { name: 'Filtre ekle' })).toBeVisible()
  await expect(serit(page)).toHaveCount(1)
  await expect(serit(page).getByRole('group', { name: 'Tablo araçları' })).toHaveCount(1)
  await expect(page.getByRole('group', { name: 'Tablo araçları' })).toHaveCount(1)

  // 1) Tedarikçi: başlık hunisi → değer listesinden iki tedarikçi
  await page.getByRole('button', { name: 'Tedarikçi filtresi', exact: true }).click()
  await listedenSec(page.getByRole('dialog', { name: 'Tedarikçi filtresi' }), ['E2E Tedarikci 01', 'E2E Tedarikci 02'])
  // 2) TL karşılığı > 300 (sayı penceresi)
  const tl = await alanAc(page, 'TL karşılığı')
  await tl.getByLabel('Koşul').selectOption('gt')
  await tl.getByLabel('Değer', { exact: true }).fill('300')
  await tl.getByRole('button', { name: /^Uygula/ }).click()
  await expect(tl).toBeHidden()
  // 3) "+ Filtre ekle" → gizli serbest alan (dosyadaki başlıkla) → PR-A
  await listedenSec(await alanAc(page, 'Proje Kodu'), ['PR-A'])
  await expect(serit(page).getByRole('listitem')).toHaveCount(3)

  const [n, tum] = await ozetSayilari(page)
  expect(n).toBeGreaterThan(0)
  expect(n).toBeLessThan(tum)
  await expect.poll(() => satirlar(page).count()).toBe(n)
  await expect(page.getByText(new RegExp(`${n} / ${n} kalem`))).toBeVisible()
  expect(await excelSay(page, 'kalem-excel', 'm30c-kalem')).toBe(n)

  // 4) Sütun seçiciden serbest alanı aç → değer tabloda görünür
  await araclar(page).getByRole('button', { name: 'Sütunlar' }).click()
  const sec = page.getByRole('dialog', { name: 'Sütunlar' })
  await sec.getByLabel('Sütun ara').fill('Proje')
  // adres (URL) üzerinden yazılır: işaret bir çizim sonra gelir — check() anlık durumu ister, click + bekle
  await sec.getByRole('checkbox', { name: 'Proje Kodu' }).click()
  await expect(sec.getByRole('checkbox', { name: 'Proje Kodu' })).toBeChecked()
  await sec.getByRole('button', { name: 'Kapat' }).click()
  await expect(page.getByRole('columnheader', { name: /Proje Kodu/ })).toBeVisible()
  await expect(page.locator('[role=grid]').getByText('PR-A').first()).toBeVisible()
  await expect(page.locator('[role=grid]').getByText('PR-B')).toHaveCount(0)

  // 5) Görünüm olarak kaydet (varsayılanım) → temiz adresle aç → filtreler + sütun geri gelir
  await page.getByRole('button', { name: 'Görünüm', exact: true }).click()
  await page.getByRole('menuitem', { name: /yeni görünüm olarak kaydet/ }).click()
  const kd = page.getByRole('dialog', { name: 'Görünüm olarak kaydet' })
  await kd.getByLabel('Ad').fill(GORUNUM)
  await kd.getByRole('checkbox', { name: /varsayılanım/ }).check()
  await kd.getByRole('button', { name: 'Kaydet' }).click()
  await expect(kd).toBeHidden()
  await page.goto('/app/siparisler?gorunum=kalem')
  await expect(serit(page).getByRole('listitem')).toHaveCount(3)
  expect((await ozetSayilari(page))[0]).toBe(n)
  await expect(page.getByRole('columnheader', { name: /Proje Kodu/ })).toBeVisible()
  expect(new URL(page.url()).searchParams.getAll('tf').length).toBe(3)
})

test('Talepler: durum = bekliyor filtresi → satır = sonuç satırı = Excel; satırdan talep çekmecesi (1280)', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 })
  await page.goto('/app/talepler')
  await expect(page.getByRole('heading', { level: 1, name: 'Talepler' })).toBeVisible()
  await expect(araclar(page).getByRole('button', { name: 'Filtre ekle' })).toBeVisible()

  await page.getByRole('button', { name: 'Durum filtresi', exact: true }).click()
  await listedenSec(page.getByRole('dialog', { name: 'Durum filtresi' }), ['Bekliyor'])
  const [n, tum] = await ozetSayilari(page)
  expect(n).toBe(2)
  expect(tum).toBeGreaterThanOrEqual(3)
  await expect(ozet(page)).toContainText('tutar yok: talepte fiyat yok')
  await expect.poll(() => satirlar(page).count()).toBe(2)
  await expect(page.locator('[role=grid]').getByText('Siparişe döndü')).toHaveCount(0)
  expect(await excelSay(page, 'talep-excel', 'm30c-talep')).toBe(2)

  await satirlar(page).first().click()
  await expect(page.locator('.dui-drawer .dui-drawer__tur').first()).toContainText('Talep')
})

test('390: Talepler ve kalem filtresi telefonda taşmadan açılır', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/app/talepler?tf=durum:in:bekliyor')
  await expect(page.getByRole('heading', { level: 1, name: 'Talepler' })).toBeVisible()
  await expect(page.getByTestId('tablo-ozet').first()).toContainText('2 /')
  await expect.poll(() => yatayTasma(page)).toBeLessThanOrEqual(0)
  await page.goto('/app/siparisler?gorunum=kalem&tf=amount_try:gt:300')
  await expect(page.getByTestId('tablo-ozet').first()).toBeVisible()
  await expect.poll(() => yatayTasma(page)).toBeLessThanOrEqual(0)
})

/** Mesaj 40 sayfa kipi: tablo kökü kaymaz; yatay kayan yalnız gövde kabı (başlık kabı onunla eşlenir). */
const govde = (grid: ReturnType<Page['locator']>) => grid.locator('.dui-table__govde').first()
const sonaKaydir = (grid: ReturnType<Page['locator']>) =>
  govde(grid).evaluate((el) => {
    el.scrollLeft = el.scrollWidth
  })

/** Geniş kalem tablosu (RAPOR-C kapsam dışı notları): tüm katalog sütunları açık, en sağa kaydırılmış. */
async function genisKalem(page: Page, gen: number) {
  await page.setViewportSize({ width: gen, height: 900 })
  const kat = (await (await page.request.get('/api/tablolar/kalemler/sutunlar')).json()) as { sutunlar: { anahtar: string }[] }
  const sutunlar = [...kat.sutunlar.map((s) => s.anahtar).filter((a) => a !== 'line_status'), 'line_status']
  expect(sutunlar.length).toBeGreaterThanOrEqual(30)
  await page.goto(`/app/siparisler?gorunum=kalem&sutunlar=${sutunlar.join(',')}`)
  const grid = page.getByRole('grid', { name: 'Sipariş kalemleri' })
  await expect(grid.getByRole('columnheader', { name: /Sipariş durumu/ })).toBeAttached()
  expect(await grid.getByRole('columnheader').count()).toBeGreaterThanOrEqual(31)
  await expect.poll(() => satirlar(page).count()).toBeGreaterThan(0)
  await sonaKaydir(grid)
  await expect.poll(() => govde(grid).evaluate((el) => el.scrollLeft)).toBeGreaterThan(0)
  return grid
}

/** Noktadaki en üst öğe `sec`e uyan bir öğenin içinde mi (görünür + tıklanır; kırpılan/üstü örtülen değil). */
const ustte = (l: ReturnType<Page['locator']>, x: number, y: number, sec: string) =>
  l.evaluate((el, a) => !!document.elementFromPoint(a.x, a.y)?.closest(a.sec), { x, y, sec })

for (const gen of [1280, 1440]) {
  test(`Geniş kalem (${gen}): en sağdaki sütunun hunisi görünür + tıklanır, pencere ekranda; durum etiketi; sabit ilk sütun + seçim`, async ({ page }) => {
    const grid = await genisKalem(page, gen)
    // HER filtrelenir sütunun hunisi, sağdan sola klavyeyle gezer gibi görünüme getirilince (scrollIntoView = odak):
    // başlık hücresinin içinde (hücre taşanı keser), sabit ilk sütunun altında değil — noktadaki en üst öğe huninin kendisi
    const huniler = grid.locator('.dui-table__row--head .dui-tf-huni:not(:disabled)')
    const say = await huniler.count()
    expect(say).toBeGreaterThanOrEqual(20)
    const kusurlu: string[] = []
    for (let i = say - 1; i >= 0; i--) {
      const s = await huniler.nth(i).evaluate((el) => {
        el.scrollIntoView({ block: 'nearest', inline: 'nearest' })
        const r = el.getBoundingClientRect()
        const c = el.closest('[role=columnheader]')!.getBoundingClientRect()
        const t = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)
        const icinde = r.left >= c.left - 0.5 && r.right <= c.right + 0.5
        const ustte = !!t && el.contains(t)
        return icinde && ustte && r.right <= innerWidth ? null : `${el.getAttribute('aria-label')} huni[${Math.round(r.left)}–${Math.round(r.right)}] hücre[${Math.round(c.left)}–${Math.round(c.right)}] üstteki=${t?.className ?? '-'}`
      })
      if (s) kusurlu.push(s)
    }
    expect(kusurlu).toEqual([])
    await sonaKaydir(grid)
    const bas = grid.getByRole('columnheader', { name: /Sipariş durumu/ })
    await bas.hover()
    const huni = page.getByRole('button', { name: 'Sipariş durumu filtresi', exact: true })
    await expect(huni).toBeVisible()
    // huni başlık hücresinin İÇİNDE (hücre taşanı keser) ve ekranda; noktadaki en üst öğe huninin kendisi
    const hb = (await huni.boundingBox())!
    const bb = (await bas.boundingBox())!
    expect(hb.x + hb.width).toBeLessThanOrEqual(bb.x + bb.width + 0.5)
    expect(hb.x + hb.width).toBeLessThanOrEqual(gen)
    expect(await ustte(huni, hb.x + hb.width / 2, hb.y + hb.height / 2, '.dui-tf-huni')).toBe(true)
    await huni.click()
    const d = page.getByRole('dialog', { name: 'Sipariş durumu filtresi' })
    await expect(d).toBeVisible()
    const db_ = (await d.boundingBox())!
    expect(db_.x).toBeGreaterThanOrEqual(0)
    expect(db_.x + db_.width).toBeLessThanOrEqual(gen)
    expect(db_.y + db_.height).toBeLessThanOrEqual(900)
    // değer listesi ve hücre aynı okunur etiketi gösterir (sunucu değeri "acik" değişmez)
    await expect(d.getByRole('checkbox', { name: /^Kapandı/ })).toBeVisible()
    await listedenSec(d, ['Açık'])
    await expect(serit(page).getByRole('listitem')).toHaveCount(1)
    await expect(serit(page).getByRole('listitem').first()).toContainText('Sipariş durumu: Açık')
    expect(new URL(page.url()).searchParams.getAll('tf')).toEqual(['line_status:in:acik'])
    const [n, tum] = await ozetSayilari(page)
    expect(n).toBeGreaterThan(0)
    expect(n).toBeLessThan(tum)
    await expect.poll(() => satirlar(page).count()).toBeGreaterThan(0) // sanal liste: yalnız görünen satırlar çizilir
    await expect(grid.getByText('Açık', { exact: true }).first()).toBeVisible()
    await expect(grid.getByText('acik', { exact: true })).toHaveCount(0)

    // sabit ilk sütun + seçim kutusu + yatay kaydırma: soldaki şerit (kenar + seçim + ilk sütun) kaymaz, arası örtülü;
    // seçili satırın sabit hücresi satırla aynı rengi alır
    await sonaKaydir(grid)
    const r0 = satirlar(page).nth(0)
    await r0.getByRole('checkbox').click()
    await expect(r0).toHaveAttribute('aria-selected', 'true')
    const pin = r0.locator('.dui-table__cell--pin').last()
    const rb = (await r0.boundingBox())!
    const pb = (await pin.boundingBox())!
    const gx = (await grid.boundingBox())!.x + 1 // satır kaydırılmış: görünür sol kenar tablonun kenarı
    expect(pb.x).toBeGreaterThan(gx) // ilk sütun yapışık, kaymadı
    for (let x = gx + 1; x < pb.x + pb.width - 1; x += 4) {
      expect(await ustte(r0, x, rb.y + rb.height / 2, '.dui-table__cell--pin'), `x=${Math.round(x - gx)}`).toBe(true)
    }
    const renk = (l: ReturnType<Page['locator']>) => l.evaluate((el) => getComputedStyle(el).backgroundImage + getComputedStyle(el).backgroundColor)
    const r1 = satirlar(page).nth(1)
    await page.mouse.move(gen - 4, 4)
    expect(await renk(r0.locator('.dui-table__cell--pin').last())).not.toBe(await renk(r1.locator('.dui-table__cell--pin').last()))
    // dikey kaydırmada başlığın sabit hücresi veri satırının sabit hücresinin üstünde kalır. Tur 49-T (Mesaj 40 sayfa
    // kipi): tablo kendi içinde dikey KAYMAZ — sayfa kayar, başlık sayfaya yapışık; veri satırları başlığın altından geçer
    expect(await grid.evaluate((el) => el.scrollHeight <= el.clientHeight + 1), 'tablo iç dikey kaydırmasız').toBe(true)
    await satirlar(page).nth(12).evaluate((el) => el.scrollIntoView({ block: 'start' }))
    await page.mouse.wheel(0, 120)
    const hp = grid.locator('.dui-table__row--head .dui-table__cell--pin').last()
    await expect.poll(async () => (await hp.boundingBox())!.y - (await grid.boundingBox())!.y, 'başlık sayfaya yapışık (tablo başı yukarıda kaldı)').toBeGreaterThan(60)
    const hpb = (await hp.boundingBox())!
    expect(hpb.y).toBeGreaterThanOrEqual(0)
    expect(await ustte(hp, hpb.x + hpb.width / 2, hpb.y + hpb.height / 2, '.dui-table__row--head')).toBe(true)
    await expect.poll(() => yatayTasma(page)).toBeLessThanOrEqual(0)
  })
}
