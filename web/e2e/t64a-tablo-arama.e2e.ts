import { expect, test, type Page } from '@playwright/test'
import { existsSync, mkdirSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

// Tur 64-A (karar: "mobilde tüm tablolarda aşağı kaydırınca arama filtresi hemen sütunların üstüne gelsin … sip no,
// tedarikçi adı, ürün adı, tutar vs ne yazarsa onu filtrelesin"). Ölçüm getBoundingClientRect ile; görüntüler KAPI'ya.
const VARSAYILAN = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..', '..', '..', 'arastirma', 'denk-tur64', 'arama')
const GORUNTU = process.env.ARAMA_CIKTI ?? (existsSync(dirname(VARSAYILAN)) ? VARSAYILAN : join(tmpdir(), 'denk-tur64-arama'))

async function olc(p: Page) {
  return p.evaluate(() => {
    const kutu = document.querySelector('.dui-tarama__kutu') as HTMLElement | null
    if (!kutu) return null
    const ust = parseFloat(getComputedStyle(kutu).getPropertyValue('--dui-sticky-top')) || 0
    // Tur 67-B/67-D: masaüstü/tablette kutu araç satırında (satırın yuvası ya da satırdaki çatı) — yapışan kat satırın
    // tamamı; kart çatısında çatı; telefonda kutunun kendisi
    const kat = (kutu.closest('[data-yuva="arama"], [data-yuva="cati-arama"]') ? (kutu.closest('.dui-ritim__satir') ?? kutu.closest('.dui-cati')) : null) ?? kutu
    const k = kat.getBoundingClientRect()
    const bas = [...document.querySelectorAll<HTMLElement>('.dui-table__row--head')].find((e) => e.getBoundingClientRect().height > 0)
    const b = bas?.getBoundingClientRect() ?? null
    return { ust, kutuUst: k.top, kutuAlt: k.bottom, kutuSol: k.left, kutuSag: k.right, basUst: b?.top ?? null, genislik: document.documentElement.clientWidth, kaydirma: window.scrollY, tasma: document.documentElement.scrollWidth - document.documentElement.clientWidth }
  })
}

async function satirlar(p: Page) {
  return p.locator('[role=grid] [role=row]:not(.dui-table__row--head)').allInnerTexts()
}

async function ara(p: Page, q: string) {
  const k = p.getByTestId('siparis-ara')
  await k.fill(q)
  await expect.poll(() => new URL(p.url()).searchParams.get('ara')).toBe(q)
  await expect(p.getByTestId('tablo-cati')).not.toContainText('Aranıyor')
}

test.beforeAll(() => mkdirSync(GORUNTU, { recursive: true }))

test('412: Siparişler — aşağı kaydırınca arama kutusu sütun başlıklarının hemen üstünde yapışık; no / tedarikçi / tutar ile arar', async ({ page }) => {
  await page.setViewportSize({ width: 412, height: 860 })
  await page.goto('/app/siparisler')
  await expect.poll(async () => (await satirlar(page)).length).toBeGreaterThanOrEqual(10)
  const once = await olc(page)
  expect(once).not.toBeNull()
  await page.mouse.wheel(0, 1600)
  await expect.poll(async () => (await olc(page))?.kaydirma ?? 0).toBeGreaterThan(600)
  await page.waitForTimeout(300)
  const o = (await olc(page))!
  // kutu üst çubuğun hemen altına yapışık (çakışma yok), başlık kutunun hemen altında
  expect(Math.abs(o.kutuUst - o.ust)).toBeLessThanOrEqual(2)
  if (o.basUst !== null) expect(Math.abs(o.basUst - o.kutuAlt)).toBeLessThanOrEqual(2)
  expect(o.kutuSol).toBeGreaterThanOrEqual(0)
  expect(o.kutuSag).toBeLessThanOrEqual(o.genislik + 0.5)
  expect(o.tasma).toBeLessThanOrEqual(0)
  await page.screenshot({ path: `${GORUNTU}/412-siparisler-kaydirilmis.png` })

  // telefonda satır kartı yalnız birincil sütunu gösterir → doğrulama tablo çatısının sayısı + toplamı ile (sunucu kümesi)
  const cati = page.getByTestId('tablo-cati')
  // sipariş no
  await ara(page, 'E2E-SIP-0007')
  await expect(cati).toContainText(/1\s*\/\s*1\s*satır · toplam 298 TL/)
  // tedarikçi adı (Türkçe büyük/küçük farkı yok): 60 siparişin 8'i "E2E Tedarikci 03"
  await ara(page, 'e2e tedarikci 03')
  await expect(page.getByText('8 / 8 sipariş yüklendi')).toBeVisible()
  // tutar: SIP-0007 = 4 × 74,5 = 298,00 TL — ekrandaki yazımla; sipariş no ile birlikte (VE) tek satır
  await ara(page, '298,00')
  await expect(cati).toContainText(/satır · toplam/)
  await ara(page, '298,00; E2E-SIP-0007')
  await expect(cati).toContainText(/1\s*\/\s*1\s*satır · toplam 298 TL/)
  await page.screenshot({ path: `${GORUNTU}/412-siparisler-tutar-aramasi.png` })
  // sonuç yok → söylenir + temizle
  await ara(page, 'yok-boyle-bir-kayit')
  await expect(page.getByTestId('arama-bos')).toBeVisible()
  await page.getByTestId('arama-bos').getByRole('button', { name: 'Aramayı temizle' }).click()
  await expect.poll(() => new URL(page.url()).searchParams.get('ara')).toBeNull()
  await expect.poll(async () => (await satirlar(page)).length).toBeGreaterThanOrEqual(10)
})

test('1366: Siparişler — kutu araç satırında (Tur 67-B), satır yapışık, kalıcılık URL’de (yenilenince kalır)', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 800 })
  await page.goto('/app/siparisler?ara=E2E-SIP-0012')
  await expect.poll(() => satirlar(page)).toHaveLength(1)
  await expect(page.getByTestId('siparis-ara')).toHaveValue('E2E-SIP-0012')
  await expect(page.getByTestId('arama-cipi')).toContainText('ara: E2E-SIP-0012')
  await page.reload()
  await expect(page.getByTestId('siparis-ara')).toHaveValue('E2E-SIP-0012')
  await expect.poll(() => satirlar(page)).toHaveLength(1)
  const o = (await olc(page))!
  expect(o.tasma).toBeLessThanOrEqual(0)
  if (o.basUst !== null) expect(o.basUst).toBeGreaterThanOrEqual(o.kutuAlt - 1)
  // Tur 67-B: kutu araç satırının arama yuvasında, tablo çatısından önce (aynı sıra)
  expect(await page.getByTestId('siparis-ara').evaluate((i) => !!i.closest('.dui-ritim__satir [data-yuva="arama"]'))).toBe(true)
  await page.screenshot({ path: `${GORUNTU}/1366-siparisler-arama.png` })
  await page.goto('/app/siparisler')
  await expect.poll(async () => (await satirlar(page)).length).toBeGreaterThanOrEqual(10)
  await page.mouse.wheel(0, 1200)
  await page.waitForTimeout(300)
  const k = (await olc(page))!
  expect(Math.abs(k.kutuUst - k.ust)).toBeLessThanOrEqual(2)
  if (k.basUst !== null) expect(Math.abs(k.basUst - k.kutuAlt)).toBeLessThanOrEqual(2)
  await page.screenshot({ path: `${GORUNTU}/1366-siparisler-kaydirilmis.png` })
})

