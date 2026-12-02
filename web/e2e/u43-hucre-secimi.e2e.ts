import { expect, test, type Locator, type Page } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { mkdirSync } from 'node:fs'
import { join } from 'node:path'
import { ac, cekmece, satiraTikla, satirlar, secimCubugu, seciliSayisi } from './yardimci'

// U43 (karar 2026-10-07): (1) hazır rapor tablosunun altında Toplam — Excel'in formüllü Toplam'ı ile aynı sütun ve
// aynı sayı; (2) tüm tablolarda hücre seçimi: sürükle-seç → şerit toplamı, Ctrl+C → TSV panoya, tek tık çekmece açar.

/** Ekrandaki Türkçe sayı ("12.345 TL", "12.345 TRY", "1.234,5") → sayı; sayı değilse null. */
function sayi(m: string): { n: number; birim: string } | null {
  const x = /^(-?[\d.]+(?:,\d+)?)\s*([A-Z]{2,3})?$/.exec(m.replace(/\s+/g, ' ').trim())
  return x ? { n: Number(x[1]!.replace(/\./g, '').replace(',', '.')), birim: x[2] ?? '' } : null
}

/** Excel "Rapor" sayfası: başlık 5. satır; veri "Toplam"a kadar. Verilen başlıklı sütunun SUM'ı ve Toplam hücresi. */
const EXCEL = [
  'import sys, json, openpyxl',
  'ws = openpyxl.load_workbook(sys.argv[1]).worksheets[0]',
  'bas = [c.value for c in ws[5]]',
  'out = {}',
  'for ad in sys.argv[2:]:',
  '    j = bas.index(ad)',
  '    t, top = 0, None',
  '    for r in ws.iter_rows(min_row=6, values_only=True):',
  '        if r[0] == "Toplam":',
  '            top = r[j]; break',
  '        if isinstance(r[j], (int, float)): t += r[j]',
  '    out[ad] = {"toplam": t, "hucre": top}',
  'print(json.dumps(out))',
].join('\n')

/** Excel masaüstünde "⋯" menüsünün öğesidir (Tur 56): görünür düğme yoksa "⋯" menülerini sırayla açıp bulur. */
async function excelTikla(p: Page): Promise<void> {
  const dugme = p.getByRole('button', { name: /^Excel/ }).or(p.getByRole('menuitem', { name: /^Excel/ })).filter({ visible: true }).first()
  if (await dugme.isVisible()) return dugme.click()
  for (const t of await p.locator('button.dui-vmenu__trigger').filter({ visible: true }).all()) {
    await t.click()
    if (await dugme.waitFor({ timeout: 1_000 }).then(() => true, () => false)) return dugme.click()
    await p.keyboard.press('Escape')
  }
  throw new Error('Excel: "⋯" menülerinde yok')
}

async function excel(p: Page, basliklar: string[]): Promise<Record<string, { toplam: number; hucre: unknown }>> {
  const [dl] = await Promise.all([p.waitForEvent('download', { timeout: 30_000 }), excelTikla(p)])
  const dizin = join(process.env.E2E_GECICI ?? '.', 'indir')
  mkdirSync(dizin, { recursive: true })
  const yol = join(dizin, `u43-${Date.now()}-${dl.suggestedFilename()}`)
  await dl.saveAs(yol)
  return JSON.parse(execFileSync(process.env.E2E_PYTHON ?? 'python', ['-c', EXCEL, yol, ...basliklar]).toString()) as Record<string, { toplam: number; hucre: unknown }>
}

async function surukle(p: Page, a: Locator, b: Locator) {
  await a.scrollIntoViewIfNeeded()
  const ka = (await a.boundingBox())!
  const kb = (await b.boundingBox())!
  await p.mouse.move(ka.x + ka.width / 2, ka.y + ka.height / 2)
  await p.mouse.down()
  await p.mouse.move(kb.x + kb.width / 2, kb.y + kb.height / 2, { steps: 6 })
  await p.mouse.up()
}

