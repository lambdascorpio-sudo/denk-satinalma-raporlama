import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import { ac, cekmece, indirVeSay, klavyeyleSec, satiraTikla, satirlariSil, satirTabani, secimCubugu, veriSatirlari } from './yardimci'

// 18A yedek silme · 18F dosya kaldır/değiştir · 18E4 kategori + liste · 18E3 Ş15 bulgu kapatma. 1440×900.
// Testler sunucu DB'sini değiştirir; aynı koşuda sırayla (workers=1) koşar.
test.describe.configure({ mode: 'serial' })

// Tur 62-B (BORC B12): liste vakalarının kaydettiği listeler (yeniden adlandırma öncesi/sonrası adlar) her vaka sonunda
// (kırmızı da olsa) silinir — sabit ad tekrar koşusunda ikinci kayıt bırakıp seçiciyi iki satıra eşliyordu.
const LISTE_ADLARI = ['E2E Liste', 'E2E Yeni Ad', 'E2E Teklif Listesi', 'E2E Teklif Yeni']
async function listeleriSil(api: APIRequestContext): Promise<void> {
  const r = await api.get('/api/listeler/')
  expect(r.status()).toBe(200)
  for (const x of ((await r.json()) as { data: { id: number; ad: string }[] }).data.filter((y) => LISTE_ADLARI.includes(y.ad)))
    expect((await api.delete(`/api/listeler/${x.id}`)).status()).toBe(200)
}
test.afterEach(async ({ page }) => {
  await listeleriSil(page.request)
})

// Tur 52–61: Yedekler ortak DataTable'da (rol `grid`, satır `[role=row]`)
const yedekSatirlari = (p: Page) => veriSatirlari(p.getByRole('grid', { name: 'Yedekler', exact: true }))

async function yedekSilOnayla(p: Page): Promise<void> {
  const d = p.getByRole('dialog')
  await expect(d).toBeVisible()
  const anladim = d.getByRole('checkbox')
  for (let i = 0; i < (await anladim.count()); i++) await anladim.nth(i).check()
  await d.getByRole('button', { name: /yedeği sil$/i }).click()
  await expect(d).toBeHidden()
}

test('yedek: en yeni seçilemez, tekli sil, çoklu sil', async ({ page }) => {
  // Tur 62-C: vaka 3 yedek siler, en az 4 ister — tohumun yedeklerini tüketiyordu; tekrar koşusunda (--repeat-each) 1 yedek
  // kalıp ikinci tur kırmızıydı. Eksik kalan kadar elle yedek önce alınır (vaka kendi sildiğini kendi kurar).
  const r = await page.request.get('/api/settings/backups')
  expect(r.status()).toBe(200)
  for (let i = ((await r.json()) as unknown[]).length; i < 4; i++) expect((await page.request.post('/api/settings/backups')).status()).toBe(200)
  await page.goto('/app/ayarlar?bolum=yedekler')
  await expect.poll(() => yedekSatirlari(page).count()).toBeGreaterThanOrEqual(4)
  const n0 = await yedekSatirlari(page).count()
  await expect(page.getByLabel(/en yeni yedek, seçilemez/)).toBeDisabled()
  await expect(yedekSatirlari(page).first().getByRole('button', { name: /: sil$/ })).toHaveCount(0)
  // tekli
  await page.getByRole('button', { name: /: sil$/ }).first().click()
  await yedekSilOnayla(page)
  await expect(yedekSatirlari(page)).toHaveCount(n0 - 1)
  // çoklu (en yeni hariç ilk iki)
  // satır kutuları tablonun içinde (tablonun üstündeki "…tümünü seç" kutusu sayılmaz)
  const sec = page.getByRole('grid', { name: 'Yedekler', exact: true }).getByRole('checkbox', { name: / seç$/ })
  await sec.nth(0).check()
  await sec.nth(1).check()
  await page.locator('[data-testid=yedek-toplu-sil]').click()
  await yedekSilOnayla(page)
  await expect(yedekSatirlari(page)).toHaveCount(n0 - 3)
  await expect(page.getByLabel(/en yeni yedek, seçilemez/)).toBeDisabled()
})

const csv = (ad: string, satir: string) => ({ name: ad, mimeType: 'text/csv', buffer: Buffer.from(`order_no,supplier_name,product_name,amount_excl_tax\n${satir}\n`, 'utf-8') })

