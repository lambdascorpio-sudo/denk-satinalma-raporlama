import { expect, test, type Page } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { mkdirSync } from 'node:fs'
import { join } from 'node:path'

/**
 * m29b/m29c (Mesaj 29 · m29-siparis-nakliye, m29-nakliye-analizi, m29-ayarlar): sipariş çekmecesi › Nakliye satırı,
 * Analizler › Nakliye (malın yüzdesi TEK tanım: Toplam = satırlar, 390'da dar kart), Ayarlar › Nakliye ve ticari
 * şartlar. Tohum UYDURMA (kendi firması, Tur 62-D): kendi mal + nakliye kalemli bir sipariş + aynı tedarikçiye olası (± 3 gün) ve
 * bağlanamayan (pencere dışı) yalnız-nakliye siparişleri; kural doğrudan ayara yazılır. Test sonunda geri alınır.
 * E2E_EKRAN verilirse 1280 / 390 · açık / koyu ekran görüntüsü yazılır.
 */
const db = () => join(process.env.E2E_GECICI ?? '.', 'db', 'procurement.db')
const py = (args: string[]) => execFileSync(process.env.E2E_PYTHON ?? 'python', args).toString()
const TOHUM = `
import json, sqlite3, sys
c = sqlite3.connect(sys.argv[1])
c.row_factory = sqlite3.Row
# Tur 62-D: tohum KENDİ firmasında, kendi mal kalemli kendi siparişiyle — ortak tohum firması Z01'e ve onun siparişlerine
# satır eklenmez (eski hâli ortak siparişe nakliye kalemi ekliyordu: paralel koşan disa-aktarma Harcama "Ürünler"
# ekran 12 / Excel 13). Tedarikçi ortak tohumdan (yalnız okunur).
o = c.execute("SELECT po.supplier_id, po.donem_tarihi FROM purchase_orders po WHERE po.order_no = 'E2E-SIP-0001'").fetchone()
f = c.execute("INSERT INTO companies(code, name) VALUES ('E2ENAK', 'E2E Firma Nakliye')").lastrowid
mal = c.execute("INSERT INTO products(code, name) VALUES ('E2E-NAK-MAL-01', 'E2E Nakliye Mal')").lastrowid
p = c.execute("INSERT INTO products(code, name) VALUES ('E2E-NAK-HZM-403', 'E2E Nakliye Gideri')").lastrowid
ana = c.execute("INSERT INTO purchase_orders(order_no, company_id, supplier_id, approval_date, currency, exchange_rate) "
                "VALUES ('E2E-NAK-ANA', ?, ?, ?, 'TRY', 1.0)", (f, o["supplier_id"], o["donem_tarihi"])).lastrowid
c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax) VALUES (?, ?, 4, 250, 1000)", (ana, mal))
c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax) VALUES (?, ?, 1, 250, 250)", (ana, p))
for no, gun, tutar in (("E2E-NAK-OLASI", 3, 120), ("E2E-NAK-UZAK", 3000, 90)):
    c.execute("INSERT INTO purchase_orders(order_no, company_id, supplier_id, approval_date, currency, exchange_rate) "
              "VALUES (?, ?, ?, date(?, ?), 'TRY', 1.0)", (no, f, o["supplier_id"], o["donem_tarihi"], f"+{gun} day"))
    n = c.execute("SELECT id FROM purchase_orders WHERE order_no = ?", (no,)).fetchone()[0]
    c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax) VALUES (?, ?, 1, ?, ?)", (n, p, tutar, tutar))
c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES ('nakliye_kalem_kurali', ?)", (json.dumps([{"tur": "kod", "deger": "*-HZM-403"}]),))
c.commit()
print(json.dumps({"order_id": ana}))
`
const GERI = `
import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
c.execute("DELETE FROM order_items WHERE order_id IN (SELECT id FROM purchase_orders WHERE order_no IN ('E2E-NAK-ANA', 'E2E-NAK-OLASI', 'E2E-NAK-UZAK'))")
c.execute("DELETE FROM order_items WHERE product_id IN (SELECT id FROM products WHERE code IN ('E2E-NAK-HZM-403', 'E2E-NAK-MAL-01'))")
c.execute("DELETE FROM purchase_orders WHERE order_no IN ('E2E-NAK-ANA', 'E2E-NAK-OLASI', 'E2E-NAK-UZAK')")
c.execute("DELETE FROM products WHERE code IN ('E2E-NAK-HZM-403', 'E2E-NAK-MAL-01')")
c.execute("DELETE FROM companies WHERE code = 'E2ENAK'")
c.execute("DELETE FROM settings WHERE key = 'nakliye_kalem_kurali'")
c.commit()
`
const EKRAN = process.env.E2E_EKRAN
async function ekran(p: Page, ad: string): Promise<void> {
  if (!EKRAN) return
  mkdirSync(EKRAN, { recursive: true })
  await p.screenshot({ path: join(EKRAN, `${ad}.png`), fullPage: true })
}
async function tema(p: Page, t: 'acik' | 'koyu') {
  await p.evaluate((x) => (document.documentElement.dataset.tema = x), t)
}

