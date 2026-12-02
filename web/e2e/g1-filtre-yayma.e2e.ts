import { expect, test, type Page } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { join } from 'node:path'
import { satirlar, yatayTasma } from './yardimci'

/**
 * Filtre yayma G1 — sunucu sayfalı listeler GERÇEK sunucuyla: Tedarikçiler, Ürünler, Teklifler › Grup, Teklifler ›
 * Tasarruf. Her sayfada en az bir filtre → tablodaki satır sayısı = "Bu tablo" sonuç satırı = Excel veri satırı.
 * Tasarruf için tohum (UYDURMA, satır içi): ortak e2e kalemlerinden E2E Urun 01–03'e teklif talep no'su yazılır
 * (teklif bağı → tasarruf satırı), test sonunda yalnız yazılan kalemler geri alınır; ortak tohum değişmez.
 */
const PY = process.env.E2E_PYTHON ?? 'python'
const SAY = join(import.meta.dirname, 'm30c_tohum.py') // `<xlsx> say`: Dayanak/Filtre dışındaki ilk sayfanın satırı
const db = () => join(process.env.E2E_GECICI ?? '.', 'db', 'procurement.db')
const KOK = join(import.meta.dirname, '..', '..')
const TOHUM = `
import json, sqlite3, sys
sys.path.insert(0, sys.argv[3])
from app.services.kimlik import numara_anahtari
c = sqlite3.connect(sys.argv[1])
if sys.argv[2] == 'ekle':
    ids = []
    for u in (1, 2, 3):
        no = 'E2E-TLP-%03d' % u
        for (i,) in c.execute("SELECT oi.id FROM order_items oi JOIN products p ON p.id = oi.product_id "
                              "WHERE p.name = ? AND oi.internal_req_no IS NULL", ('E2E Urun %02d' % u,)).fetchall():
            c.execute("UPDATE order_items SET internal_req_no = ?, internal_req_key = ? WHERE id = ?", (no, numara_anahtari(no), i))
            ids.append(i)
    # Tur 42: birimi boş kalem teklifle kıyaslanmaz (TEK birim kuralı) → kalem ve teklif aynı birimle (yalnız boşsa)
    c.executemany("UPDATE order_items SET unit = 'AD' WHERE id = ? AND unit IS NULL", [(i,) for i in ids])
    c.execute("UPDATE quotes SET unit = 'AD' WHERE unit IS NULL AND internal_req_key IN (?, ?, ?)",
              tuple(numara_anahtari('E2E-TLP-%03d' % u) for u in (1, 2, 3)))
    print(json.dumps(ids))
else:
    ids = json.loads(sys.argv[4])
    c.executemany("UPDATE order_items SET internal_req_no = NULL, internal_req_key = NULL, unit = NULL WHERE id = ? AND unit = 'AD'", [(i,) for i in ids])
    c.executemany("UPDATE order_items SET internal_req_no = NULL, internal_req_key = NULL WHERE id = ?", [(i,) for i in ids])
    c.execute("UPDATE quotes SET unit = NULL WHERE unit = 'AD' AND internal_req_key IN (?, ?, ?)",
              tuple(numara_anahtari('E2E-TLP-%03d' % u) for u in (1, 2, 3)))
    print(json.dumps(ids))
c.commit()
`
let yazilan = '[]'

test.describe.configure({ mode: 'serial' })
test.beforeAll(() => {
  yazilan = execFileSync(PY, ['-c', TOHUM, db(), 'ekle', KOK]).toString().trim()
  expect(JSON.parse(yazilan).length).toBeGreaterThan(0)
})
test.afterAll(() => {
  execFileSync(PY, ['-c', TOHUM, db(), 'sil', KOK, yazilan])
})

