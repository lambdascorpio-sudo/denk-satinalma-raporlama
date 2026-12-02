import { expect, test, type Page } from '@playwright/test'
import { mkdirSync } from 'node:fs'
import { join } from 'node:path'
import { yatayTasma } from './yardimci'

/**
 * Tur 20B (Mesaj 16): eşleme sihirbazı — gerçek sunucu (e2e/sunucu_e2e.py, uydurma veri), tek uydurma CSV (150 satır).
 * Eşleme adımında: dosya ızgarası varsayılan "Dosyanın her yerinden" · satır yanında neden · eşleme satırı ↔ ızgara
 * sütunu vurgusu + kimlik kartı · "Eşleme sağlaması" (çarpım dosyanın tamamından) · "Kritik alanları gördüm"
 * işaretlenmeden "Önizle ve uygula" kapalı. Hiçbir şey yazılmaz. 390'da yatay taşma 0, ızgara alt sayfada.
 * E2E_EKRAN verilirse ekran görüntüleri o klasöre yazılır (1440 + 390).
 */
const EKRAN = process.env.E2E_EKRAN
async function ekran(p: Page, ad: string, tam = true): Promise<void> {
  if (!EKRAN) return
  mkdirSync(EKRAN, { recursive: true })
  await p.screenshot({ path: join(EKRAN, `${ad}.png`), fullPage: tam })
}

const BASLIK = ['Sipariş No', 'Kalem No', 'Firma Kodu', 'Tedarikçi Adı', 'Ürün Adı', 'Onay Tarihi', 'Miktar', 'Birim Fiyat', 'Tutar', 'Para Birimi']
const satirlar = (n: number): string[][] =>
  Array.from({ length: n }, (_, i) => {
    const miktar = (i % 7) + 1 + (i === 77 ? 400 : 0) // ortada tek büyük miktar (uç değer satırı)
    const fiyat = 5 * ((i % 4) + 1)
    return [
      `E2E-SH-${String(Math.floor(i / 3) + 1).padStart(4, '0')}`,
      String((i % 3) + 1),
      'Z01',
      `E2E Tedarikci ${String((i % 3) + 1).padStart(2, '0')}`,
      `E2E Urun ${String((i % 5) + 1).padStart(2, '0')}`,
      `${String((i % 28) + 1).padStart(2, '0')}.09.2026`,
      String(miktar),
      String(fiyat),
      String(miktar * fiyat),
      'TRY',
    ]
  })
const dosya = () => ({
  name: 'uyd-sihirbaz.csv',
  mimeType: 'text/csv',
  buffer: Buffer.from([BASLIK, ...satirlar(150)].map((r) => r.join(',')).join('\n'), 'utf-8'),
})

