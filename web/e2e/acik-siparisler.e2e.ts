import { expect, test, type Page } from '@playwright/test'
import { yatayTasma } from './yardimci'

/**
 * Tur 63-B: Açık siparişler — Sütunlar panelindeki sıra tabloya uygulanır · grup Excel'i tedarikçi adının hücresinde ·
 * tanım / not (i) ipuçları · 1366 ve 412'de taşma ve üst üste binme yok (görünen hücre kutuları kesişmez, kırpılan
 * tanım öğesi yok). Ortak tohumda termin yok (kuyruk kilitli) → `/api/acik-siparisler/**` yanıtları tarayıcıda UYDURMA
 * veriyle verilir (sunucu ve DB'ye dokunulmaz); kabuk, oturum ve diğer uçlar gerçek sunucudan.
 */
// /api istekleri servis çalışanından geçerse page.route görmez
test.use({ serviceWorkers: 'block' })

const UZUN = (n: number) => `UYDURMA TEDARİKÇİ ${n} SES İHTİYAÇ MADDELERİ VE GIDA OTOMOTİV SANAYİ TİCARET LİMİTED ŞİRKETİ`
const OZET = {
  reference_date: '2026-10-03', tanim: 'açık (teslim bekleyen) kalem: uydurma tanım', tolerans_pct: 20, yaklasan_gun: 14,
  acik: { toplam_kalem: 400, acik_kalem: 12, hic_gelmedi: 10, eksik: 2, onay_yok: 0, termin_bos: 0 },
  kuyruklar: {
    gelecek: { durum: 'hesaplandi', sayi: 12, tutar_try: 120_000, tedarikci: 3 },
    gecikmis: { durum: 'hesaplandi', sayi: 0, tutar_try: null, tedarikci: 0 },
    fatura: { durum: 'veri-yok', sayi: null, neden: 'fatura fiyatı veride yok' },
    baglanti: { durum: 'veri-yok', sayi: null, neden: 'fatura no veride yok' },
  },
}
const SATIRLAR = Array.from({ length: 12 }, (_, i) => {
  const sid = 7 + (i % 3)
  return {
    item_id: i + 1, order_id: i + 1, order_no: `E2E-ACK-${String(i + 1).padStart(4, '0')}`, supplier_id: sid, supplier_name: UZUN(sid),
    supplier_code: `T-${sid}`, product_name: `Uydurma ürün ${i}`, quantity: 10 + i, received_qty: 0, kalan: 10 + i, unit: 'KG',
    tutar_try: 1000 * (i + 1), promised_date: '2026-10-05', gecikme_gun: -2, buyer: `ALICI${i % 3}`,
  }
})
const GRUPLAR = [7, 8, 9].map((sid) => ({
  supplier_id: sid, supplier_name: UZUN(sid), supplier_code: `T-${sid}`, supplier_vkn: `${sid}234567890`, kalem: 4,
  tutar_try: 40_000 + sid, en_erken_termin: '2026-10-04',
}))
const K = (anahtar: string, ad: string, grup: string, tur: string) => ({
  anahtar, ad, grup, tur, varsayilan_gorunur: false, filtrelenir: true, siralanir: true, veri_yok: false,
})
const KATALOG = {
  tablo: 'kalemler',
  gruplar: [{ anahtar: 'siparis', ad: 'Sipariş' }, { anahtar: 'organizasyon', ad: 'Organizasyon' }],
  sutunlar: [
    K('order_no', 'Sipariş No', 'siparis', 'metin'), K('supplier_name', 'Tedarikçi', 'tedarikci', 'metin'),
    K('product_name', 'Malzeme / hizmet adı', 'malzeme', 'metin'), K('quantity', 'Miktar', 'malzeme', 'sayi'),
    K('promised_date', 'Teslim tarihi (termin)', 'teslim', 'tarih'), K('buyer', 'Satınalmacı', 'organizasyon', 'metin'),
    K('requestor', 'Talep eden', 'organizasyon', 'metin'),
  ],
}

