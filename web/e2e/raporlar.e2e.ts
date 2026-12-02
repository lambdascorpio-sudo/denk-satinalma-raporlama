import { expect, test, type Locator, type Page } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { mkdirSync } from 'node:fs'
import { join } from 'node:path'
import { menuOgesi, satirlariSil, satirTabani } from './yardimci'

// Raporlar 2/3 (Mesaj 28): kütüphane → hazır rapor → Excel (satır sayısı = ekrandaki tablo) · telefon görünümü.
// Uydurma veri: e2e/sunucu_e2e.py (60 sipariş · 8 tedarikçi). Ekran görüntüsü yalnız E2E_EKRAN_DIZINI verilirse yazılır.
const SORU = 'Hangi tedarikçiye ne kadar sipariş verdik?'

/** .xlsx "Rapor" sayfasında veri satırı: kapak (1–4) + başlık (5) sonrası, "Toplam" satırına kadar. */
const SAY = [
  'import sys, openpyxl',
  'ws = openpyxl.load_workbook(sys.argv[1], read_only=True).worksheets[0]',
  'n = 0',
  'for r in ws.iter_rows(min_row=6, values_only=True):',
  '    if r and r[0] == "Toplam": break',
  '    n += 1 if any(v not in (None, "") for v in r) else 0',
  'print(n)',
].join('\n')

/** Telefonda rapor eylemleri "Eylemler" alt sayfasında (Tur 56); açar, sayfayı döner. Seçilen eylem sayfayı kapatır. */
async function eylemSayfasi(p: Page): Promise<Locator> {
  await p.getByTestId('rapor-eylemler-dugmesi').click()
  const s = p.getByTestId('rapor-eylemler-menusu')
  await expect(s).toBeVisible()
  return s
}

/** Tur 56: masaüstünde Excel sayfanın "⋯" menüsünde; telefonda "Eylemler" alt sayfasında (çubukta düğme yok). */
async function excelTikla(p: Page): Promise<void> {
  if (await p.getByTestId('rapor-eylemler-dugmesi').isVisible()) await (await eylemSayfasi(p)).locator('[data-eylem=excel]').click()
  else await (await menuOgesi(p, '[data-eylem=excel]')).click()
}

async function excelSatiri(p: Page): Promise<number> {
  const [dl] = await Promise.all([p.waitForEvent('download', { timeout: 30_000 }), excelTikla(p)])
  const dizin = join(process.env.E2E_GECICI ?? '.', 'indir')
  mkdirSync(dizin, { recursive: true })
  const yol = join(dizin, `rapor-${Date.now()}-${dl.suggestedFilename()}`)
  await dl.saveAs(yol)
  return Number(execFileSync(process.env.E2E_PYTHON ?? 'python', ['-c', SAY, yol]).toString().trim())
}

async function ekran(p: Page, ad: string) {
  const d = process.env.E2E_EKRAN_DIZINI
  if (d) await p.screenshot({ path: join(d, ad), fullPage: true })
}

