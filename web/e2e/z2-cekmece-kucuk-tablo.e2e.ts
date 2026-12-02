import { expect, test, type Locator, type Page } from '@playwright/test'
import { ac, satiraTikla, yatayTasma } from './yardimci'

/**
 * Filtre yayma Z2 — GERÇEK sunucuyla (ortak uydurma tohum sunucu_e2e.py; veri değişmez):
 * - Tedarikçi çekmecesi › Siparişler: göreli tarih ("Son 30 gün") SUNUCUNUN veri tarihine göre. Tohumda son sipariş
 *   bugünden 64 gün önce → bugüne göre 0 satır, veri tarihine göre her tedarikçide 1 satır. "Tümü, filtreyle" ile
 *   Siparişler sayfasına taşınan aynı filtre sunucuda AYNI sayıyı verir. Tutar başlığı "TL" demez.
 * - Sipariş çekmecesi › Kalemler: Üç yönlü eşleşme tablosu filtreli; sonuç satırı = tablo satırı.
 * - Ürünler 390: "Filtre N" şeridi; sonuç satırı = kart sayısı; yatay taşma yok.
 */
async function ozet(kok: Locator): Promise<[number, number]> {
  const o = kok.getByTestId('tablo-ozet')
  await expect(o).not.toHaveAttribute('aria-busy', 'true')
  const m = /([\d.]+)\s*\/\s*([\d.]+)\s*satır/.exec((await o.textContent()) ?? '')
  expect(m, 'sonuç satırı okunamadı').not.toBeNull()
  return [Number(m![1]!.replace(/\./g, '')), Number(m![2]!.replace(/\./g, ''))]
}
async function alanAc(p: Page, serit: Locator, ad: string): Promise<Locator> {
  await serit.getByRole('button', { name: 'Filtre ekle' }).click()
  const alan = p.getByRole('dialog', { name: 'Filtre ekle' })
  await alan.getByLabel('Alan ara').fill(ad)
  await alan.getByRole('button', { name: new RegExp(`^${ad}`) }).first().click()
  return p.getByRole('dialog', { name: `${ad} filtresi` })
}

test('tedarikçi çekmecesi › Siparişler: "Son 30 gün" veri tarihine göre = liste sayfasıyla aynı; tutar TL demez', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 })
  await ac(page, '/app/tedarikciler', 1)
  await satiraTikla(page, 0)
  const kok = page.locator('.dui-drawer').first()
  await expect(kok).toBeVisible()
  await kok.getByRole('tab', { name: /^Siparişler/ }).click()
  const serit = kok.getByRole('region', { name: 'Bu tablo' })
  await expect(serit).toBeVisible()
  await expect(kok.getByRole('columnheader', { name: /Tutar · TL/ })).toHaveCount(0)
  await expect(kok.getByText(/ TRY$/).first()).toBeVisible()
  const [, toplam] = await ozet(serit)

  const pen = await alanAc(page, serit, 'Tarih')
  await pen.getByRole('button', { name: 'Son 30 gün' }).click()
  await pen.getByRole('button', { name: /^Uygula/ }).click()
  await expect(serit.getByRole('list', { name: 'Tablo filtreleri' }).getByRole('listitem')).toHaveCount(1)
  const [n, m] = await ozet(serit)
  expect(m).toBe(toplam)
  expect(n).toBe(1) // bugüne göre hesaplansa 0

  await kok.getByText(/Tümü · Siparişler’de, filtreyle/).click()
  await expect.poll(() => new URL(page.url()).searchParams.getAll('tf')).toEqual(['donem_tarihi:son_30:']) // formatTf: değersiz op
  const liste = page.locator('[role=region][aria-label="Bu tablo"]:not(.dui-drawer *)').first()
  await expect(liste).toBeVisible()
  const [ln] = await ozet(liste)
  expect(ln).toBe(n)
})

test('sipariş çekmecesi › Kalemler: üç yönlü eşleşme filtreli, sonuç satırı = tablo satırı', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 })
  await ac(page, '/app/siparisler', 1)
  await satiraTikla(page, 0)
  const kok = page.locator('.dui-drawer').first()
  await expect(kok).toBeVisible()
  await kok.getByRole('tab', { name: /^Kalemler/ }).click()
  const seritler = kok.getByRole('region', { name: 'Bu tablo' })
  await expect(seritler).toHaveCount(2) // Üç yönlü eşleşme + Kalemler
  const serit = seritler.first()
  const izgara = kok.getByRole('grid', { name: 'Üç yönlü eşleşme' })
  const satir = izgara.locator('[role=row]:not(.dui-table__row--head)')
  const [, toplam] = await ozet(serit)
  await expect.poll(() => satir.count()).toBe(toplam)
  // Tur 73 (karar: "kalemlerde sütunlar birbirine giriyor"): dar çekmecede başlık ve her satırın hücreleri AYNI izde
  // (satır ızgarası içeriğe göre genişlemez); gelen + stok sütunu var
  await expect(izgara.getByRole('columnheader', { name: /Gelen · stok/ })).toBeVisible()
  const kayma = await izgara.evaluate((g) => {
    const bas = [...g.querySelectorAll('[role=columnheader]')].map((h) => h.getBoundingClientRect())
    let enCok = 0
    for (const r of g.querySelectorAll('[role=row]:not(.dui-table__row--head)'))
      [...r.querySelectorAll(':scope > [role=gridcell]')].forEach((c, i) => {
        const a = c.getBoundingClientRect()
        if (bas[i]) enCok = Math.max(enCok, Math.abs(a.left - bas[i].left), Math.abs(a.width - bas[i].width))
      })
    return enCok
  })
  expect(kayma, 'başlık ile satır hücreleri arasındaki en büyük kayma (px)').toBeLessThanOrEqual(1)

  const pen = await alanAc(page, serit, 'Kalem')
  const kutu = pen.getByRole('checkbox').filter({ hasNotText: /Tümünü|Hiçbiri|\(boş\)/ }).first()
  await expect(kutu).toBeVisible()
  await kutu.check()
  await pen.getByRole('button', { name: /^Uygula/ }).click()
  await expect(serit.getByRole('list', { name: 'Tablo filtreleri' }).getByRole('listitem')).toHaveCount(1)
  const [n, m] = await ozet(serit)
  expect(m).toBe(toplam)
  expect(n).toBeGreaterThan(0)
  await expect.poll(() => satir.count()).toBe(n)
})

test('Ürünler 390: "Filtre 1" şeridi, sonuç satırı = kart sayısı, taşma yok', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto(`/app/urunler?tf=${encodeURIComponent('name:in:E2E Urun 01|E2E Urun 02')}`)
  const serit = page.getByRole('region', { name: 'Bu tablo' })
  await expect(serit).toBeVisible()
  await expect(serit.getByRole('button', { name: /Filtre 1/ })).toBeVisible()
  const [n] = await ozet(serit)
  expect(n).toBe(2)
  await expect.poll(() => page.locator('[data-testid=urun-kartlari] > *').count()).toBe(n)
  await expect.poll(() => yatayTasma(page)).toBeLessThanOrEqual(0)
})