async function uydur(page: Page) {
  await page.route('**/api/acik-siparisler/**', async (r) => {
    const u = new URL(r.request().url())
    const yanit = (body: unknown) => r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) })
    if (u.pathname === '/api/acik-siparisler/') return yanit(OZET)
    if (u.pathname === '/api/acik-siparisler/tablo/sutunlar') return yanit(KATALOG)
    if (u.pathname === '/api/acik-siparisler/tablo/degerler') return yanit({ degerler: [], toplam: 0 })
    if (u.pathname === '/api/acik-siparisler/liste')
      return yanit({
        // gruplu liste sunucuda tedarikçiye göre sıralı gelir (grup başlığı ardışık satırların üstüne)
        durum: 'hesaplandi', toplam: SATIRLAR.length, tutar_try: 78_000,
        satirlar: u.searchParams.get('grupla') === 'true' ? [...SATIRLAR].sort((x, y) => x.supplier_id - y.supplier_id) : SATIRLAR,
        gruplar: u.searchParams.get('grupla') === 'true' ? GRUPLAR : [],
        dayanak: { kural: 'termin ≤ veri tarihi + 14 gün', termin_bos: 3 },
        tablo_ozet: { satir: SATIRLAR.length, toplam_satir: SATIRLAR.length, toplam_try: null, kural: 'x', n: 0 },
      })
    return r.continue()
  })
}

/** Görünen hücrelerin kutuları (taşan içerik dahil: hücre `overflow: visible` ise metnin kendi kutusu) — satır başına. */
async function hucreKutulari(page: Page, enCok = 8) {
  return page.evaluate((n) => {
    const satirlar = [...document.querySelectorAll('[role="grid"] [role="row"]')].filter((r) => !r.classList.contains('dui-table__row--head')).slice(0, n)
    return satirlar.map((row) =>
      [...row.querySelectorAll(':scope > [role="gridcell"]')]
        .filter((c) => getComputedStyle(c).display !== 'none' && (c.textContent ?? '').trim() !== '')
        .map((c) => {
          const k = c.getBoundingClientRect()
          const rg = document.createRange()
          rg.selectNodeContents(c)
          const m = rg.getBoundingClientRect()
          const kirp = getComputedStyle(c).overflowX !== 'visible'
          const x1 = kirp ? Math.max(k.left, m.left) : m.left
          const x2 = kirp ? Math.min(k.right, m.right) : m.right
          const y1 = kirp ? Math.max(k.top, m.top) : m.top
          const y2 = kirp ? Math.min(k.bottom, m.bottom) : m.bottom
          return { ad: (c.textContent ?? '').slice(0, 24), genislik: k.width, x1, x2, y1, y2 }
        }),
    )
  }, enCok)
}

async function binmeYok(page: Page) {
  const satirlar = await hucreKutulari(page)
  expect(satirlar.length).toBeGreaterThan(2)
  for (const hucreler of satirlar) {
    for (const h of hucreler) expect(h.genislik, `hücre çöktü: "${h.ad}"`).toBeGreaterThanOrEqual(16)
    for (let i = 0; i < hucreler.length; i++)
      for (let j = i + 1; j < hucreler.length; j++) {
        const a = hucreler[i]!
        const b = hucreler[j]!
        const w = Math.min(a.x2, b.x2) - Math.max(a.x1, b.x1)
        const h = Math.min(a.y2, b.y2) - Math.max(a.y1, b.y1)
        expect(w > 1 && h > 1, `üst üste: "${a.ad}" × "${b.ad}"`).toBe(false)
      }
  }
}

/** Tanım satırı kırpılmıyor: içerik kutusu kendi genişliğine sığar. */
async function tanimKirpilmaz(page: Page) {
  const t = page.getByTestId('acik-tanim')
  await expect(t).toBeVisible()
  const { s, c } = await t.evaluate((e) => ({ s: e.scrollWidth, c: e.clientWidth }))
  expect(s, 'tanım satırı kırpılıyor').toBeLessThanOrEqual(c + 1)
}

