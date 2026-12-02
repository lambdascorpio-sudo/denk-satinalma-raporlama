import { expect, test } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { join } from 'node:path'

/**
 * Tur 31-D: sipariş çekmecesi → Süreç sekmesi → Onay akışı. Kademe sırası, onaylayan kişi, süre, en uzun kademe
 * (turuncu tek istisna), yer tutucu kademe "bekliyor"; onay bilgisi boş siparişte nötr durum. Tohum UYDURMA
 * (onay_tohum.py), test sonunda geri alınır; ortak tohum değişmez.
 */
const db = () => join(process.env.E2E_GECICI ?? '.', 'db', 'procurement.db')
const tohum = (kip: 'ekle' | 'sil') =>
  JSON.parse(execFileSync(process.env.E2E_PYTHON ?? 'python', [join(import.meta.dirname, 'onay_tohum.py'), db(), kip]).toString()) as {
    dolu: number
    bos: number
    bos_metin: string | null
  }

let t: ReturnType<typeof tohum>
test.beforeAll(() => {
  t = tohum('ekle')
  expect(t.bos_metin).toBeNull()
})
test.afterAll(() => {
  tohum('sil')
})

test('Süreç sekmesi: onay akışı kademe kademe; boş siparişte nötr durum', async ({ page }) => {
  await page.goto(`/app/siparisler?cekmece=${encodeURIComponent(`siparis:${t.dolu}:surec`)}`)
  const bolum = page.getByTestId('onay-akisi')
  await expect(bolum).toBeVisible()
  const k = bolum.getByTestId('kademe')
  await expect(k).toHaveCount(4)
  await expect(k.nth(0)).toContainText('Kademe 1')
  await expect(k.nth(0)).toContainText('E2E ONAYCI BIR')
  // ortak tohumda sipariş tarihi yok: 1. kademe başlangıcı onay tarihine düşmez → süre "sipariş tarihi yok"
  await expect(k.nth(0)).toContainText('sipariş tarihi yok')
  await expect(k.nth(1)).toContainText('2,0')
  await expect(k.nth(1)).toContainText('en uzun')
  await expect(k.nth(1)).toHaveAttribute('data-ton', 'istisna')
  await expect(k.nth(0)).not.toHaveAttribute('data-ton', 'istisna')
  await expect(k.nth(2)).toContainText('1,0')
  await expect(k.nth(3)).toContainText('bekliyor')
  await expect(k.nth(3)).toContainText('gündür')
  await expect(bolum).toContainText('1 kademe bekliyor')

  await page.goto(`/app/siparisler?cekmece=${encodeURIComponent(`siparis:${t.bos}:surec`)}`)
  const bos = page.getByTestId('onay-akisi')
  await expect(bos).toContainText('Bu sipariş için onay bilgisi yok')
  await expect(bos.getByTestId('kademe')).toHaveCount(0)
})