const serit = (p: Page) => p.getByRole('region', { name: 'Bu tablo' })
/** Tur 39: liste sayfasında tablo denetimleri araç satırında ("Tablo araçları"); küçük/istemci tabloda şeritte */
const araclar = (p: Page) => p.getByRole('group', { name: 'Tablo araçları' }).or(serit(p))
const ozet = (p: Page) => serit(p).getByTestId('tablo-ozet')
async function ozetSayilari(p: Page): Promise<[number, number]> {
  await expect(ozet(p)).not.toHaveAttribute('aria-busy', 'true')
  const m = /([\d.]+)\s*\/\s*([\d.]+)\s*satır/.exec((await ozet(p).textContent()) ?? '')
  expect(m, 'sonuç satırı okunamadı').not.toBeNull()
  return [Number(m![1]!.replace(/\./g, '')), Number(m![2]!.replace(/\./g, ''))]
}
/** Excel masaüstünde "⋯" menüsünün öğesidir (Tur 56): öğe görünmüyorsa "⋯" menülerini sırayla açıp bulur. */
async function menudenTikla(p: Page, testId: string): Promise<void> {
  const oge = p.getByTestId(testId)
  if (await oge.isVisible()) return oge.click()
  for (const t of await p.locator('button.dui-vmenu__trigger').filter({ visible: true }).all()) {
    await t.click()
    if (await oge.waitFor({ timeout: 1_000 }).then(() => true, () => false)) return oge.click()
    await p.keyboard.press('Escape')
  }
  throw new Error(`${testId}: "⋯" menülerinde yok`)
}
async function excelSay(p: Page, testId: string, ad: string): Promise<number> {
  const [dl] = await Promise.all([p.waitForEvent('download', { timeout: 30_000 }), menudenTikla(p, testId)])
  const yol = join(process.env.E2E_GECICI ?? '.', 'indir', `${ad}-${Date.now()}-${dl.suggestedFilename()}`)
  await dl.saveAs(yol)
  return Number(execFileSync(PY, [SAY, yol, 'say']).toString().trim())
}
async function alanAc(p: Page, ad: string) {
  await araclar(p).getByRole('button', { name: 'Filtre ekle' }).click()
  const alan = p.getByRole('dialog', { name: 'Filtre ekle' })
  await alan.getByLabel('Alan ara').fill(ad)
  await alan.getByRole('button', { name: new RegExp(`^${ad}`) }).first().click()
  return p.getByRole('dialog', { name: `${ad} filtresi` })
}
async function listedenSec(d: ReturnType<Page['getByRole']>, degerler: string[]) {
  for (const v of degerler) await d.getByRole('checkbox', { name: new RegExp(`^${v}`) }).check()
  await d.getByRole('button', { name: /^Uygula/ }).click()
  await expect(d).toBeHidden()
}
/** Filtre → n; tablo satırı = n (sanal liste: az satırda hepsi çizilir) = Excel satırı; toplam satır değişmez. */
async function filtreKaniti(p: Page, o: { yol: string; alan: string; degerler: string[]; excel: string; ad: string }) {
  await p.setViewportSize({ width: 1280, height: 900 })
  await p.goto(o.yol)
  await expect(araclar(p).getByRole('button', { name: 'Filtre ekle' })).toBeVisible()
  // filtre yokken sonuç satırı yalnız şeritli (istemci) tabloda; araç satırlı sayfada filtreyle açılır
  const tum = (await serit(p).count()) > 0 ? (await ozetSayilari(p))[1] : null
  if (tum !== null) expect(tum).toBeGreaterThan(o.degerler.length - 1)
  await listedenSec(await alanAc(p, o.alan), o.degerler)
  await expect(serit(p).getByRole('listitem')).toHaveCount(1)
  const [n, tum2] = await ozetSayilari(p)
  if (tum !== null) expect(tum2).toBe(tum)
  expect(tum2).toBeGreaterThan(o.degerler.length - 1)
  expect(n).toBeGreaterThan(0)
  expect(n).toBeLessThanOrEqual(tum2)
  await expect.poll(() => satirlar(p).count()).toBe(n)
  expect(await excelSay(p, o.excel, o.ad)).toBe(n)
  return n
}

test('Tedarikçiler: tedarikçi listeden → satır = sonuç satırı = Excel', async ({ page }) => {
  const n = await filtreKaniti(page, { yol: '/app/tedarikciler', alan: 'Tedarikçi', degerler: ['E2E Tedarikci 01', 'E2E Tedarikci 02'], excel: 'tedarikci-excel', ad: 'g1-ted' })
  expect(n).toBe(2)
  // varsayılan görünüm sayfanın zengin sütunlarını taşır (karne, eğilim) — katalog kipi eski tabloyu silmez
  await expect(page.getByRole('columnheader', { name: /Karne/ })).toBeVisible()
  expect(new URL(page.url()).searchParams.getAll('tf')).toHaveLength(1)
})

test('Ürünler: ürün adı listeden → satır = sonuç satırı = Excel', async ({ page }) => {
  const n = await filtreKaniti(page, { yol: '/app/urunler', alan: 'Ürün adı', degerler: ['E2E Urun 01', 'E2E Urun 02'], excel: 'urun-excel', ad: 'g1-urun' })
  expect(n).toBe(2)
})

test('Teklifler › Grup: malzeme adı listeden → satır = sonuç satırı = Excel', async ({ page }) => {
  const n = await filtreKaniti(page, { yol: '/app/teklifler', alan: 'Malzeme adı', degerler: ['E2E Urun 01', 'E2E Urun 02'], excel: 'teklif-excel', ad: 'g1-teklif' })
  expect(n).toBe(2)
})

test('Teklifler › Tasarruf: ürün adı listeden → satır = sonuç satırı = Excel; sekme değişince filtre temizlenir', async ({ page }) => {
  const n = await filtreKaniti(page, { yol: '/app/teklifler?sekme=tasarruf', alan: 'Ürün adı', degerler: ['E2E Urun 01'], excel: 'tasarruf-excel', ad: 'g1-tasarruf' })
  expect(n).toBeGreaterThan(0)
  await page.getByRole('tab', { name: /Grup karşılaştırma/ }).click()
  await expect.poll(() => new URL(page.url()).searchParams.getAll('tf')).toEqual([])
})

test('390: üç listede filtre telefonda taşmadan açılır ("Filtre N")', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  for (const yol of ['/app/tedarikciler?tf=name:icerir:tedarikci', '/app/teklifler?tf=product_name:icerir:urun', '/app/teklifler?sekme=tasarruf&tf=product_name:icerir:urun']) {
    await page.goto(yol)
    await expect(page.getByTestId('tablo-ozet').first()).toBeVisible()
    await expect(page.getByRole('button', { name: /Filtre 1/ }).first()).toBeVisible()
    await expect.poll(() => yatayTasma(page)).toBeLessThanOrEqual(0)
  }
})
