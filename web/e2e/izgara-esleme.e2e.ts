import { expect, test, type Page } from '@playwright/test'
import { mkdirSync } from 'node:fs'
import { join } from 'node:path'
import { yatayTasma } from './yardimci'

/**
 * Tur 25A (Mesaj 19): eşleme doğrudan ızgarada — gerçek sunucu (e2e/sunucu_e2e.py), uydurma CSV. Hiçbir şey yazılmaz.
 *   1) seçici + zorunlu çip + klavye: eksik zorunlu çip kırmızı; seçiciye Tab ile gelinir, Enter açar, yazınca süzer,
 *      Enter uygular; çip düzelir; eşli çipe tıklamak sütunu vurgular; Alanlar listesi kaynağa göre üç grup (EK).
 *   2) 45 sütun: varsayılan "Açık" görünüm + şerit + sütun haritası + Eşlenmemiş süzgeci (Sakla varsayılan).
 * E2E_EKRAN verilirse 1440 + 820 + 390 ekran görüntüleri o klasöre yazılır.
 */
const EKRAN = process.env.E2E_EKRAN
async function ekran(p: Page, ad: string, tam = true): Promise<void> {
  if (!EKRAN) return
  mkdirSync(EKRAN, { recursive: true })
  await p.screenshot({ path: join(EKRAN, `${ad}.png`), fullPage: tam })
}

const csv = (ad: string, basliklar: string[], satirlar: string[][]) => ({
  name: ad,
  mimeType: 'text/csv',
  buffer: Buffer.from([basliklar, ...satirlar].map((r) => r.join(',')).join('\n'), 'utf-8'),
})

// "Tanım" malzeme adı için tanınmayan başlık → zorunlu Malzeme/Hizmet Adı eksik kalır; "Onay Tarihi" 3 hücrede okunamaz
const BASLIK = ['Sipariş No', 'Firma Kodu', 'Tedarikçi Adı', 'Tanım', 'Onay Tarihi', 'Miktar', 'Birim Fiyat', 'Not']
const satirlar = (n: number): string[][] =>
  Array.from({ length: n }, (_, i) => [
    `E2E-IZ-${String(i + 1).padStart(4, '0')}`,
    'Z01',
    `E2E Tedarikci ${String((i % 3) + 1).padStart(2, '0')}`,
    `E2E Urun ${String((i % 5) + 1).padStart(2, '0')}`,
    i % 40 === 1 ? 'belirsiz' : `${String((i % 28) + 1).padStart(2, '0')}.09.2026`,
    String((i % 7) + 1),
    String(5 * ((i % 4) + 1)),
    i % 2 ? 'uydurma not' : '',
  ])

async function esleme(page: Page, dosya: ReturnType<typeof csv>) {
  await page.goto('/app/iceri-aktar')
  await page.getByLabel('bilgisayardan seçin').setInputFiles([dosya])
  const devam = page.getByRole('button', { name: 'Devam: veri türü' })
  await expect(devam).toBeEnabled({ timeout: 30_000 })
  await devam.click()
  // veri türü açıkça Siparişler (dosya tahmini başka türe düşebilir; bu test eşlemeyi sınar)
  const tur = page.getByRole('radiogroup', { name: 'Veri türü' }).getByRole('checkbox', { name: /^Sipariş/ })
  if (!(await tur.isChecked())) await tur.click()
  await page.getByRole('button', { name: 'Sütunları eşle' }).click()
  await expect(page.getByTestId('izgara-tablo')).toBeVisible()
}

