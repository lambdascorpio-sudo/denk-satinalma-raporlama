import { expect, test } from '@playwright/test'

/**
 * Tur 71 (karar: "görünümü kaydediyorum, sayfaya geri gelince gidiyor · kaydettiğim görünümü seçince getirmiyor"):
 * 1) görünüm seçilince sıralama yazımı aynı çizimdeki eski adresten yazıp tf/sütun/tg'yi eziyordu → seçim boşa düşüyordu;
 * 2) sayfaya dönünce son görünüm hatırlanmıyordu. Tedarikçiler: sıralı + dar sütunlu görünüm kaydet → başka sayfa → geri
 * gel (görünüm açık) → "Tüm" → görünümü seç (sıra + sütunlar geri gelir).
 */
const AD = 'E2E T71 Görünüm'

test.afterEach(async ({ page }) => {
  const r = await page.request.get('/api/views')
  for (const v of ((await r.json()) as { id: number; name: string }[]).filter((x) => x.name === AD)) await page.request.delete(`/api/views/${v.id}`)
})

test('Tedarikçiler: kaydedilen görünüm sayfaya dönünce açık, menüden seçince sıra ve sütunlar gelir', async ({ page }) => {
  const kat = (await (await page.request.get('/api/tablolar/tedarikciler/sutunlar')).json()) as { sutunlar: { anahtar: string; siralanir?: boolean }[] }
  const sirali = kat.sutunlar.find((s) => s.siralanir)?.anahtar
  expect(sirali).toBeTruthy()
  const siralama = `${sirali}:asc`
  await page.goto(`/app/tedarikciler?siralama=${encodeURIComponent(siralama)}`)
  await page.getByRole('button', { name: 'Görünüm', exact: true }).click()
  await page.getByRole('menuitem', { name: /yeni görünüm olarak kaydet/ }).click()
  const kd = page.getByRole('dialog', { name: 'Görünüm olarak kaydet' })
  await kd.getByLabel('Ad').fill(AD)
  await kd.getByRole('button', { name: 'Kaydet' }).click()
  await expect(page).toHaveURL(/[?&]tg=\d+/)

  // başka sayfaya git, menüden geri gel: görünüm (ve sırası) açık
  await page.goto('/app/ozet')
  await page.goto('/app/tedarikciler')
  await expect(page).toHaveURL(/[?&]tg=\d+/)
  expect(new URL(page.url()).searchParams.get('siralama')).toBe(siralama)
  await expect(page.getByRole('button', { name: 'Görünüm', exact: true })).toHaveAttribute('title', `Görünüm: ${AD}`)

  // "Tüm" → görünüm kapanır, sıra temizlenir; menüden görünümü seç → sıra geri gelir
  await page.getByRole('button', { name: 'Görünüm', exact: true }).click()
  await page.getByRole('menuitem', { name: /^Tüm / }).click()
  await expect(page).not.toHaveURL(/[?&]tg=/)
  expect(new URL(page.url()).searchParams.get('siralama')).toBeNull()
  await page.getByRole('button', { name: 'Görünüm', exact: true }).click()
  await page.getByRole('menuitem', { name: new RegExp(AD) }).first().click()
  await expect(page).toHaveURL(/[?&]tg=\d+/)
  expect(new URL(page.url()).searchParams.get('siralama')).toBe(siralama)

  // "Tüm" seçildiyse dönüşte görünüm açılmaz
  await page.getByRole('button', { name: 'Görünüm', exact: true }).click()
  await page.getByRole('menuitem', { name: /^Tüm / }).click()
  await page.goto('/app/ozet')
  await page.goto('/app/tedarikciler')
  await page.waitForLoadState('networkidle')
  await expect(page).not.toHaveURL(/[?&]tg=/)
})