test('eşleme sihirbazı: ızgara, kimlik kartı, sağlama, kritik alan kapısı', async ({ page }) => {
  test.setTimeout(120_000)
  await page.goto('/app/iceri-aktar')
  await page.getByLabel('bilgisayardan seçin').setInputFiles([dosya()])
  const devam = page.getByRole('button', { name: 'Devam: veri türü' })
  await expect(devam).toBeEnabled({ timeout: 30_000 })
  await devam.click()
  await page.getByRole('button', { name: 'Sütunları eşle' }).click()
  // Tur 25A: eşleme ızgarada; alan odaklı (üç bölgeli) pano varsayılan kapalı, aynı durumu düzenler
  await expect(page.getByTestId('izgara-tablo')).toBeVisible()
  await expect(page.getByTestId('pano-bolgeler')).toHaveCount(0)
  await page.getByRole('button', { name: 'Alan odaklı pano' }).click()
  await expect(page.getByTestId('pano-bolgeler')).toBeVisible()

  // ızgara: varsayılan dağıtık örnek, satır yanında neden, dosyanın tamamı notu
  const izgara = page.getByTestId('dosya-izgarasi')
  await expect(izgara.getByRole('radiogroup', { name: 'Örnek satırlar' }).getByRole('radio', { name: 'Dosyanın her yerinden' })).toHaveAttribute('aria-checked', 'true')
  await expect(izgara.getByRole('table', { name: 'Dosya önizleme' })).toContainText('en büyük Miktar')
  await expect(page.getByTestId('izgara-not')).toContainText('150 satır')

  // eşleme satırına gelince: ızgarada sütun vurgulu + kimlik kartı dosyanın tamamından
  const miktarSatiri = page.getByTestId('esli-quantity')
  await miktarSatiri.hover()
  await expect(page.locator('[data-testid^="izgara-sutun-"][data-vurgu="true"]')).toContainText('Miktar')
  const kart = page.getByTestId('sutun-karti')
  await expect(kart).toContainText('dosyanın tamamından')
  await expect(kart).toContainText('1 – 401')

  // Tur 22C: sağlama alt çubukta TEK satır; dört kontrol (i) ile açılan ayrıntıda, değerler aynen
  const bar = page.getByTestId('pano-alt-bar')
  const satir = bar.getByTestId('saglama-satiri')
  await expect(satir).toHaveAttribute('data-durum', 'tutuyor')
  await expect(satir).toContainText('Sağlama tutuyor')
  await expect(page.getByTestId('esleme-saglamasi')).toHaveCount(0)
  // normal durumda uyarı metni yok: amber satır yok, sağlama satırı uyarı tonunda değil; bağlantı eksikleri TEK satır
  await expect(page.locator('.dui-pairrow[data-tone="uyari"]')).toHaveCount(0)
  await expect(satir).not.toHaveAttribute('data-tone', 'uyari')
  await expect(bar.getByTestId('baglanti-uyari')).toContainText('bağlantı alanı eşlenmedi')
  await expect(bar.getByTestId('baglanti-uyari').getByRole('tooltip')).toBeHidden()
  for (const ad of ['Tümünü onayla', /öneriyi onayla$/]) {
    const b = page.getByRole('button', { name: ad }).first()
    if (await b.isVisible().catch(() => false)) if (await b.isEnabled()) await b.click()
  }
  const onay = page.getByTestId('kritik-onay')
  await expect(onay).toContainText('Miktar ←')
  await expect(page.getByTestId('kritik-rozet-quantity')).toBeVisible()
  // Uygula kapalı: neden paragraf değil düğmenin ipucu — üzerine gelince ve klavye odağında görünür
  const onizle = bar.getByRole('button', { name: 'Önizle ve uygula' })
  await expect(onizle).toBeDisabled() // aria-disabled
  await expect(page.getByTestId('uygula-engel')).toContainText('Kritik alanları gördüm')
  await expect(page.getByTestId('uygula-engel')).toBeHidden()
  await ekran(page, 'esleme-1440')
  console.log(`[22C] 1440 sayfa yüksekliği: ${await page.evaluate(() => document.documentElement.scrollHeight)} px`)
  await onizle.hover()
  await expect(page.getByTestId('uygula-engel')).toBeVisible()
  await ekran(page, 'esleme-1440-ipucu', false)
  await page.mouse.move(0, 0)
  await onizle.focus()
  await expect(page.getByTestId('uygula-engel')).toBeVisible()
  const ipucu = await page.getByTestId('uygula-engel').boundingBox()
  expect(ipucu!.y + ipucu!.height).toBeLessThanOrEqual(900) // yukarı açılır, ekran dışına taşmaz
  await expect(onizle).toHaveAttribute('aria-describedby', (await page.getByTestId('uygula-engel').getAttribute('id'))!)
  // sağlama ayrıntısı (i): çarpım dosyanın tamamından, satır toplamı
  await satir.getByRole('button', { name: 'Eşleme sağlaması: ayrıntı' }).click()
  const saglama = page.getByTestId('esleme-saglamasi')
  await expect(saglama.getByTestId('carpim-durum')).toHaveAttribute('data-durum', 'tutuyor')
  await expect(saglama.getByTestId('toplam-satir')).toContainText('dosyada 150')
  await ekran(page, 'esleme-1440-saglama-acik', false)
  await onay.getByRole('checkbox', { name: 'Kritik alanları gördüm' }).check()
  await expect(page.getByTestId('uygula-engel')).toHaveCount(0)
  await expect(onizle).toBeEnabled()
  await satir.getByRole('button', { name: 'Eşleme sağlaması: ayrıntı' }).click()
  await expect(page.getByTestId('esleme-saglamasi')).toHaveCount(0)

  // telefon (Tur 25A): ızgara sayfada (seçici satırı + sabit ilk sütun), Zorunlu n/N çipi alt sayfa açar; yatay taşma yok
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(page.getByTestId('dosya-izgarasi')).toBeVisible()
  await expect(page.getByTestId('zorunlu-ozet')).toBeVisible()
  expect(await yatayTasma(page)).toBe(0)
  await ekran(page, 'esleme-390')
  console.log(`[22C] 390 sayfa yüksekliği: ${await page.evaluate(() => document.documentElement.scrollHeight)} px`)
  await page.getByTestId('zorunlu-ozet').focus()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('dialog').getByTestId('alanlar-listesi')).toBeVisible()
  await ekran(page, 'esleme-390-zorunlu')
})
