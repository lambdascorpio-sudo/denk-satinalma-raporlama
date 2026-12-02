import { expect, test, type APIRequestContext } from '@playwright/test'
import { essiz } from './yardimci'
import { execFileSync } from 'node:child_process'
import { join } from 'node:path'

/**
 * Tur 38 (karar: "Sipariş tipine, firmaya göre kullanıcıya rol yetkisi tanımlayamadım") — yetki profili ARAYÜZDEN
 * uçtan uca: Yeni profil → ad + firma (çoklu seçim) + sipariş tipi (değerler VERİDEN) + ekranlar → kaydet → Kullanıcılar'da
 * profille kullanıcı → o kullanıcıyla giriş: Özet ve Siparişler yalnız o firma + tip → profili düzenle (tip ekle) →
 * kullanıcı görünürlüğü genişler → kullanıcı kalkınca profili sil.
 * Tohum UYDURMA ve test içinde kurulup geri alınır (ortak e2e tohumu değişmez): ikinci firma Z02 + kendi 30 siparişi
 * (E2E-YP-*, sipariş tipi PO001/PO003/PO006; Tur 62-D). Beklenen sayılar DB'den (sorgu), arayüzden değil.
 */
// Tur 62-B (BORC B12): ad koşu kopyasına özgü — paralel/tekrar kopyalar birbirinin kullanıcı/profilini silmez.
const ESSIZ = essiz()
const PROFIL = `E2E firma ve tip profili ${ESSIZ}`
const PROFIL2 = `E2E firma ve tip profili 2 ${ESSIZ}`
const KULLANICI = `e2e-firma-tip-${ESSIZ}`
const YENI = 'E2E-Yeni-Sifre-2026!ft'

type Tohum = { z01: number; z02: number; po001: number; po001_po003: number; toplam: number }
const db = () => join(process.env.E2E_GECICI ?? '.', 'db', 'procurement.db')
const PY = `
import json, sqlite3, sys
c = sqlite3.connect(sys.argv[1])
kip = sys.argv[2]
n = lambda q, *a: c.execute(q, a).fetchone()[0]
z01 = n("SELECT id FROM companies WHERE code='Z01'")
z02 = c.execute("SELECT id FROM companies WHERE code='Z02'").fetchone()
# Tur 62-D: Z02'nin siparişleri KENDİ kopyalarıdır (E2E-YP-*: ilk 30 ortak siparişin kalemleriyle) — ortak tohum siparişleri
# taşınmaz/tipi değişmez. Eski hâli 30 ortak siparişi Z02'ye taşıyıp 40'ının tipini değiştiriyordu: paralel koşan sayım
# vakaları (disa-aktarma ?firma=Z01, PO001'e bağlı teklif/dönem raporları) kısa ömürlü yanlış sayı görüyordu.
if kip == 'sil':
    if z02:
        c.execute("DELETE FROM order_items WHERE order_id IN (SELECT id FROM purchase_orders WHERE company_id=?)", (z02[0],))
        c.execute("DELETE FROM purchase_orders WHERE company_id=?", (z02[0],))
        c.execute("DELETE FROM companies WHERE id=?", (z02[0],))
    c.commit()
    print(json.dumps({}))
    sys.exit(0)
assert z02 is None, 'Z02 zaten var (önceki koşu geri alınmamış)'
z02 = c.execute("INSERT INTO companies(code, name) VALUES('Z02', 'E2E Firma Iki')").lastrowid
tip = ['PO001', 'PO003', 'PO006']
kaynak = c.execute("SELECT id, order_no, supplier_id, approval_date, currency, exchange_rate FROM purchase_orders "
                   "WHERE order_no LIKE 'E2E-SIP-%' ORDER BY order_no LIMIT 30").fetchall()
for i, (oid, no, sid, tarih, pb, kur) in enumerate(kaynak):
    yeni = c.execute("INSERT INTO purchase_orders(order_no, company_id, order_type, supplier_id, approval_date, currency, "
                     "exchange_rate) VALUES (?, ?, ?, ?, ?, ?, ?)", (no.replace('E2E-SIP-', 'E2E-YP-'), z02, tip[i % 3], sid, tarih, pb, kur)).lastrowid
    c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax) "
              "SELECT ?, product_id, quantity, unit, unit_price, amount_excl_tax FROM order_items WHERE order_id=?", (yeni, oid))
c.commit()
print(json.dumps({'z01': z01, 'z02': z02, 'toplam': n("SELECT COUNT(*) FROM purchase_orders"),
                  'po001': n("SELECT COUNT(*) FROM purchase_orders WHERE company_id=? AND order_type='PO001'", z02),
                  'po001_po003': n("SELECT COUNT(*) FROM purchase_orders WHERE company_id=? AND order_type IN ('PO001','PO003')", z02)}))
`
const tohum = (kip: 'ekle' | 'sil'): Tohum => JSON.parse(execFileSync(process.env.E2E_PYTHON ?? 'python', ['-c', PY, db(), kip]).toString()) as Tohum