test('içe aktarma: dosya kaldır ve başka dosya ile değiştir', async ({ page }) => {
  await page.goto('/app/iceri-aktar')
  const giris = page.locator('input[type=file]').first()
  await giris.setInputFiles(csv('e2e-bir.csv', 'E2E-X-1,E2E Ted,E2E Urun,10'))
  await expect(page.getByRole('heading', { name: 'e2e-bir.csv' })).toBeVisible()
  await page.getByRole('button', { name: 'Dosyayı kaldır' }).click()
  await expect(page.getByRole('heading', { name: 'e2e-bir.csv' })).toHaveCount(0)
  await expect(page.locator('input[type=file]')).not.toHaveCount(0)
  // değiştir
  await page.locator('input[type=file]').first().setInputFiles(csv('e2e-iki.csv', 'E2E-X-2,E2E Ted,E2E Urun,20'))
  await expect(page.getByRole('heading', { name: 'e2e-iki.csv' })).toBeVisible()
  const [secici] = await Promise.all([page.waitForEvent('filechooser'), page.getByRole('button', { name: 'Başka dosya seç' }).click()])
  await secici.setFiles(csv('e2e-uc.csv', 'E2E-X-3,E2E Ted,E2E Urun,30'))
  await expect(page.getByRole('heading', { name: 'e2e-uc.csv' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'e2e-iki.csv' })).toHaveCount(0)
})

// Tur 62-C: vaka kırmızı biterse (atama/silme adımında) "E2E Kategori" ağaçta kalıyordu — finally'de API'den silinir
// (yeşil yolda kendi silme adımı zaten siler; burada bulunacak bir şey kalmaz).
async function kategoriSil(api: APIRequestContext, ad: string): Promise<void> {
  type Dugum = { id: number; name: string; children: Dugum[] }
  const r = await api.get('/api/categories/')
  expect(r.status()).toBe(200)
  const bul = (d: Dugum[]): Dugum[] => d.flatMap((x) => [...(x.name === ad ? [x] : []), ...bul(x.children ?? [])])
  for (const k of bul(((await r.json()) as { tree: Dugum[] }).tree)) expect((await api.delete(`/api/categories/${k.id}`)).status()).toBe(200)
}

test('kategori: oluştur → ürünlere ata → sil', async ({ page }) => {
  const AD = 'E2E Kategori'
  try {
    await page.goto('/app/ayarlar?bolum=kategoriler')
    await page.locator('[data-testid=kategori-yeni]').click()
    await page.locator('[data-testid=kategori-adi]').fill(AD)
    await page.locator('[data-testid=kategori-olustur]').click()
    await expect(page.locator('table[aria-label="Kategori ağacı"]')).toContainText(AD)
    // ata: Ürünler'de 2 seç → çubuk "Kategori ata"
    await ac(page, '/app/urunler', 2)
    await klavyeyleSec(page, 2)
    await secimCubugu(page).getByRole('button', { name: /Kategori ata/ }).click()
    const secim = page.locator('[data-testid=kategori-ata-secim]')
    const deger = await secim.locator('option', { hasText: AD }).first().getAttribute('value')
    await secim.selectOption(deger ?? '')
    await page.locator('[data-testid=kategori-ata-onay]').click()
    await expect(page.getByText(/2 ürün atandı/)).toBeVisible()
    // sil
    await page.goto('/app/ayarlar?bolum=kategoriler')
    await page.getByRole('button', { name: `${AD} kategorisini sil` }).click()
    await expect(page.getByRole('dialog')).toContainText(/2 ürün/)
    await page.locator('[data-testid=kategori-sil-onay]').click()
    await expect(page.getByRole('button', { name: `${AD} kategorisini sil` })).toHaveCount(0)
  } finally {
    await kategoriSil(page.request, AD)
  }
})

test('liste: seçimi kaydet → yeniden adlandır → kayıt çıkar', async ({ page }) => {
  await ac(page, '/app/urunler', 2)
  await klavyeyleSec(page, 2)
  await page.locator('[data-testid=secim-kaydet]').click()
  await page.locator('[data-testid=liste-adi]').fill('E2E Liste')
  await page.locator('[data-testid=liste-kaydet]').click()
  await expect(page.getByText(/E2E Liste.*kaydedildi/)).toBeVisible()
  await page.goto('/app/urunler?bolum=listeler')
  const listeler = page.locator('[data-testid=listeler]')
  await listeler.locator('button.dui-inlineedit', { hasText: 'E2E Liste' }).click()
  const kutu = page.getByLabel('E2E Liste listesinin yeni adı')
  await kutu.fill('E2E Yeni Ad')
  await kutu.press('Enter')
  await expect(listeler.locator('button.dui-inlineedit', { hasText: 'E2E Yeni Ad' })).toBeVisible()
  await page.reload()
  await expect(listeler.locator('button.dui-inlineedit', { hasText: 'E2E Yeni Ad' })).toBeVisible()
  const satir = listeler.getByRole('row').filter({ hasText: 'E2E Yeni Ad' })
  await expect(satir).toContainText('2 ürün')
  await page.getByRole('button', { name: 'E2E Yeni Ad listesinden kayıt çıkar' }).click()
  const d = page.getByRole('dialog')
  await d.getByRole('checkbox').first().check()
  await page.locator('[data-testid=liste-cikar-onay]').click()
  await expect(d).toBeHidden()
  await expect(satir).toContainText('1 ürün')
})

