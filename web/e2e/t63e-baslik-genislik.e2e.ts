import { expect, test, type Page } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { mkdirSync } from 'node:fs'
import { join } from 'node:path'
import { menuOgesi } from './yardimci'

// Tur 63-E (karar 2026-10-18: "raporda sütun başlıkları o kadar geniş ki PDF Excel hepsi çok kötü… kısa başlık, üzerine
// gelince info… hücre açıklamaları da kısa"). Kayıtlı rapor önizlemesinde KALICI ölçüm:
//  - başlık metni ≤ 15 karakter ve sütunun en geniş verisinden belirgin geniş değil (taban 120 px ≈ 15 karakter)
//  - ölçü hücresi ≤ 24 karakter; değer yoksa YALNIZ "veri yok", neden ipucunda (title) + kodu data-neden'de
//  - (i) bilgi düğmesi tam adı gösterir; baskıda (PDF) sayfa altı kısaltma listesi görünür
//  - Excel: başlık kısa, ayrı "Açıklamalar" sayfası
const KISA_EN_COK = 15
const HUCRE_EN_COK = 24
const TABAN_PX = 120
const TANIM = {
  taban: 'urun',
  olculer: ['harcama', 'miktar', 'ort_birim_fiyat', 'tedarikci_sayisi', 'teslim_suresi'],
  gruplar: [],
  suzgec: { yil: null, f: [] },
}

async function raporAc(page: Page): Promise<number> {
  const r = await page.request.post('/api/raporlar', { data: { name: `T63E başlık ${Date.now()}`, tanim: TANIM } })
  expect(r.status(), await r.text()).toBe(200)
  const id = Number(((await r.json()) as { id: number }).id)
  await page.goto(`/app/raporlar/${id}?gorunum=gelismis`)
  await expect(page.getByRole('table', { name: 'Rapor tablosu' })).toBeVisible({ timeout: 30_000 })
  return id
}

test('kayıtlı rapor önizleme: başlık kısa ve verisinden geniş değil; hücre kısa, neden ipucunda', async ({ page }) => {
  await raporAc(page)
  const olcum = await page.getByRole('table', { name: 'Rapor tablosu' }).evaluate((t: HTMLTableElement) => {
    const genislik = (el: Element) => {
      const r = document.createRange()
      r.selectNodeContents(el)
      return r.getBoundingClientRect().width
    }
    const basSatiri = t.querySelector('thead tr.dui-gtable__headrow') as HTMLTableRowElement
    const ths = [...basSatiri.cells]
    const veri = [...t.querySelectorAll('tbody tr')].filter((tr) => !tr.classList.contains('dui-gtable__repeat')) as HTMLTableRowElement[]
    return ths.map((th, i) => {
      const metinEl = th.querySelector('.dui-gtable__headtext') ?? th
      const metin = (metinEl.textContent ?? '').replace(/↓/g, '').trim()
      const hucreler = veri.map((tr) => tr.cells[i]).filter((c): c is HTMLTableCellElement => !!c && c.colSpan === 1)
      return {
        metin,
        tam: th.getAttribute('title'),
        basW: genislik(metinEl),
        veriW: Math.max(0, ...hucreler.map(genislik)),
        hucre: hucreler.map((c) => ({ m: (c.textContent ?? '').trim(), neden: c.querySelector('[data-neden]')?.getAttribute('data-neden') ?? null, ipucu: c.querySelector('[data-neden]')?.getAttribute('title') ?? null })),
        sayi: th.classList.contains('dui-gtable__end'),
      }
    })
  })
  expect(olcum.length).toBeGreaterThan(3)
  const hatalar: string[] = []
  for (const s of olcum) {
    if (s.metin.length > KISA_EN_COK) hatalar.push(`başlık uzun: "${s.metin}" (${s.metin.length})`)
    if (s.basW > Math.max(s.veriW + 24, TABAN_PX)) hatalar.push(`başlık verisinden geniş: "${s.metin}" ${Math.round(s.basW)} px > veri ${Math.round(s.veriW)} px`)
    if (!s.sayi) continue
    for (const h of s.hucre) {
      if (h.m.length > HUCRE_EN_COK) hatalar.push(`hücre uzun: "${s.metin}" → "${h.m}"`)
      if (h.neden !== null && (h.m !== 'veri yok' || !h.ipucu)) hatalar.push(`neden hücrede/ipucusuz: "${s.metin}" → "${h.m}"`)
    }
  }
  expect(hatalar).toEqual([])
  // uzun ad ipucunda: en az bir ölçü başlığı tam adını taşır (ör. Ort. fiyat → Ortalama birim fiyat — …)
  expect(olcum.some((s) => (s.tam ?? '').startsWith('Ortalama birim fiyat'))).toBe(true)
})

test('(i) bilgi tam adı gösterir; baskıda kısaltma listesi; Excel Açıklamalar sayfası', async ({ page }) => {
  await raporAc(page)
  const tablo = page.getByRole('table', { name: 'Rapor tablosu' })
  const bilgi = tablo.getByRole('button', { name: 'Ort. fiyat: tanım' })
  await bilgi.focus()
  await expect(page.locator('.dui-bilgi__panel')).toContainText('Ortalama birim fiyat')
  await page.keyboard.press('Escape')
  await page.emulateMedia({ media: 'print' })
  await expect(page.getByTestId('baski-kisaltmalar')).toBeVisible()
  await expect(page.getByTestId('baski-kisaltmalar')).toContainText('Ort. fiyat: Ortalama birim fiyat')
  await page.emulateMedia({ media: 'screen' })
  const [dl] = await Promise.all([page.waitForEvent('download', { timeout: 30_000 }), (await menuOgesi(page, '[data-eylem=excel]')).click()])
  const dizin = join(process.env.E2E_GECICI ?? '.', 'indir')
  mkdirSync(dizin, { recursive: true })
  const yol = join(dizin, `t63e-${Date.now()}.xlsx`)
  await dl.saveAs(yol)
  const kod = [
    'import sys, openpyxl',
    'wb = openpyxl.load_workbook(sys.argv[1])',
    'bas = [c.value for c in next(wb["Rapor"].iter_rows(max_row=1))]',
    'ac = [r[0] for r in wb["Açıklamalar"].iter_rows(min_row=2, values_only=True)]',
    'print(max(len(str(b)) for b in bas if b), "Ort. fiyat" in bas, "Ort. fiyat" in ac)',
  ].join('\n')
  const [enUzun, baslikta, aciklamada] = execFileSync(process.env.E2E_PYTHON ?? 'python', ['-c', kod, yol]).toString().trim().split(' ')
  expect(baslikta).toBe('True')
  expect(aciklamada).toBe('True')
  // Tur 63-G: T63-E EK-2'den beri yardımcı sütunlar da ("Kayıt sayısı", "Birim") ≤ 15 — gevşek sınır kalktı
  expect(Number(enUzun)).toBeLessThanOrEqual(KISA_EN_COK)
})