async function temizle(api: APIRequestContext) {
  const users = (await (await api.get('/api/auth/users')).json()) as { id: number; username: string }[]
  for (const u of users.filter((x) => x.username === KULLANICI)) await api.delete(`/api/auth/users/${u.id}`)
  const p = (await (await api.get('/api/auth/profiller')).json()) as { profiller: { id: number; ad: string }[] }
  for (const x of p.profiller.filter((y) => y.ad === PROFIL || y.ad === PROFIL2)) await api.delete(`/api/auth/profiller/${x.id}`)
}

test('yetki profili arayüzden: oluştur (firma + veriden sipariş tipi) → ata → kullanıcı yalnız o firma+tipi görür → düzenle → sil', async ({ page, browser, baseURL }) => {
  test.setTimeout(120_000)
  const api = page.request
  await temizle(api)
  const t = tohum('ekle')
  expect(t.po001).toBeGreaterThan(0)
  expect(t.po001_po003).toBeGreaterThan(t.po001)
  expect(t.toplam).toBeGreaterThan(t.po001_po003)
  try {
    // 1) Yeni profil düğmesi düzenleyiciyi açar (canlı şikâyeti: "hiçbir şey açılmadı")
    await page.goto('/app/ayarlar?bolum=yetki-profilleri')
    await expect(page.getByRole('grid', { name: 'Roller' })).toBeVisible()
    await page.getByRole('button', { name: 'Rol ekle' }).first().click()
    const d = page.getByTestId('profil-duzenleyici')
    await expect(d).toBeVisible()
    await d.getByRole('textbox', { name: 'Rol adı' }).fill(PROFIL)

    // 2) Firma: çoklu seçim listesi tüm firmaları gösterir; yalnız Z02 seçilir
    await d.getByRole('radiogroup', { name: 'Firma' }).getByRole('radio', { name: 'Seçili' }).click()
    await expect(d.getByRole('checkbox', { name: /^Z01/ })).toBeVisible()
    await d.getByRole('checkbox', { name: /^Z02 · E2E Firma Iki/ }).check()

    // 3) Sipariş tipi: seçenekler VERİDEN (firma kapsamında kayıt adediyle) — sabit liste değil
    await d.getByRole('radiogroup', { name: 'Sipariş tipi' }).getByRole('radio', { name: 'Seçili' }).click()
    for (const v of ['PO001', 'PO003', 'PO006']) await expect(d.getByRole('checkbox', { name: new RegExp(v) })).toBeVisible()
    await expect(d.getByRole('checkbox', { name: /PO001/ }).locator('xpath=ancestor::label')).toContainText(String(t.po001))
    await d.getByRole('checkbox', { name: /PO001/ }).check()

    // 4) Ekranlar + kaydet
    await d.getByRole('button', { name: 'Yalnız özet ve siparişler' }).click()
    // hazır ayar: Özet + Kayıtlar (siparişler, açık siparişler, talepler) = 4 ekran
    await expect(d.getByTestId('ekran-sayaci')).toContainText(/^4 \//)
    await expect(d.getByTestId('profil-onizleme')).toContainText('PO001 siparişleri')
    const kayit = page.waitForResponse((r) => r.url().endsWith('/api/auth/profiller') && r.request().method() === 'POST')
    await d.getByRole('button', { name: 'Kaydet' }).click()
    expect((await kayit).status()).toBe(200)
    await expect(d.locator('.dui-yetki-baslik')).toContainText(PROFIL)
    await expect(d.locator('.dui-yetki-baslik')).toContainText('0 kişi')

    // 5) Kullanıcılar: profille yeni kullanıcı (geçici şifre bir kez görünür)
    await page.goto('/app/ayarlar?bolum=kullanicilar')
    await page.getByRole('button', { name: 'Kullanıcı ekle' }).click()
    await page.getByRole('textbox', { name: 'Kullanıcı adı' }).fill(KULLANICI)
    // Mesaj 38: rol kartı tek tık (radyo grubu "Rol"); kartta rolün adı + ipucu
    await page.getByRole('radiogroup', { name: 'Rol' }).getByRole('radio', { name: new RegExp(`^${PROFIL}`) }).click()
    await page.getByRole('button', { name: 'Kullanıcıyı ekle' }).click()
    const gecici = await page.getByRole('textbox', { name: 'Geçici şifre' }).inputValue()
    expect(gecici.length).toBeGreaterThan(7)
    const satir = page.getByRole('grid', { name: 'Kullanıcılar' }).getByRole('row').filter({ hasText: KULLANICI })
    await expect(satir.getByTestId('profil-hucre')).toHaveText(PROFIL)

    // 6) O kullanıcıyla giriş: Özet ve Siparişler yalnız Z02 + PO001
    const ctx = await browser.newContext({ baseURL, viewport: { width: 1440, height: 900 } })
    try {
      expect((await ctx.request.post('/api/auth/login', { data: { username: KULLANICI, password: gecici } })).status()).toBe(200)
      expect((await ctx.request.post('/api/auth/change-password', { data: { old_password: gecici, new_password: YENI } })).status()).toBe(200)
      const k = await ctx.newPage()
      await k.goto('/app/ozet')
      await expect(k.getByTestId('kapsam-cipi')).toContainText('Z02')
      await expect(k.getByTestId('kapsam-cipi')).toContainText('PO001')
      await expect(k.getByRole('article', { name: 'Sipariş' }).first()).toContainText(String(t.po001))
      await k.goto('/app/siparisler')
      await expect(k.getByText(new RegExp(`${t.po001} / ${t.po001} sipariş yüklendi`))).toBeVisible()
      const satirlar = k.locator('[role=grid] [role=row]:not(.dui-table__row--head)')
      await expect(satirlar).toHaveCount(t.po001)
      await expect(satirlar.filter({ hasText: 'Z01' })).toHaveCount(0)

      // 7) Düzenle: PO003 de eklenir, ad değişir → kullanıcı bir sonraki istekte genişlemiş kapsamı görür
      await page.goto('/app/ayarlar?bolum=yetki-profilleri')
      await page.getByRole('grid', { name: 'Roller' }).getByRole('button', { name: PROFIL }).click()
      await expect(d).toBeVisible()
      await d.getByRole('textbox', { name: 'Rol adı' }).fill(PROFIL2)
      await d.getByRole('checkbox', { name: /PO003/ }).check()
      await d.getByRole('button', { name: 'Kaydet' }).click()
      await expect(page.getByText('Rol kaydedildi')).toBeVisible()
      await k.reload()
      await expect(k.getByText(new RegExp(`${t.po001_po003} / ${t.po001_po003} sipariş yüklendi`))).toBeVisible()
      await expect(k.getByTestId('kapsam-cipi')).toContainText('PO003')
    } finally {
      await ctx.close()
    }

    // 8) Sil: kullanıcısı varken kapalı; kullanıcı kalkınca onayla silinir
    await expect(d.getByTestId('profil-sil')).toBeDisabled()
    const users = (await (await api.get('/api/auth/users')).json()) as { id: number; username: string }[]
    for (const u of users.filter((x) => x.username === KULLANICI)) expect((await api.delete(`/api/auth/users/${u.id}`)).status()).toBe(200)
    await page.goto('/app/ayarlar?bolum=yetki-profilleri')
    await page.getByRole('grid', { name: 'Roller' }).getByRole('button', { name: PROFIL2 }).click()
    await d.getByTestId('profil-sil').click()
    await page.getByRole('dialog').getByRole('button', { name: 'Sil' }).click()
    await expect(page.getByRole('grid', { name: 'Roller' })).toBeVisible()
    await expect(page.getByRole('grid', { name: 'Roller' }).getByRole('button', { name: PROFIL2 })).toHaveCount(0)
  } finally {
    await temizle(api)
    tohum('sil')
  }
})