const grid = (p: Page) => p.getByRole('grid', { name: /^Gelmesi gereken/ })
const basliklar = async (p: Page) => (await grid(p).getByRole('columnheader').allTextContents()).map((x) => x.trim())

test('1366: Sütunlar sırası tabloya · grup Excel adın yanında · (i) ipuçları · binme ve taşma yok', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 })
  await uydur(page)
  await page.goto('/app/acik-siparisler?benim=0&grupla=1')
  await expect(grid(page)).toBeVisible()
  await expect(page.getByTestId('acik-veri-tarihi')).toHaveText('veri tarihi: 03.10.2026')

  // (i) ipuçları: görünürde kısa ad, açıklama panelde
  await page.getByRole('button', { name: 'Açık kalem: tanım' }).click()
  await expect(page.getByTestId('acik-tanim-bilgi')).toContainText('12 / 400 kalem açık')
  await expect(page.getByTestId('acik-tanim-bilgi')).toContainText('termin hesapları bu tarihe göre')
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: 'Dayanak: açıklama' }).click()
  await expect(page.getByTestId('acik-dayanak-bilgi')).toContainText('termin ≤ veri tarihi + 14 gün')
  await page.keyboard.press('Escape')

  // grup Excel'i tedarikçi adının HÜCRESİNDE
  const excel = page.getByTestId('acik-grup-excel-7')
  await expect(excel).toBeVisible()
  await expect(grid(page).getByRole('gridcell').filter({ has: excel })).toContainText('UYDURMA TEDARİKÇİ 7')

  // sütun sırası: panelde Satınalmacı'yı üç basamak yukarı al → Bitti → başlık sırası değişir
  const once = await basliklar(page)
  const aliciOnce = once.findIndex((b) => b.startsWith('Satınalmacı'))
  expect(aliciOnce).toBeGreaterThan(3)
  await page.getByRole('region', { name: 'Bu tablo' }).or(page.getByRole('group', { name: 'Tablo araçları' })).getByRole('button', { name: 'Sütunlar' }).click()
  const panel = page.getByRole('dialog', { name: 'Sütunlar' })
  for (let i = 0; i < 3; i++) await panel.getByRole('button', { name: 'Satınalmacı yukarı' }).click()
  await panel.getByRole('button', { name: 'Bitti' }).click()
  await expect.poll(async () => (await basliklar(page)).findIndex((b) => b.startsWith('Satınalmacı'))).toBe(aliciOnce - 3)
  // grup Excel'i sıra değişince de adın yanında
  await expect(grid(page).getByRole('gridcell').filter({ has: excel })).toContainText('UYDURMA TEDARİKÇİ 7')

  await tanimKirpilmaz(page)
  await binmeYok(page)
  expect(await yatayTasma(page)).toBeLessThanOrEqual(0)
})

test('412: tanım satırı kırpılmaz (notlar tek (i) içinde) · kart satırında tutar ile ad üst üste binmez', async ({ page }) => {
  await page.setViewportSize({ width: 412, height: 915 })
  await uydur(page)
  for (const grupla of ['1', '0']) {
    await page.goto(`/app/acik-siparisler?benim=0&grupla=${grupla}`)
    await expect(grid(page)).toBeVisible()
    await tanimKirpilmaz(page)
    await binmeYok(page)
    expect(await yatayTasma(page)).toBeLessThanOrEqual(0)
  }
  // dar ekranda notlar ayrı (i) değil: tanım panelinin içinde bölüm — kırpılan bilgi yok
  await expect(page.getByRole('button', { name: 'Dayanak: açıklama' })).toHaveCount(0)
  await page.getByRole('button', { name: 'Açık kalem: tanım' }).click()
  const p = page.getByTestId('acik-tanim-bilgi')
  await expect(p).toContainText('12 / 400 kalem açık')
  await expect(p.getByTestId('acik-dayanak')).toContainText('termin ≤ veri tarihi + 14 gün')
})