let t: { order_id: number }
test.beforeAll(() => {
  py(['-c', GERI, db()])
  t = JSON.parse(py(['-c', TOHUM, db()])) as { order_id: number }
})
test.afterAll(() => {
  py(['-c', GERI, db()])
})

test('sipariş çekmecesi › Nakliye: kesin ayrı nakliye + olası ayrı, toplama girmez', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 })
  await page.goto(`/app/siparisler?cekmece=${encodeURIComponent(`siparis:${t.order_id}`)}`)
  const n = page.getByTestId('siparis-nakliye')
  await expect(n).toHaveAttribute('data-durum', 'kesin')
  await expect(page.getByTestId('nakliye-cumle')).toContainText('Ayrı nakliye ödendi: 250 TL')
  await expect(page.getByTestId('nakliye-olasi')).toContainText('toplamlara girmez')
  await expect(n.getByRole('button', { name: /bağla|reddet/i })).toHaveCount(0)
})

test('Analizler › Nakliye: başlık = şerit = Toplam satırı; olası ve bağlanamayan Toplam altında', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 })
  await page.goto('/app/analizler/nakliye')
  await expect(page.getByTestId('nakliye-sayfa')).toBeVisible()
  const tablo = page.getByRole('region', { name: 'Tedarikçi başına nakliye' })
  const toplam = tablo.locator('tr', { hasText: 'Toplam · 1 tedarikçi' })
  await expect(toplam).toBeVisible()
  const oran = (await toplam.locator('td').nth(4).textContent())?.trim() ?? ''
  expect(oran).toMatch(/^%\d/)
  // tek satır → satır = Toplam (kesin 250, mal aynı)
  const satir = tablo.locator('tbody tr').first()
  await expect(satir.locator('td').nth(3)).toHaveText('250')
  await expect(toplam.locator('td').nth(3)).toHaveText('250')
  await expect(satir.locator('td').nth(4)).toHaveText(oran)
  await expect(page.getByRole('group', { name: 'Nakliye özeti' })).toContainText(`Malın yüzdesi${oran}`)
  await expect(page.getByTestId('nakliye-sayfa')).toContainText(`kesin bağlı nakliye, malın ${oran}`)
  await expect(tablo.locator('tr', { hasText: 'Olası · toplama girmez' })).toContainText('120')
  await expect(tablo.locator('tr', { hasText: 'Bağlanamayan' })).toContainText('90')
  await expect(tablo.locator('tr', { hasText: 'Tüm nakliye kalemleri' })).toContainText('460')
  await ekran(page, 'analiz-1280-acik')
  await tema(page, 'koyu')
  await ekran(page, 'analiz-1280-koyu')
  await tema(page, 'acik')
  // 390: dar kart — tablo yana kaymaz, iki sütun
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(tablo.locator('thead th')).toHaveCount(2)
  const tasma = await tablo.evaluate((el) => el.scrollWidth - el.clientWidth)
  expect(tasma).toBeLessThanOrEqual(1)
  const ayri = page.getByRole('region', { name: 'Ayrı kalem yok · en büyük' })
  if (await ayri.count()) expect(await ayri.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1)
  await ekran(page, 'analiz-390-acik')
  await tema(page, 'koyu')
  await ekran(page, 'analiz-390-koyu')
})

test('Ayarlar › Nakliye ve ticari şartlar: kural, önizleme, BT listesi 8 sütun', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 })
  await page.goto('/app/ayarlar?bolum=nakliye')
  await expect(page.getByTestId('ayar-nakliye')).toBeVisible()
  await expect(page.getByTestId('nakliye-kural-toplam')).toContainText('3')
  await expect(page.getByTestId('nakliye-bt').locator('tbody tr, [role="listitem"]')).toHaveCount(8)
  await ekran(page, 'ayarlar-1280-acik')
})
