import { expect, test, type Page } from '@playwright/test'
import { existsSync, mkdirSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

/**
 * Tur 63-I (Mesaj 41 G + H) — kalıcı hariç tutma kuralı GERÇEK sunucuyla: Ayarlar › Hesap kuralları › Hariç tutma'dan
 * ürün kuralı ekle → Fiyat analizi kapsam satırı "1 ürün kural gereği hariç" + kaynak "N kalemden" (N sunucunun kalan
 * kalemi, kuralsız sayıdan az) → Ayarlar'dan Geri al (onay erişimi sayar) → Fiyat analizi eski hâline döner (satır yok,
 * kaynak eski). Kural kendi testinde açılıp kapanır: geri alınan kural tarihçede soluk kalır, hesaba etkisi kalmaz.
 * Ekran görüntüleri (412 / 1366): depo üstündeki iç kayıt, yoksa geçici dizin (E2E_EKRAN ile değişir).
 */

const VARSAYILAN = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..', '..', '..', 'arastirma', 'denk-tur63', 'satir-cikarma')
const EKRAN = process.env.E2E_EKRAN ?? (existsSync(dirname(VARSAYILAN)) ? VARSAYILAN : join(tmpdir(), 'denk-tur63-satir-cikarma'))
mkdirSync(EKRAN, { recursive: true })
const goruntu = (p: Page, ad: string) => p.screenshot({ path: join(EKRAN, `t63i-${ad}.png`), fullPage: true })

type Kalem = { product_id: number | null; product_name: string | null; unit_price: number | null }
type Kapsam = { metin: string | null; kalan_kalem: number | null; kaynak_metni: string | null } | undefined

async function kapsam(p: Page): Promise<Kapsam> {
  const r = await p.request.get('/api/analiz/fiyat')
  expect(r.status()).toBe(200)
  return ((await r.json()) as { basis?: { kalici_kural?: Kapsam } }).basis?.kalici_kural
}

const kacis = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

test('kalıcı kural: ekle → Fiyat analizi kapsam satırı + kaynak değişir → geri al → eski hâl', async ({ page }) => {
  test.setTimeout(180_000)
  // Fiyat hesabına giren (birim fiyatlı) en sık ürün — kuralın etkisi görünür olsun
  const r = await page.request.get('/api/orders/items?limit=500')
  const kalemler = ((await r.json()) as { data: Kalem[] }).data.filter((k) => k.product_id !== null && k.product_name && k.unit_price !== null)
  const say = new Map<string, number>()
  for (const k of kalemler) say.set(k.product_name!, (say.get(k.product_name!) ?? 0) + 1)
  const urun = [...say.entries()].sort((a, b) => b[1] - a[1])[0]![0]
  // paylaşılan e2e DB: başka dosyanın (t63h) kısa ömürlü kalıcı kuralı geri alınana dek beklenir — kalıcı kalan kural kırmızı
  await expect.poll(async () => (await kapsam(page))?.metin ?? null, { message: 'başlangıçta etkili kural yok', timeout: 30_000 }).toBeNull()

  // ── Fiyat analizi: kural yokken kapsam satırı çizilmez
  await page.setViewportSize({ width: 1366, height: 768 })
  await page.goto('/app/analizler/fiyat')
  await expect(page.getByRole('heading', { name: 'Tekrar eden ürünlerde fiyat endeksi' })).toBeVisible({ timeout: 20_000 })
  await expect(page.getByTestId('fiyat-kural-kapsam')).toHaveCount(0)

  // ── Ayarlar › Hariç tutma › Ekle
  await page.goto('/app/ayarlar/kurallar/haric')
  await expect(page.getByTestId('haric-tutma')).toBeVisible({ timeout: 20_000 })
  await page.getByTestId('haric-ekle-ac').click()
  const dlg = page.getByTestId('haric-ekle')
  await dlg.getByTestId('haric-ekle-ara').fill(urun)
  const secici = dlg.getByRole('combobox', { name: 'Seçilen ürün ya da kalem' })
  await expect(secici).toBeEnabled({ timeout: 15_000 })
  await secici.click()
  await page.getByRole('option', { name: new RegExp(`^${kacis(urun)} — ürün`) }).first().click()
  await dlg.getByRole('radio', { name: /Yıllık anlaşma/ }).click()
  await dlg.getByTestId('haric-ekle-aciklama').fill('E2E uydurma: yıllık sabit fiyat anlaşması, kıyas yanıltır.')
  await goruntu(page, '1366-ekle')
  await dlg.getByTestId('haric-ekle-onay').click()
  await expect(dlg).toHaveCount(0)
  const tablo = page.getByRole('grid', { name: 'Hariç tutma kuralları' })
  await expect(tablo.getByText(urun).first()).toBeVisible()
  await expect(page.getByTestId('haric-geri-al')).toHaveCount(1)
  await goruntu(page, '1366-liste')
  await page.setViewportSize({ width: 412, height: 860 })
  await goruntu(page, '412-liste')
  await page.setViewportSize({ width: 1366, height: 768 })

  // ── Fiyat analizi: kapsam satırı + kaynak "N kalemden" (sunucunun sayısı; kuralsız hâlden az)
  const sonra = await kapsam(page)
  expect(sonra?.metin).toBe('1 ürün kural gereği hariç')
  expect(sonra?.kalan_kalem).not.toBeNull()
  await page.goto('/app/analizler/fiyat')
  const satir = page.getByTestId('fiyat-kural-kapsam')
  await expect(satir).toContainText('Kural gereği hariç: 1 ürün', { timeout: 20_000 })
  await expect(page.getByTestId('kural-kapsam-kaynak')).toHaveText(`fiyat ve tasarruf hesaplarında · ${sonra!.kaynak_metni}`)
  await satir.getByRole('button', { name: 'Kural gereği hariç tutulanlar' }).click()
  await expect(page.getByTestId('kural-kapsam-liste')).toContainText(urun)
  await goruntu(page, '1366-fiyat-kapsam')
  await page.keyboard.press('Escape')
  await page.setViewportSize({ width: 412, height: 860 })
  await expect(satir).toBeVisible()
  await goruntu(page, '412-fiyat-kapsam')
  await page.setViewportSize({ width: 1366, height: 768 })

  // ── Geri al: onay erişimi sayar, sonra kural tarihçede soluk
  await page.goto('/app/ayarlar/kurallar/haric')
  await page.getByTestId('haric-geri-al').first().click()
  const onay = page.getByTestId('haric-geri-al-onay')
  await expect(onay.getByTestId('haric-erisim')).toHaveText(/^\d+ rapor ve \d+ analiz yeniden hesaplanır$/)
  await goruntu(page, '1366-geri-al-onay')
  await onay.getByTestId('haric-geri-al-evet').click()
  await expect(onay).toHaveCount(0)
  await expect(page.getByTestId('haric-geri-al')).toHaveCount(0)
  await expect(page.getByTestId('haric-geri-alindi').first()).toContainText('geri alındı')

  // ── eski hâl: kapsam satırı yok, sunucu bloğu etkisiz
  expect((await kapsam(page))?.metin ?? null).toBeNull()
  await page.goto('/app/analizler/fiyat')
  await expect(page.getByRole('heading', { name: 'Tekrar eden ürünlerde fiyat endeksi' })).toBeVisible({ timeout: 20_000 })
  await expect(page.getByTestId('fiyat-kural-kapsam')).toHaveCount(0)
})
