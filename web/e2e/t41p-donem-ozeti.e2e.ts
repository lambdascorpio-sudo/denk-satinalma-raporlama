import { expect, test, type Page } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { mkdirSync } from 'node:fs'
import { join } from 'node:path'

// Tur 41 P: "Dönem satınalma özeti" — kullanıcı raporu kendisi alır: geçen çeyrek (Q3) + evrak tipi PO001 + ilk 8 + bir
// hizmet grubu → tablo + Excel (Dayanak sayfasında parametreler) · kişi raporuna geçiş · telefon 390.
// Tohum UYDURMA (donem_tohum.py), test sonunda geri alınır (ortak e2e sayıları değişmez).
type Tohum = { hizmet_id?: number }
const db = () => join(process.env.E2E_GECICI ?? '.', 'db', 'procurement.db')
const tohum = (kip: 'ekle' | 'sil'): Tohum =>
  JSON.parse(execFileSync(process.env.E2E_PYTHON ?? 'python', [join(import.meta.dirname, 'donem_tohum.py'), db(), kip]).toString()) as Tohum

/** Excel → {satir: Rapor sayfasındaki veri satırı, dayanak: Dayanak sayfası anahtar→değer}. */
const OKU = [
  'import sys, json, openpyxl',
  'wb = openpyxl.load_workbook(sys.argv[1], read_only=True)',
  'n = 0',
  'for r in wb["Rapor"].iter_rows(min_row=6, values_only=True):',
  '    if r and r[0] == "Toplam": break',
  '    n += 1 if any(v not in (None, "") for v in r) else 0',
  'd = {str(r[0]): str(r[1]) for r in wb["Dayanak"].iter_rows(values_only=True) if r and r[0]}',
  'print(json.dumps({"satir": n, "dayanak": d}, ensure_ascii=False))',
].join('\n')

/** Excel masaüstünde "⋯" menüsünün öğesi, telefonda "Eylemler" alt sayfasındadır (Tur 56): görünür düğme yoksa açıp bulur. */
async function excelTikla(p: Page): Promise<void> {
  const dugme = p.getByRole('button', { name: /^Excel/ }).or(p.getByRole('menuitem', { name: /^Excel/ })).filter({ visible: true }).first()
  if (await dugme.isVisible()) return dugme.click()
  const acicilar = p.locator('button.dui-vmenu__trigger').or(p.getByRole('button', { name: 'Eylemler', exact: true }))
  for (const t of await acicilar.filter({ visible: true }).all()) {
    await t.click()
    if (await dugme.waitFor({ timeout: 1_000 }).then(() => true, () => false)) return dugme.click()
    await p.keyboard.press('Escape')
  }
  throw new Error('Excel: "⋯" menülerinde yok')
}

async function excel(p: Page): Promise<{ satir: number; dayanak: Record<string, string> }> {
  const [dl] = await Promise.all([p.waitForEvent('download', { timeout: 30_000 }), excelTikla(p)])
  const dizin = join(process.env.E2E_GECICI ?? '.', 'indir')
  mkdirSync(dizin, { recursive: true })
  const yol = join(dizin, `t41p-${Date.now()}-${dl.suggestedFilename()}`)
  await dl.saveAs(yol)
  return JSON.parse(execFileSync(process.env.E2E_PYTHON ?? 'python', ['-c', OKU, yol], { env: { ...process.env, PYTHONIOENCODING: 'utf-8' } }).toString('utf8'))
}

async function ekran(p: Page, ad: string) {
  const d = process.env.E2E_EKRAN_DIZINI
  if (d) await p.screenshot({ path: join(d, ad), fullPage: true })
}

/** Geçen çeyrek (tohum tarihleri bugüne göredir): bu yıl içindeyse "YYYY Qn" düğmesi, değilse "Geçen çeyrek". */
function gecenCeyrek() {
  const b = new Date()
  const q = Math.floor(b.getMonth() / 3)
  const yil = q === 0 ? b.getFullYear() - 1 : b.getFullYear()
  const n = q === 0 ? 4 : q
  const ay = (n - 1) * 3 + 1
  const son = [31, 30, 30, 31][n - 1]
  const iki = (x: number) => String(x).padStart(2, '0')
  return { dugme: q === 0 ? 'Geçen çeyrek' : `${yil} Q${n}`, bas: `${yil}-${iki(ay)}-01`, bit: `${yil}-${iki(ay + 2)}-${son}`, metin: `01.${iki(ay)}.${yil}–${son}.${iki(ay + 2)}.${yil}` }
}

let hizmetId = 0
test.beforeAll(() => {
  hizmetId = tohum('ekle').hizmet_id ?? 0
})
test.afterAll(() => {
  tohum('sil')
})

