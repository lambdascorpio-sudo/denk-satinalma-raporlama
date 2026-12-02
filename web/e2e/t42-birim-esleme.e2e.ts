import { expect, test } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { join } from 'node:path'

/**
 * Tur 42 (K2): Ayarlar › Birim eşleme uçtan uca. Veride aynı birim iki yazılışla ("E2EKUTU" / "E2EKUTU.") geçer; ekran
 * birimleri sayısıyla listeler, olası eşi ÖNERİR (kendisi uygulamaz), yönetici öneriyi onaylar → durum "→ kanonik",
 * kaldırınca eski hâl. Tohum UYDURMA, test sonunda sökülür (kalemler + eşleme kaydı).
 */
const db = () => join(process.env.E2E_GECICI ?? '.', 'db', 'procurement.db')
const py = (kod: string) => execFileSync(process.env.E2E_PYTHON ?? 'python', ['-c', kod, db()]).toString()
const EKLE = `
import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
# Tur 61-E1: kalemler siparişin MEVCUT ürününe ve 0 tutarla eklenir — ürünsüz/tutarlı kalem paralel koşan ekran = Excel
# testlerine (Harcama "Ürünler") kısa ömürlü "Bilinmeyen" satırı ekliyordu (ekran 13, Excel 12). Birim sayımı tutar/ürün bilmez.
# Tur 62-D: kalemler KENDİ firmasındaki kendi siparişinde — ortak siparişe eklenen teslimsiz kalem paralel koşan disa-aktarma
# ?firma=Z01 sayımlarına (Kalem, Risk › Gecikmiş) kısa ömürlü satır ekliyordu. Ürün ve tedarikçi ortak tohumdan (yalnız okunur).
ref, pid = c.execute("SELECT order_id, product_id FROM order_items WHERE product_id IS NOT NULL ORDER BY id LIMIT 1").fetchone()
sid, tarih = c.execute("SELECT supplier_id, approval_date FROM purchase_orders WHERE id = ?", (ref,)).fetchone()
f = c.execute("INSERT INTO companies(code, name) VALUES ('E2EBRM', 'E2E Firma Birim')").lastrowid
oid = c.execute("INSERT INTO purchase_orders(order_no, company_id, supplier_id, approval_date, currency, exchange_rate) "
                "VALUES ('E2E-BRM-001', ?, ?, ?, 'TRY', 1.0)", (f, sid, tarih)).lastrowid
c.executemany("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax) VALUES (?,?,?,?,?,?)",
              [(oid, pid, 2, 'E2EKUTU', 0.0, 0.0), (oid, pid, 3, 'E2EKUTU', 0.0, 0.0), (oid, pid, 1, 'E2EKUTU.', 0.0, 0.0)])
c.commit()
`
const SIL = `
import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
c.execute("DELETE FROM order_items WHERE unit IN ('E2EKUTU', 'E2EKUTU.')")
c.execute("DELETE FROM purchase_orders WHERE order_no = 'E2E-BRM-001'")
c.execute("DELETE FROM companies WHERE code = 'E2EBRM'")
c.execute("DELETE FROM code_dictionary WHERE field = '~birim_esleme' AND code IN ('E2EKUTU', 'E2EKUTU.')")
c.commit()
`
test.beforeAll(() => {
  py(SIL)
  py(EKLE)
})
test.afterAll(() => {
  py(SIL)
})

test('birimler sayısıyla; öneri onaylanınca eşlenir, kaldırınca eski hâl', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 })
  await page.goto('/app/ayarlar?bolum=birim-esleme')
  await expect(page.getByRole('heading', { name: 'Birim eşleme' })).toBeVisible()
  const tablo = page.getByRole('grid', { name: 'Verideki birimler' })
  const satir = tablo.getByRole('row', { name: /^E2EKUTU\. \d/ })      // satırın ilk hücresi birimdir
  await expect(satir).toContainText('tek başına')                       // öneri var ama UYGULANMADI
  const oneri = page.getByRole('grid', { name: 'Olası eş birimler' }).getByRole('row').filter({ hasText: 'E2EKUTU / E2EKUTU.' })
  await expect(oneri).toContainText('yazım farkı')
  await oneri.getByRole('button', { name: 'E2EKUTU. → E2EKUTU', exact: true }).click()
  await expect(page.getByText('E2EKUTU. artık E2EKUTU sayılıyor')).toBeVisible()
  await expect(satir).toContainText('E2EKUTU. → E2EKUTU')
  await expect(tablo.getByRole('row', { name: /^E2EKUTU \d/ })).toContainText('kanonik · 1 eş (E2EKUTU.)')
  await satir.getByRole('button', { name: 'Eşlemeyi kaldır' }).click()
  await expect(page.getByText('E2EKUTU. eşlemesi kaldırıldı')).toBeVisible()
  await expect(satir).toContainText('tek başına')
})
