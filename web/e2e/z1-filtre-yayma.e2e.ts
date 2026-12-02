import { execFileSync } from 'node:child_process'
import { join } from 'node:path'
import { expect, test, type Locator, type Page } from '@playwright/test'

/**
 * Mesaj 30 yayma (G2 eksikleri, Z1) — GERÇEK sunucuyla: elle çizilen tablolar (küçük tablo, gruplu rapor tablosu) başlık
 * hunisiyle süzülür; satır sayısı = sonuç satırı ("N / M satır"); hazır rapor Excel'i ekrandaki filtreyle (`tf`) iner:
 * Excel veri satırı = ekrandaki satır. Ortak e2e tohumu.
 */

async function ozetSayilari(k: Locator): Promise<[number, number]> {
  const oz = k.getByTestId('tablo-ozet')
  await expect(oz).toBeVisible()
  const m = /([\d.]+)\s*\/\s*([\d.]+)\s*satır/.exec((await oz.textContent()) ?? '')
  expect(m, 'sonuç satırı okunamadı').not.toBeNull()
  return [Number(m![1]!.replace(/\./g, '')), Number(m![2]!.replace(/\./g, ''))]
}

/**
 * Değer listesi ≥2 değerli ilk sütunda ilk değeri seçip uygular. `enAz` > 1 (Tur 61-H): değerler sırayla seçilir, seçilenlerin
 * satır sayısı (listedeki sayı) `enAz`a varınca uygulanır; son değer hiç seçilmez (süzülen < tümü). Varamayan sütun atlanır.
 */
async function ilkDegerleFiltrele(p: Page, k: Locator, enAz = 1): Promise<string> {
  const huniler = k.locator('.dui-tf-huni:not([disabled])')
  const n = await huniler.count()
  for (let i = 0; i < n; i++) {
    const h = huniler.nth(i)
    const ad = ((await h.getAttribute('aria-label')) ?? '').replace(/ filtresi$/, '')
    await h.click()
    const d = p.getByRole('dialog', { name: `${ad} filtresi` })
    await expect(d).toBeVisible()
    const kutular = d.getByRole('checkbox')
    await expect.poll(async () => (await kutular.count()) > 0 || (await d.getByLabel('Koşul').count()) > 0).toBe(true)
    if (enAz > 1 && (await kutular.count()) >= 2) {
      const degerler = d.locator('label.dui-tf-deger')
      const m = await degerler.count()
      let toplam = 0
      for (let j = 0; j < m - 1 && toplam < enAz; j++) {
        await degerler.nth(j).getByRole('checkbox').check()
        toplam += Number((await degerler.nth(j).locator('.dui-tf-deger__sayi').innerText()).replace(/\D/g, '')) || 0
      }
      if (toplam >= enAz) {
        await d.getByRole('button', { name: /^Uygula/ }).click()
        await expect(d).toBeHidden()
        return ad
      }
    } else if ((await kutular.count()) >= 2) {
      await kutular.first().check()
      await d.getByRole('button', { name: /^Uygula/ }).click()
      await expect(d).toBeHidden()
      return ad
    }
    await p.keyboard.press('Escape')
    await expect(d).toBeHidden()
  }
  throw new Error('iki değerli filtrelenir sütun yok — tohum kör')
}

/** Excel masaüstünde "⋯" menüsünün öğesidir (Tur 56): öğe görünmüyorsa "⋯" menülerini sırayla açıp bulur. */
async function menudenTikla(p: Page, oge: Locator): Promise<void> {
  if (await oge.isVisible()) return oge.click()
  for (const t of await p.locator('button.dui-vmenu__trigger:visible').all()) {
    await t.click()
    if (await oge.waitFor({ timeout: 1_000 }).then(() => true, () => false)) return oge.click()
    await p.keyboard.press('Escape')
  }
  throw new Error('Excel: "⋯" menülerinde yok')
}