// Tur 67-B (karar: "arama ile sağdaki filtre, sütun gibi butonlarla aynı sıraya"): masaüstü/tablette her listede kutu
// araç satırında, çatıdan önce; satır taşmaz, sayfa yatay taşmaz; kaydırınca satır (kutu + düğmeler) yapışık kalır.
// Tur 67-D (karar: "Açık siparişlerde de arama kısmı tek başına"): 768–1023'te satır sarar — kutu satırdaki ÇATININ
// içinde, düğmelerden önce (sarınca düğmelerle birlikte iner); her genişlikte kutu ile Filtre ekle aynı satırda (±4 px).
for (const w of [768, 1024, 1536]) {
  test(`${w}: listelerde arama araç satırında, taşma yok, kaydırınca erişilebilir`, async ({ page }) => {
    await page.setViewportSize({ width: w, height: 800 })
    for (const yol of ['siparisler', 'tedarikciler', 'urunler', 'teklifler', 'talepler', 'acik-siparisler']) {
      await page.goto(`/app/${yol}`)
      const yuvaAdi = w < 1024 ? 'cati-arama' : 'arama'
      const kutu = page.locator(`.dui-ritim__satir [data-yuva="${yuvaAdi}"] .dui-tarama__kutu input`)
      await expect(kutu, `${yol}@${w}: kutu satırda (${yuvaAdi})`).toHaveCount(1)
      await page.waitForTimeout(400)
      const o = await page.evaluate((ad) => {
        const satir = document.querySelector(`.dui-ritim__satir:has([data-yuva="${ad}"] .dui-tarama__kutu)`) as HTMLElement
        const yuva = satir.querySelector(`[data-yuva="${ad}"]`) as HTMLElement
        const filtre = satir.querySelector('[data-yuva="cati"] button[aria-label="Filtre ekle"]') as HTMLElement
        const ys = yuva.getBoundingClientRect()
        const fs = filtre.getBoundingClientRect()
        return {
          tasma: document.documentElement.scrollWidth - document.documentElement.clientWidth,
          satirTasma: satir.scrollWidth - satir.clientWidth,
          kutuGenislik: ys.width,
          filtredenOnce: !!(yuva.compareDocumentPosition(filtre) & Node.DOCUMENT_POSITION_FOLLOWING),
          merkezFarki: Math.abs((ys.top + ys.bottom) / 2 - (fs.top + fs.bottom) / 2),
        }
      }, yuvaAdi)
      expect(o.tasma, `${yol}@${w}: sayfa yatay taşma`).toBeLessThanOrEqual(0)
      expect(o.satirTasma, `${yol}@${w}: araç satırı taşma`).toBeLessThanOrEqual(1)
      expect(o.kutuGenislik, `${yol}@${w}: kutu genişliği`).toBeGreaterThanOrEqual(120)
      expect(o.filtredenOnce, `${yol}@${w}: arama Filtre ekle'den önce`).toBe(true)
      expect(o.merkezFarki, `${yol}@${w}: arama Filtre ekle ile aynı satırda`).toBeLessThanOrEqual(4)
      await page.screenshot({ path: `${GORUNTU}/${w}-${yol}.png` })
      if (yol === 'siparisler') {
        await page.mouse.wheel(0, 1200)
        await page.waitForTimeout(300)
        const k = (await olc(page))!
        expect(Math.abs(k.kutuUst - k.ust), `${yol}@${w}: satır üst çubuğa yapışık`).toBeLessThanOrEqual(2)
        if (k.basUst !== null) expect(Math.abs(k.basUst - k.kutuAlt), `${yol}@${w}: başlık satırın altında`).toBeLessThanOrEqual(2)
        await page.screenshot({ path: `${GORUNTU}/${w}-${yol}-kaydirilmis.png` })
      }
    }
  })
}
