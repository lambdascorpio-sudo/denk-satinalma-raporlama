import { expect, test, type Locator } from '@playwright/test'
import { ac, satiraTikla } from './yardimci'

/**
 * Mesaj 30 G3 (karar 11): çekmece listesinde tablo filtresi GERÇEK sunucuyla — Tedarikçi çekmecesi › Siparişler
 * (sayfalı, 20'şer). Filtre listenin TAMAMINDA: sonuç satırı "N / M satır" = ayak "x / N gösteriliyor"; M = süzgeçsiz
 * toplam. Ortak uydurma tohum (sunucu_e2e.py); veri değişmez.
 */
async function ozet(kok: Locator): Promise<[number, number]> {
  const o = kok.getByRole('region', { name: 'Bu tablo' }).getByTestId('tablo-ozet')
  await expect(o).not.toHaveAttribute('aria-busy', 'true')
  const m = /([\d.]+)\s*\/\s*([\d.]+)\s*satır/.exec((await o.textContent()) ?? '')
  expect(m, 'sonuç satırı okunamadı').not.toBeNull()
  return [Number(m![1]!.replace(/\./g, '')), Number(m![2]!.replace(/\./g, ''))]
}

test('tedarikçi çekmecesi › Siparişler: filtre tüm listede, sonuç satırı = ayak sayısı', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 })
  await ac(page, '/app/tedarikciler', 1)
  await satiraTikla(page, 0)
  const kok = page.locator('.dui-drawer').first()
  await expect(kok).toBeVisible()
  await kok.getByRole('tab', { name: /^Siparişler/ }).click()
  const serit = kok.getByRole('region', { name: 'Bu tablo' })
  await expect(serit).toBeVisible()
  const [, toplam] = await ozet(kok)
  expect(toplam).toBeGreaterThan(0)

  // Firma sütunu (liste; 560 px çekmecede dar kip başlıkta göstermez → "+ Filtre ekle"): ilk değer → Uygula
  await serit.getByRole('button', { name: 'Filtre ekle' }).click()
  const alan = page.getByRole('dialog', { name: 'Filtre ekle' })
  await alan.getByLabel('Alan ara').fill('Firma')
  await alan.getByRole('button', { name: /^Firma/ }).first().click()
  const pen = page.getByRole('dialog', { name: 'Firma filtresi' })
  const kutu = pen.getByRole('checkbox').filter({ hasNotText: /Tümünü|Hiçbiri|\(boş\)/ }).first()
  await expect(kutu).toBeVisible()
  await kutu.check()
  await pen.getByRole('button', { name: 'Uygula' }).click()
  await expect(serit.getByRole('list', { name: 'Tablo filtreleri' }).getByRole('listitem')).toHaveCount(1)

  const [n, m] = await ozet(kok)
  expect(m).toBe(toplam)
  expect(n).toBeGreaterThan(0)
  expect(n).toBeLessThanOrEqual(toplam)
  // ayak: "x / N gösteriliyor" — N sonuç satırıyla AYNI (eldeki 20'den değil, listenin tamamından)
  const ayak = kok.getByText(/gösteriliyor$/)
  await expect(ayak).toBeVisible()
  const a = /([\d.]+)\s*\/\s*([\d.]+)\s*gösteriliyor/.exec((await ayak.textContent()) ?? '')
  expect(Number(a![2]!.replace(/\./g, ''))).toBe(n)
  expect(Number(a![1]!.replace(/\./g, ''))).toBe(Math.min(n, 20))
})