// Tur 19B: teklif grubu kayıtlı listeye kaydedilir (grup anahtarı metin); liste Teklifler › Listeler'de açılır, Excel'i
// seçili grup Excel'i (?keys=) ile iner, yeniden adlandırma ve kayıt çıkarma teklif listesinde de çalışır.
test('teklif listesi: seçimi kaydet → listeler → Excel → yeniden adlandır → kayıt çıkar', async ({ page }) => {
  await ac(page, '/app/teklifler', 3)
  await klavyeyleSec(page, 3)
  await expect(page.locator('[data-testid=secim-kaydet]')).toBeEnabled()
  await page.locator('[data-testid=secim-kaydet]').click()
  await page.locator('[data-testid=liste-adi]').fill('E2E Teklif Listesi')
  await page.locator('[data-testid=liste-kaydet]').click()
  await expect(page.getByText(/E2E Teklif Listesi.*kaydedildi/)).toBeVisible()
  await page.goto('/app/teklifler?bolum=listeler')
  const listeler = page.locator('[data-testid=listeler]')
  const satir = () => listeler.getByRole('row').filter({ has: page.locator('button.dui-inlineedit') }).first()
  await expect(satir()).toContainText('3 teklif grubu')
  await expect(satir().getByRole('button', { name: 'Toplu analiz' })).toBeDisabled()
  // Mesaj 40: liste satırı Excel düğmesinin adı "Excel: <ad> listesi"
  const n = await indirVeSay(page, () => page.getByRole('button', { name: 'Excel: E2E Teklif Listesi listesi' }).click(), 'teklif-liste')
  expect(n).toBe(3)
  await listeler.locator('button.dui-inlineedit', { hasText: 'E2E Teklif Listesi' }).click()
  const kutu = page.getByLabel('E2E Teklif Listesi listesinin yeni adı')
  await kutu.fill('E2E Teklif Yeni')
  await kutu.press('Enter')
  await expect(listeler.locator('button.dui-inlineedit', { hasText: 'E2E Teklif Yeni' })).toBeVisible()
  await page.reload()
  await expect(listeler.locator('button.dui-inlineedit', { hasText: 'E2E Teklif Yeni' })).toBeVisible()
  await page.getByRole('button', { name: 'E2E Teklif Yeni listesinden kayıt çıkar' }).click()
  const d = page.getByRole('dialog')
  await d.getByRole('checkbox').first().check()
  await page.locator('[data-testid=liste-cikar-onay]').click()
  await expect(d).toBeHidden()
  await expect(satir()).toContainText('2 teklif grubu')
  const n2 = await indirVeSay(page, () => page.getByRole('button', { name: 'Excel: E2E Teklif Yeni listesi' }).click(), 'teklif-liste-2')
  expect(n2).toBe(2)
})

// Tur 62-B (BORC B12): kapat → yeniden aç bulguyu "yeniden açıldı" durumu + geçmiş satırlarıyla bırakıyordu (ürünün
// silme yolu yok); vaka sonunda (kırmızı da olsa) bu satırlar test DB'sinden silinir, bulgu vaka öncesi hâline döner.
let bulguTaban: Record<string, number> | null = null
test.afterEach(() => {
  if (bulguTaban) satirlariSil(bulguTaban)
  bulguTaban = null
})

test('bulgu kapatma sonrası ekran yenilemeden güncellenir', async ({ page }) => {
  bulguTaban = satirTabani(['finding_state', 'finding_history'])
  await ac(page, '/app/bulgular', 1)
  await satiraTikla(page, 0)
  const c = cekmece(page)
  await expect(c).toHaveCount(1)
  await c.getByRole('button', { name: 'Kapat', exact: true }).click()
  const d = page.getByRole('dialog', { name: 'Bulguyu kapat' })
  const neden = d.getByLabel('Kapatma nedeni')
  const ilk = await neden.locator('option').nth(1).getAttribute('value')
  await neden.selectOption(ilk ?? '')
  await d.getByRole('button', { name: 'Kapat', exact: true }).click()
  await expect(d).toBeHidden({ timeout: 3_000 })
  await expect(c.getByRole('button', { name: /Yeniden aç/ })).toBeVisible({ timeout: 3_000 })
  // Durumu geri al: diğer test dosyaları (klavye) Bulgular listesinin açık satırlarına bakar.
  await c.getByRole('button', { name: /Yeniden aç/ }).click()
  await expect(c.getByRole('button', { name: 'Kapat', exact: true })).toBeVisible({ timeout: 3_000 })
})