test('dönem özeti: çeyrek + PO001 + ilk 8 + hizmet grubu → tablo + Excel Dayanak parametreleri; kişi raporuna geçiş', async ({ page }) => {
  const c = gecenCeyrek()
  await page.goto('/app/raporlar/hazir/donem-ozeti')
  const serit = page.getByRole('group', { name: 'Rapor parametreleri' })
  await expect(serit).toBeVisible()
  // 1) dönem: hızlı çeyrek
  await serit.getByRole('button', { name: c.dugme, exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`bas=${c.bas}&bit=${c.bit}`))
  // 2) evrak tipi: seçenekler veriden (PO001 + PO002)
  await serit.getByRole('button', { name: /^Evrak tipi: tümü/ }).click()
  const evrak = page.getByTestId('donem-evrak')
  await expect(evrak.getByRole('checkbox', { name: /PO002/ })).toBeVisible()
  await evrak.getByRole('checkbox', { name: /PO001/ }).check()
  await evrak.getByTestId('donem-evrak-uygula').click()
  await expect(page).toHaveURL(/f=evrak_tipi%3APO001/)
  await page.keyboard.press('Escape')
  // 3) ilk N: varsayılan 8
  await expect(serit.getByLabel('İlk N ürün')).toHaveValue('8')
  // 4) hizmet grubu: aramayla
  await serit.getByRole('button', { name: /^Hizmet sayılacak ürün grupları: seçilmedi/ }).click()
  const hz = page.getByTestId('donem-hizmet')
  await hz.getByLabel('Ürün grubu ara').fill('e2e hizmet')
  await expect(hz.getByRole('checkbox', { name: /E2E Bakim/ })).toBeVisible()   // alt grup üst yoluyla bulunur
  await hz.getByRole('checkbox', { name: /^E2E Hizmet/ }).check()
  await hz.getByTestId('donem-hizmet-uygula').click()
  await expect(page).toHaveURL(new RegExp(`hizmet=${hizmetId}`))
  await page.keyboard.press('Escape')
  // tablo + dayanak parametreleri
  const tablo = page.getByRole('table', { name: 'Rapor tablosu' })
  await expect(tablo).toBeVisible()
  const satir = await tablo.locator('tbody tr').count()
  expect(satir).toBeGreaterThan(0)
  expect(satir).toBeLessThanOrEqual(8)
  await expect(page.getByTestId('rapor-parametreler')).toHaveText(
    `Parametreler · Dönem: ${c.metin} · Evrak tipi: PO001 · İlk N ürün: 8 · Sıralama: En çok harcanan · Hizmet sayılacak ürün grupları: E2E Hizmet (alt grupları dahil) · Teklif evrakı: PO001 (Ayarlar)`,
  )
  await ekran(page, 't41p-donem-ozeti-1440.png')
  // Excel: satır sayısı = ekran; Dayanak'ta parametreler
  const x = await excel(page)
  expect(x.satir).toBe(satir)
  expect(x.dayanak['Parametre · Dönem']).toBe(c.metin)
  expect(x.dayanak['Parametre · Evrak tipi']).toBe('PO001')
  expect(x.dayanak['Parametre · İlk N ürün']).toBe('8')
  expect(x.dayanak['Parametre · Hizmet sayılacak ürün grupları']).toBe('E2E Hizmet (alt grupları dahil)')
  // kişi raporu aynı dönem + evrak tipiyle
  await serit.getByTestId('donem-kardes').click()
  await expect(page).toHaveURL(new RegExp(`/raporlar/hazir/donem-ozeti-kisi\\?bas=${c.bas}&bit=${c.bit}&f=evrak_tipi%3APO001`))
  await expect(page.getByTestId('rapor-parametreler')).toHaveText(`Parametreler · Dönem: ${c.metin} · Evrak tipi: PO001`)
  // e2e tohumunda satınalmacı sütunu yüklü değil: rapor dürüstçe kilitli ("Şu sütunu yükle"), uydurma tablo yok
  await expect(page.getByTestId('rapor-cevap')).toHaveText('Şu sütunu yükle: Satınalmacı')
  await expect(page.getByRole('table', { name: 'Rapor tablosu' })).toHaveCount(0)
})

test.describe('telefon', () => {
  test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  test('390: paylaşılan bağlantı aynı raporu açar; şerit taşmaz; Excel Dayanak parametreli', async ({ page }) => {
    const c = gecenCeyrek()
    await page.goto(`/app/raporlar/hazir/donem-ozeti?bas=${c.bas}&bit=${c.bit}&f=evrak_tipi:PO001&hizmet=${hizmetId}`)
    const serit = page.getByRole('group', { name: 'Rapor parametreleri' })
    await expect(serit).toBeVisible()
    await expect(serit.getByRole('button', { name: c.dugme, exact: true })).toHaveAttribute('aria-pressed', 'true')
    await expect(page.getByTestId('rapor-parametreler')).toContainText('Hizmet sayılacak ürün grupları: E2E Hizmet')
    const tasma = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
    expect(tasma).toBeLessThanOrEqual(0)
    await ekran(page, 't41p-donem-ozeti-390.png')
    const x = await excel(page)
    expect(x.dayanak['Parametre · Hizmet sayılacak ürün grupları']).toBe('E2E Hizmet (alt grupları dahil)')
    expect(x.satir).toBeGreaterThan(0)
  })
})