/** Hazır rapor Excel'inin "Rapor" sayfasındaki veri satırları (5. satır başlık; Toplam / Genel toplam hariç). */
function raporExcelSatiri(yol: string): number {
  const kod = [
    'import sys, openpyxl',
    'ws = openpyxl.load_workbook(sys.argv[1], read_only=True)["Rapor"]',
    'n = 0',
    'for i, r in enumerate(ws.iter_rows(values_only=True), start=1):',
    '    if i <= 5 or not any(v not in (None, "") for v in r): continue',
    '    if str(r[0]).startswith(("Toplam", "Genel toplam")): continue',
    '    n += 1',
    'print(n)',
  ].join('\n')
  return Number(execFileSync(process.env.E2E_PYTHON ?? 'python', ['-c', kod, yol]).toString().trim())
}

test('Hazır rapor: gruplu tablo hunisi → satır = sonuç satırı = Excel (tf ile)', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/app/raporlar/hazir/tedarikci-harcama')
  const tablo = page.getByRole('table', { name: 'Rapor tablosu' })
  await expect(tablo).toBeVisible({ timeout: 20_000 })
  const k = page.locator('.dui-tf', { has: tablo })
  const [n0, tum] = await ozetSayilari(k)
  expect(n0).toBe(tum)
  expect(tum, 'tohumda en az iki rapor satırı olmalı').toBeGreaterThanOrEqual(2)
  // Tur 61-H (DOGRULAMA-61B Ş3): ≥2 satır bırakan süzgeç — Toplam satırı karşılaştırması koşulsuz koşar
  await ilkDegerleFiltrele(page, k, 2)
  const [n, tum2] = await ozetSayilari(k)
  expect(tum2).toBe(tum)
  expect(n).toBeGreaterThan(1)
  expect(n).toBeLessThan(tum)
  await expect.poll(() => tablo.locator('tbody tr').count()).toBe(n)
  // U43 (karar 2026-10-07): süzülünce Toplam satırı SÜZÜLEN satırlardan; tümün genel toplamı gösterilmez
  await expect(page.getByTestId('rapor-genel-toplam')).toHaveCount(0)
  const bas = await tablo.locator('thead tr').last().locator('th').allInnerTexts()
  const j = bas.findIndex((b) => b.trim().startsWith('Tutar TL'))
  expect(j, 'Tutar TL sütunu').toBeGreaterThanOrEqual(0)
  const tl = (m: string) => Number(m.replace(/[^\d-]/g, ''))
  const gorunen = await tablo.locator('tbody tr').evaluateAll((trs, j) => trs.map((tr) => (tr as HTMLTableRowElement).cells[j]?.textContent ?? ''), j)
  const toplamSatiri = tablo.locator('tfoot tr.dui-gtable__total')
  await expect(toplamSatiri).toHaveCount(1)
  const toplam = tl(await toplamSatiri.locator('td').nth(j).innerText())
  expect(gorunen).toHaveLength(n)
  expect(Math.abs(toplam - gorunen.reduce((a, m) => a + tl(m), 0))).toBeLessThanOrEqual(n) // hücreler TL tam sayıya yuvarlı
  const excel = page.getByRole('link', { name: /^Excel/ }).or(page.getByRole('button', { name: /^Excel/ })).or(page.getByRole('menuitem', { name: /^Excel/ })).first()
  const [dl] = await Promise.all([page.waitForEvent('download', { timeout: 30_000 }), menudenTikla(page, excel)])
  const yol = join(process.env.E2E_GECICI ?? '.', 'indir', `z1-hazir-${Date.now()}-${dl.suggestedFilename()}`)
  await dl.saveAs(yol)
  expect(raporExcelSatiri(yol)).toBe(n)
})

// Bulgular › 'Bulgu üretmeyen kurallar' huni vakası silindi: tablo Tur 52a-D (Mesaj 40 K16) ile bilerek süzgeçsiz DataTable oldu (Tur 61-E3 KAPI).