test('kütüphane → hazır rapor → Excel satır sayısı = tablo satırı', async ({ page }) => {
  await page.goto('/app/raporlar')
  await expect(page.getByRole('searchbox', { name: 'Rapor ara' })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Harcama ve tedarikçi' })).toBeVisible()
  await ekran(page, 'r2-kutuphane-1440.png')
  await page.getByRole('searchbox', { name: 'Rapor ara' }).fill('tedarikçiye')
  await page.getByRole('link', { name: SORU }).first().click()
  await expect(page.getByRole('heading', { level: 1, name: SORU })).toBeVisible()
  await expect(page.getByTestId('rapor-cevap')).not.toBeEmpty()
  await expect(page.getByTestId('rapor-dayanak')).toContainText('Dayanak')
  const tablo = page.getByRole('table', { name: 'Rapor tablosu' })
  await expect(tablo).toBeVisible()
  const ekranSatiri = await tablo.locator('tbody tr').count()
  expect(ekranSatiri).toBeGreaterThan(0)
  await ekran(page, 'r2-rapor-1440.png')
  // R2B: sunucu kodu ekrana İngilizce düşmez (segment Türkçe)
  await expect(tablo).not.toContainText(/strategic|important|transactional|routine/)
  expect(await excelSatiri(page)).toBe(ekranSatiri)
  // R2B: varlık adı = Varlık bağlantısı; tıklayınca tedarikçi çekmecesi KÖK açılır (adres yığını tek çekmece)
  await tablo.locator('tbody tr').first().locator('.dui-entity').click()
  await expect(page).toHaveURL(/cekmece=tedarikci(%3A|:)\d+/)
  expect(new URL(page.url()).searchParams.getAll('cekmece')).toHaveLength(1)
  await ekran(page, 'r2b-cekmece-1440.png')
  await page.goBack()
  // kendin kur: rapordan açılır, cümle yazılı
  // Tur 56: "Bu raporu düzenle" bağlantısı yerine rapor eylem çubuğunda "Düzenle"
  await page.getByRole('toolbar', { name: 'Rapor eylemleri' }).locator('[data-eylem=duzenle]').click()
  await expect(page.getByTestId('rapor-cumlesi')).toContainText('Tedarikçilere göre')
})

// Tur 40 (R1): tarih aralıklı hazır rapor — adresteki bas/bit sunucuya gider, dayanak dönemi yazar, Excel = tablo
test('tarih aralıklı ürün raporu: dönem dayanakta, Excel satırı = tablo satırı', async ({ page }) => {
  await page.goto('/app/raporlar/hazir/urun-aralik?bas=2000-01-01&bit=2099-12-31')
  await expect(page.getByRole('heading', { level: 1, name: 'Bu tarih aralığında hangi ürünleri, kaç adet, kaça aldık?' })).toBeVisible()
  await expect(page.getByTestId('rapor-cevap')).not.toBeEmpty()
  // Tur 61: dayanak özet çip + "Tam metin" — dönem tam metinde
  await page.getByRole('button', { name: 'Tam metin' }).click()
  await expect(page.getByTestId('rapor-dayanak-tam').getByText(/Dönem 01\.01\.2000–31\.12\.2099/)).toBeVisible()
  const tablo = page.getByRole('table', { name: 'Rapor tablosu' })
  await expect(tablo).toBeVisible()
  const ekranSatiri = await tablo.locator('tbody tr').count()
  expect(ekranSatiri).toBeGreaterThan(0)
  await ekran(page, 'r1-urun-aralik-1440.png')
  expect(await excelSatiri(page)).toBe(ekranSatiri)
})

// Tur 62-B (BORC B12): vakanın kurduğu zamanlama vaka sonunda (kırmızı da olsa) API'den silinir — test içindeki ekran
// temizliği yalnız yeşilde koşuyordu. Zamanlama hemen bir gelen rapor üretir; onun silme ucu yok → test DB'sinden silinir.
let zamanlamaOnce: number[] | null = null
let gelenTaban: Record<string, number> | null = null
const zamanlamaIdleri = async (p: Page): Promise<number[]> => {
  const r = await p.request.get('/api/raporlar/zamanlamalar')
  expect(r.status()).toBe(200)
  return ((await r.json()) as { id: number }[]).map((z) => z.id)
}
test.afterEach(async ({ page }) => {
  if (!zamanlamaOnce) return
  const once = zamanlamaOnce
  zamanlamaOnce = null
  for (const id of (await zamanlamaIdleri(page)).filter((x) => !once.includes(x)))
    expect((await page.request.delete(`/api/raporlar/zamanlamalar/${id}`)).status()).toBe(200)
  if (gelenTaban) satirlariSil(gelenTaban)
  gelenTaban = null
})

// Raporlar 3/3: Zamanla → alıcı satırı ne göreceğini sayıyla yazar → Zamanlananlar listesinde; Gelen raporlar kabukta
test('zamanla: alıcı satırı sayıyla, zamanlananlarda görünür; gelen raporlar açılır', async ({ page }) => {
  zamanlamaOnce = await zamanlamaIdleri(page)
  gelenTaban = satirTabani(['gelen_raporlar'])
  await page.goto('/app/raporlar')
  await page.getByRole('link', { name: SORU }).first().click()
  await expect(page.getByTestId('rapor-cevap')).not.toBeEmpty()
  await page.getByRole('button', { name: 'Zamanla' }).click()
  const dlg = page.getByRole('dialog')
  await expect(dlg).toBeVisible()
  const sec = dlg.getByRole('combobox', { name: 'Kişi ya da profil ekleyin' })
  await expect(sec.locator('option', { hasText: 'Ben · ' })).toHaveCount(1)
  const deger = await sec.locator('option', { hasText: 'Ben · ' }).getAttribute('value')
  await sec.selectOption(deger ?? '')
  // kendisi alıcı: "sizinle aynı: <sayı>" (sunucu hedef ∩ bakan yetkisiyle hesapladı)
  await expect(dlg.getByTestId('alici-gorecegi')).toContainText('sizinle aynı')
  await ekran(page, 'r3-zamanla-1440.png')
  await dlg.getByRole('button', { name: 'Zamanla', exact: true }).click()
  await expect(dlg.getByText('Zamanlandı')).toBeVisible()
  await dlg.getByRole('button', { name: 'Tamam' }).click()
  await page.goto('/app/raporlar')
  // Zamanlananlar kütüphane çubuğundaki düğmeyle açılan pencerede (tablo `grid`)
  await page.getByTestId('kutup-zamanlananlar').click()
  const z = page.getByRole('dialog', { name: 'Zamanlananlar' })
  await expect(z.getByRole('link', { name: SORU })).toBeVisible()
  await expect(z).toContainText('her Pzt 08:00')
  await ekran(page, 'r3-zamanlananlar-1440.png')
  await z.getByRole('button', { name: 'Kapat', exact: true }).click()
  await page.getByTestId('gelen-raporlar').click()
  await expect(page.getByRole('heading', { level: 1, name: /Gelen raporlar/ })).toBeVisible()
  // temizlik: zamanlama silinir (sonraki koşu aynı DB'yi görmez ama yine de bırakılmaz)
  await page.goto('/app/raporlar')
  await page.getByTestId('kutup-zamanlananlar').click()
  await z.getByRole('button', { name: `${SORU}: zamanlamayı sil` }).click()
  await expect(z).toContainText('Zamanlanmış rapor yok')
})

test.describe('telefon', () => {
  test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })

  test('kütüphane ve rapor okunur, yıldızlanır, indirilir; düzenleme yok', async ({ page }) => {
    await page.goto('/app/raporlar')
    // telefonda konular akordeon (<details>); ilk konu açık
    const konu = page.locator('details', { has: page.locator('summary', { hasText: 'Harcama ve tedarikçi' }) })
    await expect(konu).toBeVisible()
    await expect(konu).toHaveJSProperty('open', true)
    await ekran(page, 'r2-kutuphane-390.png')
    await page.getByRole('link', { name: SORU }).first().click()
    await expect(page.getByRole('heading', { level: 1, name: SORU })).toBeVisible()
    // Tur 56: yıldız ve düzenle telefonda "Eylemler" alt sayfasında; düzenleme kilitli + neden (gizlenmez)
    let sayfa = await eylemSayfasi(page)
    await expect(sayfa.locator('[data-eylem=yildiz]')).toHaveAttribute('aria-pressed', 'false')
    await sayfa.locator('[data-eylem=yildiz]').click()
    sayfa = await eylemSayfasi(page)
    await expect(sayfa.locator('[data-eylem=yildiz]')).toHaveAttribute('aria-pressed', 'true')
    await expect(sayfa.locator('[data-eylem=duzenle]')).toHaveAttribute('aria-disabled', 'true')
    await expect(sayfa.locator('[data-eylem=duzenle]')).toContainText('Düzenleme masaüstünde')
    await sayfa.getByRole('button', { name: 'Kapat', exact: true }).click()
    const tasma = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
    expect(tasma).toBeLessThanOrEqual(1)
    await ekran(page, 'r2-rapor-390.png')
    // telefonda rapor tablosu kart listesi ("Rapor satırları"), her satır bir kart
    const n = await page.getByRole('list', { name: 'Rapor satırları' }).getByRole('listitem').count()
    expect(n).toBeGreaterThan(0)
    expect(await excelSatiri(page)).toBe(n)
  })

  test('gelen raporlar telefonda açılır, taşma yok; zamanlama düğmesi yok', async ({ page }) => {
    await page.goto('/app/raporlar/gelen')
    await expect(page.getByRole('heading', { level: 1, name: /Gelen raporlar/ })).toBeVisible()
    const tasma = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
    expect(tasma).toBeLessThanOrEqual(1)
    await page.goto('/app/raporlar')
    await page.getByRole('link', { name: SORU }).first().click()
    await expect(page.getByTestId('rapor-cevap')).not.toBeEmpty()
    // Tur 56: telefonda Zamanla "Eylemler" alt sayfasında kilitli + neden (çalıştırılamaz)
    const sayfa = await eylemSayfasi(page)
    await expect(sayfa.locator('[data-eylem=zamanla]')).toHaveAttribute('aria-disabled', 'true')
    await expect(sayfa.locator('[data-eylem=zamanla]')).toContainText('Zamanlama masaüstünde')
    await ekran(page, 'r3-gelen-390.png')
  })
})