test('hazır rapor: Toplam satırı = Excel toplamı (toplanır sütun); yüzde toplanmaz', async ({ page }) => {
  await page.goto('/app/raporlar/hazir/tedarikci-harcama')
  const tablo = page.getByRole('table', { name: 'Rapor tablosu' })
  await expect(tablo).toBeVisible()
  const bas = await tablo.locator('thead tr').last().locator('th').allInnerTexts()
  const i = (ad: string) => bas.findIndex((b) => b.trim().startsWith(ad))
  const toplam = tablo.locator('tfoot tr.dui-gtable__total td')
  await expect(toplam.first()).toHaveText('Toplam')
  // başlık kısa ("Tutar TL", karar 2026-10-08 sütun başlığı kuralı) — ekranda ve Excel'de aynı
  expect(i('Tutar TL'), 'Tutar TL sütunu').toBeGreaterThanOrEqual(0)
  const tutar = sayi(await toplam.nth(i('Tutar TL')).innerText())
  const siparis = sayi(await toplam.nth(i('Sipariş')).innerText())
  expect(tutar).not.toBeNull()
  expect(siparis).not.toBeNull()
  await expect(toplam.nth(i('Pay %'))).toHaveText('—')
  const x = await excel(page, ['Tutar TL', 'Sipariş', 'Pay %'])
  expect(String(x['Tutar TL']!.hucre)).toMatch(/^=SUM\(/)
  expect(tutar!.n).toBe(Math.round(x['Tutar TL']!.toplam))
  expect(String(x['Sipariş']!.hucre)).toMatch(/^=SUM\(/)
  expect(siparis!.n).toBe(x['Sipariş']!.toplam)
  expect(x['Pay %']!.hucre).toBeNull()
})

test('Siparişler: sürükle-seç → şerit toplamı, Ctrl+C TSV panoya, satıra tek tık çekmece açar', async ({ page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write'])
  await ac(page, '/app/siparisler', 3)
  const bas = await page.locator('[role=grid] [role=columnheader]').allInnerTexts()
  const ci = bas.findIndex((b) => b.includes('Kalem sayısı'))
  expect(ci).toBeGreaterThan(-1)
  const hucre = (r: number) => satirlar(page).nth(r).locator('[role=gridcell]').nth(ci)
  await surukle(page, hucre(0), hucre(2))
  const serit = page.getByTestId('hucre-seridi')
  await expect(serit).toContainText('Seçili 3 hücre')
  await expect(page.locator('[role=grid] [data-hucre-secili][aria-selected=true]')).toHaveCount(3)
  await expect(cekmece(page)).toHaveCount(0) // sürükleme çekmece açmadı
  // beklenen toplam: ekrandaki üç hücrenin metninden (aynı para birimi ise toplam, değilse "karışık")
  const degerler = (await Promise.all([0, 1, 2].map((r) => hucre(r).innerText()))).map(sayi).filter((v) => v !== null)
  const birimler = new Set(degerler.map((v) => v!.birim))
  if (birimler.size === 1 && degerler.length) {
    const t = degerler.reduce((a, v) => a + v!.n, 0)
    await expect(serit).toContainText(`Toplam ${t.toLocaleString('tr-TR')}`)
    await expect(serit).toContainText(`Sayı ${degerler.length}`)
  } else if (degerler.length) await expect(serit).toContainText('para birimi karışık')

  await page.keyboard.press('Control+C')
  const pano = await page.evaluate(() => navigator.clipboard.readText())
  const satir = pano.split('\n')
  expect(satir).toHaveLength(3)
  for (const s of satir) expect(s).toMatch(/^(-?\d+(,\d+)?)?$/) // ham sayı: binlik noktası, para simgesi yok

  await page.keyboard.press('Escape')
  await expect(serit).toHaveCount(0)
  await satiraTikla(page, 0)
  await expect(cekmece(page)).toBeVisible()
})

// ─── Tur 43 W43 (DENETIM kararları 1, 3) ──────────────────────────────────────────────────────────────────────────
test('W43 seçim kutulu tablo (Ürünler): Ctrl/Shift+tık SATIR seçer (toplu işlem); sürükle hücre seçer, satır seçimi kalır', async ({ page }) => {
  await ac(page, '/app/urunler', 3)
  await satiraTikla(page, 0, ['Control'])
  await expect.poll(() => seciliSayisi(page)).toBe(1)
  await satiraTikla(page, 2, ['Shift'])
  await expect.poll(() => seciliSayisi(page)).toBe(3)
  await expect(secimCubugu(page)).toBeVisible()
  await expect(page.locator('[role=grid] [data-hucre-secili]')).toHaveCount(0)
  await expect(page.getByTestId('hucre-seridi')).toHaveCount(0)
  await expect(cekmece(page)).toHaveCount(0)
  // hücre seçimi sürükleyerek — satır seçimi değişmez
  const hucre = (r: number) => satirlar(page).nth(r).locator('[role=gridcell]').nth(3)
  await surukle(page, hucre(0), hucre(1))
  await expect(page.getByTestId('hucre-seridi')).toContainText('Seçili 2 hücre')
  expect(await seciliSayisi(page)).toBe(3)
  await expect(cekmece(page)).toHaveCount(0)
})

test('W43 tablo içi bağlantıda Ctrl+tık hücre seçmez, bağlantının kendi işi çalışır (hazır rapor)', async ({ page }) => {
  await page.goto('/app/raporlar/hazir/tedarikci-harcama')
  const tablo = page.getByRole('table', { name: 'Rapor tablosu' })
  await expect(tablo).toBeVisible()
  const bag = tablo.locator('tbody .dui-entity').first()
  await expect(bag).toBeVisible()
  await bag.click({ modifiers: ['Control'] })
  await expect(cekmece(page)).toBeVisible()
  await expect(tablo.locator('[data-hucre-secili]')).toHaveCount(0)
  await expect(page.getByTestId('hucre-seridi')).toHaveCount(0)
})

test('W43 Ürünler "Teklif alma oranı %": tek sütun, değer sunucunun teklif_alma_orani (0–100) alanından', async ({ page }) => {
  const [yanit] = await Promise.all([
    page.waitForResponse((r) => new URL(r.url()).pathname === '/api/products/' && r.request().method() === 'GET' && r.status() === 200),
    ac(page, '/app/urunler', 1),
  ])
  const govde = (await yanit.json()) as { data: Record<string, unknown>[] }
  expect(govde.data.length).toBeGreaterThan(0)
  for (const r of govde.data) {
    expect(r).toHaveProperty('teklif_alma_orani') // sunucu adı (app/routers/products.py) — eski web adı yok
    expect(r).not.toHaveProperty('teklif_orani')
    const v = r.teklif_alma_orani
    if (v !== null) expect(typeof v === 'number' && v >= 0 && v <= 100).toBe(true)
  }
  const bas = await page.locator('[role=grid] [role=columnheader]').allInnerTexts()
  expect(bas.filter((b) => /Teklif alma/.test(b))).toHaveLength(1)
  const ci = bas.findIndex((b) => b.includes('Teklif alma'))
  expect(ci).toBeGreaterThan(-1)
  const n = Math.min(5, govde.data.length, await satirlar(page).count())
  let dolu = 0
  for (let i = 0; i < n; i++) {
    const r = govde.data[i]!
    const satir = satirlar(page).filter({ hasText: String(r.name) }).first()
    const metin = (await satir.locator('[role=gridcell]').nth(ci).innerText()).trim()
    if (r.teklif_alma_orani === null) expect(metin).toBe('veri yok')
    else {
      dolu++
      const x = /^%(\d+(?:,\d+)?)/.exec(metin)
      expect(x).not.toBeNull()
      expect(Math.abs(Number(x![1]!.replace(',', '.')) - (r.teklif_alma_orani as number))).toBeLessThan(0.051)
    }
  }
  console.log(`W43 teklif sütunu: ${n} satır karşılaştırıldı, ${dolu} dolu`)
})