test('ızgarada eşleme: zorunlu çip, klavye ile seçici, Alanlar kaynağa göre gruplu; 1440/820/390', async ({ page }) => {
  test.setTimeout(120_000)
  await esleme(page, csv('uyd-izgara.csv', BASLIK, satirlar(120)))
  // varsayılan görünüm: seçiciler + ızgara + zorunlu şerit; alan odaklı pano kapalı
  await expect(page.getByTestId('pano-bolgeler')).toHaveCount(0)
  const serit = page.getByTestId('zorunlu-serit')
  const cip = page.getByTestId('zorunlu-cip-product_name')
  await expect(cip).toHaveAttribute('data-eksik', 'true')
  await expect(page.getByTestId('sutun-secici-0')).toHaveAttribute('data-value', 'order_no')
  await expect(page.getByTestId('sutun-secici-3')).toContainText('— eşleme yok —')
  // hücre denetimi: tarih sütununda okunamayan hücreler kırmızı "N hücre" + köşe işareti
  await expect(page.getByTestId('sutun-isaret-4').locator('[data-tone="tehlike"]')).toContainText('hücre')
  await expect(page.locator('td[data-hata="true"]').first()).toHaveAttribute('title', /tarih olarak okunamadı/)
  // Alanlar listesi (EK): sayaç yalnız beklenenden; başka rapor + hesaplanır katlanmış
  const liste = page.getByTestId('alanlar-listesi')
  const baska = liste.getByRole('button', { name: /Başka rapordan gelir/ })
  await expect(baska).toHaveAttribute('aria-expanded', 'false')
  await expect(liste.getByRole('button', { name: /Hesaplanır/ })).toHaveAttribute('aria-expanded', 'false')
  await expect(liste.getByTestId('alan-satiri-request_date')).toHaveCount(0)
  await ekran(page, 'izgara-1440-eksik-zorunlu')
  await baska.click()
  await expect(liste.getByTestId('alan-satiri-request_date')).toContainText('Talep dökümü yüklüyse oradan gelir')
  // fatura alanları sipariş raporunun kendisine eklenmesi istenen kolonlar: "bu raporda beklenen" grubunda (karar 2026-10-02)
  await expect(liste.getByTestId('alan-satiri-invoice_date')).toHaveCount(1)
  await expect(liste.getByTestId('alan-satiri-invoice_date')).not.toContainText('raporunda')
  await ekran(page, 'izgara-1440-alanlar-gruplu', false)
  await baska.click()

  // klavye: seçiciler arasında Tab; Enter açar, yazınca süzer, Enter uygular
  await page.getByTestId('sutun-secici-2').focus()
  await page.keyboard.press('Tab')
  await expect(page.getByTestId('sutun-secici-3')).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('searchbox', { name: 'Alan ara' })).toBeFocused()
  await page.keyboard.type('Malzeme/Hizmet')
  await page.keyboard.press('Enter')
  await expect(page.getByTestId('sutun-secici-3')).toHaveAttribute('data-value', 'product_name')
  await expect(cip).not.toHaveAttribute('data-eksik', 'true')
  await expect(serit).toContainText('Zorunlu 4/4')
  // Esc kapatır, odak seçicide; Alt+↓ kimlik kartı
  await page.keyboard.press('Enter')
  await expect(page.getByRole('searchbox', { name: 'Alan ara' })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('searchbox', { name: 'Alan ara' })).toHaveCount(0)
  await expect(page.getByTestId('sutun-secici-3')).toBeFocused()
  await page.keyboard.press('Alt+ArrowDown')
  await expect(page.getByTestId('sutun-karti')).toContainText('Tanım')
  // eşli çipe tıklamak sütunu vurgular
  await page.getByTestId('zorunlu-cip-supplier_name').click()
  await expect(page.getByTestId('izgara-sutun-2')).toHaveAttribute('data-vurgu', 'true')
  await ekran(page, 'izgara-1440-normal')

  // 820: Alanlar üstte katlanır kart; aynı gruplama
  await page.setViewportSize({ width: 820, height: 1180 })
  const goster = page.getByRole('button', { name: 'Alanları göster' })
  await expect(goster).toBeVisible()
  await goster.click()
  await expect(page.getByTestId('alanlar-listesi').getByRole('button', { name: /Başka rapordan gelir/ })).toBeVisible()
  expect(await yatayTasma(page)).toBe(0)
  await ekran(page, 'izgara-820')

  // 390: tek "Zorunlu n/N" çipi + alt sayfa (Alanlar listesi aynı gruplama); yatay taşma yok
  await page.setViewportSize({ width: 390, height: 844 })
  const ozet = page.getByTestId('zorunlu-ozet')
  await expect(ozet).toContainText('4/4')
  expect(await yatayTasma(page)).toBe(0)
  await ekran(page, 'izgara-390')
  await ozet.click()
  const sayfa = page.getByRole('dialog')
  await expect(sayfa.getByTestId('alanlar-listesi').getByRole('button', { name: /Başka rapordan gelir/ })).toBeVisible()
  await ekran(page, 'izgara-390-zorunlu-sayfa', false)
})

test('45 sütun: Açık görünüm, şerit, sütun haritası, Eşlenmemiş süzgeci (varsayılan Sakla)', async ({ page }) => {
  test.setTimeout(120_000)
  const ek = Array.from({ length: 37 }, (_, i) => `ERP Ek Alan ${i + 1}`)
  const B = [...BASLIK, ...ek]
  const S = satirlar(60).map((r, k) => [...r, ...ek.map((_, i) => (i % 3 ? `x${k}` : ''))])
  await esleme(page, csv('uyd-genis.csv', B, S))
  const suz = page.getByRole('radiogroup', { name: 'Sütun süzgeci' })
  await expect(suz.getByRole('radio', { name: /^Açık / })).toHaveAttribute('aria-checked', 'true')
  await expect(page.getByTestId('sutun-haritasi').getByRole('button')).toHaveCount(45)
  await expect(page.getByRole('button', { name: /eşlenmemiş sütun — aç$/ }).first()).toBeVisible()
  await ekran(page, 'izgara-1440-45-sutun')
  await suz.getByRole('radio', { name: /^Eşlenmemiş / }).click()
  const toplu = page.getByTestId('toplu-eslenmemis')
  await expect(toplu.getByRole('button', { name: /Sakla · / })).toHaveAttribute('aria-pressed', 'true')
  await ekran(page, 'izgara-1440-45-eslenmemis', false)
  await page.setViewportSize({ width: 820, height: 1180 })
  expect(await yatayTasma(page)).toBe(0)
  await ekran(page, 'izgara-820-45-sutun')
  await page.setViewportSize({ width: 390, height: 844 })
  expect(await yatayTasma(page)).toBe(0)
  await ekran(page, 'izgara-390-45-sutun')
})