// Tur 67-A H3/H4: başlıkla sıralama (ilk tık azalan, ikinci artan) Excel adresine gider. K1 (Tur 56 · Mesaj 39 karar 5):
// Excel tablo çatısında DEĞİL, eylem çubuğunun "⋯" menüsünde — sıralama o öğenin adresine taşınır.
// Paylaş kilitli değil — raporun kopyası Raporlarım'a kaydedilir, paylaşım penceresi o kopya için açılır (kopya sonda silinir)
test('hazır rapor: Excel ⋯ menüsünde (çatıda yok) + başlık sıralaması + Paylaş kopyası', async ({ page }) => {
  await page.goto('/app/raporlar/hazir/tedarikci-harcama')
  const tablo = page.getByRole('table', { name: 'Rapor tablosu' })
  await expect(tablo).toBeVisible()
  await expect(page.locator('.dui-cati').getByRole('button', { name: /Excel/ })).toHaveCount(0)
  const excelAdresi = async (re: RegExp) => {
    await expect(await menuOgesi(page, '[data-eylem=excel]')).toHaveAttribute('data-url', re)
    await page.locator('button.dui-vmenu__trigger[aria-expanded=true]').first().click()
  }
  const th = tablo.locator('thead th').nth(1)
  await th.getByTestId('gtable-sirala-1').click()
  await expect(th).toHaveAttribute('aria-sort', 'descending')
  await excelAdresi(/sirala=[^&]+%3Adesc/)
  await th.getByTestId('gtable-sirala-1').click()
  await expect(th).toHaveAttribute('aria-sort', 'ascending')
  await excelAdresi(/sirala=[^&]+%3Aasc/)
  const once = ((await (await page.request.get('/api/raporlar')).json()) as { id: number }[]).map((r) => r.id)
  try {
    await page.getByRole('button', { name: 'Paylaş', exact: true }).click()
    await expect(page.getByTestId('paylas-kopya-notu')).toHaveText('Paylaşım için Raporlarım’a kopyası kaydedildi')
    await expect(page.getByRole('dialog')).toBeVisible()
  } finally {
    const sonra = (await (await page.request.get('/api/raporlar')).json()) as { id: number }[]
    for (const r of sonra.filter((x) => !once.includes(x.id))) await page.request.delete(`/api/raporlar/${r.id}`)
  }
})
