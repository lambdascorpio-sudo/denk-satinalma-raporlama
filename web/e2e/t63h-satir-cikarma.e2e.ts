import { expect, test, type Page } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { existsSync, mkdirSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

/**
 * Tur 63-H (Mesaj 41 A–F) — rapordan satır çıkarma, GERÇEK sunucuyla uçtan uca: kayıtlı ürün raporunda ⋯ → Rapordan
 * çıkar → neden + açıklama → toplamlar değişir, işaret başlıkta ve Dayanak'ta → not açılır → Geri al → eski hâl +
 * UndoNotice. Tohum UYDURMA, KENDİ firmasında (t63h_tohum.py, Tur 62-D); test sonunda geri alınır.
 * Ekran görüntüleri (412 / 1366): T63H_EKRAN (varsayılan: depo üstündeki iç kayıt, varsa).
 */
const BURASI = dirname(fileURLToPath(import.meta.url))
const VARSAYILAN = resolve(BURASI, '..', '..', '..', '..', 'arastirma', 'denk-tur63', 'satir-cikarma')
const EKRAN = process.env.T63H_EKRAN ?? (existsSync(dirname(VARSAYILAN)) ? VARSAYILAN : null)
const db = () => join(process.env.E2E_GECICI ?? '.', 'db', 'procurement.db')
const tohum = (kip: 'ekle' | 'sil') =>
  JSON.parse(execFileSync(process.env.E2E_PYTHON ?? 'python', [join(BURASI, 't63h_tohum.py'), db(), kip]).toString()) as { firma: number; urunler: Record<string, number> }

let t: { firma: number; urunler: Record<string, number> }
test.beforeAll(() => {
  t = tohum('ekle')
})
test.afterAll(() => {
  tohum('sil')
})

async function ekran(p: Page, ad: string): Promise<void> {
  if (!EKRAN) return
  mkdirSync(EKRAN, { recursive: true })
  await p.screenshot({ path: join(EKRAN, `${ad}.png`), fullPage: true })
}

async function raporKur(p: Page, ad: string): Promise<number> {
  const tanim = { taban: 'urun', gruplar: [], olculer: ['harcama', 'kalem_sayisi'], siralama: { alan: 'olcu:harcama', yon: 'azalan' }, suzgec: { firma: t.firma, yil: null, f: [] } }
  const r = await p.request.post('/api/raporlar', { data: { name: ad, tanim, shared: false } })
  expect(r.status(), await r.text()).toBe(200)
  return ((await r.json()) as { id: number }).id
}

const toplam = (p: Page) => p.getByRole('table', { name: 'Rapor tablosu' }).locator('tfoot tr.dui-gtable__total')
const satirMenusu = (p: Page, ad: string) => p.getByRole('table', { name: 'Rapor tablosu' }).getByRole('button', { name: `Satır eylemleri: ${ad}` })

test('çıkar → toplamlar değişir, işaret her yerde → Geri al → eski hâl (1366 + 412)', async ({ page }) => {
  test.setTimeout(120_000)
  const id = await raporKur(page, 'E2E Hariç ürün raporu')
  await page.setViewportSize({ width: 1366, height: 768 })
  await page.goto(`/app/raporlar/${id}?gorunum=gelismis&firma=${t.firma}`)
  await expect(page.getByRole('heading', { level: 1, name: 'E2E Hariç ürün raporu' })).toBeVisible()
  await expect(toplam(page)).toContainText('3 satır')
  await expect(toplam(page)).toContainText('7.250')
  await expect(page.getByTestId('cikarma-isareti')).toHaveCount(0)

  // ⋯ → Rapordan çıkar → diyalog: etki önizlemesi gerçek uçtan; neden + kendi cümlesiyle açıklama
  await satirMenusu(page, 'E2E Hariç Palet · E2E-HRC-01').click()
  await page.getByRole('menuitem', { name: /Rapordan çıkar/ }).click()
  const dlg = page.getByTestId('cikar-dialog')
  await expect(dlg).toBeVisible()
  await expect(dlg.getByTestId('cikar-cikan')).toContainText('E2E Hariç Palet')
  await expect(dlg.getByTestId('cikar-etki')).toContainText('7.250')
  await expect(dlg.getByTestId('cikar-etki')).toContainText('1.650')
  // Tur 66-A: satırdan yalnız bu rapor — kalıcı kural seçeneği yok (yalnız Ayarlar › Hesap kuralları)
  await expect(dlg.getByRole('radio', { name: /Kalıcı kural/ })).toHaveCount(0)
  await expect(dlg.getByTestId('cikar-kapsam')).toContainText('Yalnız bu rapor')
  await ekran(page, 'cikar-dialog@1366')
  await dlg.getByRole('radio', { name: /Depozitolu iade/ }).click()
  await dlg.getByTestId('cikar-aciklama').fill('E2E: depozitolu palet, alış değil.')
  await dlg.getByRole('button', { name: 'Rapordan çıkar' }).click()
  await expect(dlg).toHaveCount(0)

  // toplamlar yeniden hesaplandı; işaret başlıkta + Dayanak'ta; Dayanak "3 / 5 kalem"
  await expect(toplam(page)).toContainText('2 satır')
  await expect(toplam(page)).toContainText('1.650')
  await expect(page.getByTestId('cikarma-isareti')).toContainText('1 satır çıkarıldı')
  await expect(page.getByTestId('cikarma-isareti-dayanak')).toContainText('1 satır çıkarıldı')
  await expect(page.getByTestId('haric-dayanak')).toContainText('3 / 5 kalem · 2 / 2 sipariş')
  await page.getByTestId('not-goster').click()
  const acik = page.getByTestId('haric-not-acik')
  await expect(acik).toContainText('E2E Hariç Palet')
  await expect(acik).toContainText('E2E: depozitolu palet, alış değil.')
  // çıkarılanları göster: taralı satır tablonun sonunda, sayaç onu saymaz
  await page.getByTestId('cikarilanlari-goster').check()
  await expect(page.getByRole('table', { name: 'Rapor tablosu' }).locator('tr.dui-gtable__row--hatch')).toHaveCount(1)
  await expect(page.getByRole('table', { name: 'Rapor tablosu' }).locator('tr.dui-gtable__row--sep')).toContainText('toplama girmez')
  await expect(toplam(page)).toContainText('2 satır')
  await ekran(page, 'cikarildi-not-acik@1366')

  // 412: işaret görünür, yatay kaydırma yok
  await page.setViewportSize({ width: 412, height: 915 })
  await page.goto(`/app/raporlar/${id}?firma=${t.firma}`)
  await expect(page.getByTestId('cikarma-isareti').first()).toBeVisible()
  await expect(page.getByTestId('cikarma-isareti-dayanak')).toBeVisible()
  const tasma = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(tasma, 'telefonda yatay kaydırma').toBeLessThanOrEqual(1)
  await page.getByTestId('not-goster').click()
  await expect(page.getByTestId('haric-not-acik')).toBeVisible()
  await ekran(page, 'cikarildi-not-acik@412')

  // Geri al (not satırında) → yeniden hesap → eski hâl + UndoNotice
  await page.setViewportSize({ width: 1366, height: 768 })
  await page.goto(`/app/raporlar/${id}?gorunum=gelismis&firma=${t.firma}`)
  await page.getByTestId('not-goster').click()
  await page.getByTestId('haric-not-acik').getByRole('button', { name: 'Geri al' }).click()
  await expect(page.getByRole('button', { name: 'Rapordan çıkar' })).toBeVisible() // UndoNotice: aynı kararı geri koyar
  await expect(toplam(page)).toContainText('3 satır')
  await expect(toplam(page)).toContainText('7.250')
  await expect(page.getByTestId('cikarma-isareti')).toHaveCount(0)
  await ekran(page, 'geri-alindi@1366')
})

test('412: diyalog alt sayfa, yatay kaydırma yok; tümü çıkınca "veri yok" (0 değil)', async ({ page }) => {
  test.setTimeout(120_000)
  const id = await raporKur(page, 'E2E Hariç tümü raporu')
  await page.setViewportSize({ width: 412, height: 915 })
  await page.goto(`/app/raporlar/${id}?firma=${t.firma}`)
  await expect(page.getByRole('heading', { level: 1, name: 'E2E Hariç tümü raporu' })).toBeVisible()
  await satirMenusu(page, 'E2E Hariç Film · E2E-HRC-03').click()
  await page.getByRole('menuitem', { name: /Rapordan çıkar/ }).click()
  const dlg = page.getByTestId('cikar-dialog')
  await expect(dlg.getByTestId('cikar-etki')).toContainText('7.250')
  const kutu = await dlg.boundingBox()
  expect(kutu && Math.round(kutu.width)).toBe(412) // alt sayfa: tam genişlik
  expect(kutu && Math.round(kutu.y + kutu.height)).toBeGreaterThanOrEqual(914)
  await ekran(page, 'cikar-alt-sayfa@412')
  await page.keyboard.press('Escape')
  // üç ürün de API ile çıkarılır (aynı uç) → ekran "veri yok", KPI/özet 0 yazmaz
  const r = await page.request.post(`/api/raporlar/${id}/haric`, {
    data: { duzey: 'urun', hedefler: Object.values(t.urunler), neden: 'diger', aciklama: 'E2E: tümü çıkarılır, veri yok sınaması', kapsam: 'rapor' },
  })
  expect(r.status(), await r.text()).toBe(200)
  await page.setViewportSize({ width: 1366, height: 768 })
  await page.goto(`/app/raporlar/${id}?gorunum=gelismis&firma=${t.firma}`)
  await expect(page.getByTestId('rapor-tumu-cikti')).toContainText('veri yok')
  await expect(page.getByRole('status', { name: 'Sonuç özeti' })).toContainText('veri yok')
  await expect(page.getByRole('status', { name: 'Sonuç özeti' })).not.toContainText('0 satır')
  await expect(page.getByTestId('haric-not-acik')).toContainText('veri yok')
  await expect(page.getByTestId('haric-not-acik').getByRole('button', { name: 'Geri al' })).toHaveCount(3)
  await ekran(page, 'hepsi-cikarildi@1366')
})

// ── EK-H2 ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
test('hazır rapor sayfası: ⋯ → Rapordan çıkar → kopya Raporlarım’a, kopyaya gidilir; 5 genişlikte taşma yok', async ({ page }) => {
  test.setTimeout(150_000)
  const adres = `/app/raporlar/hazir/tedarikci-harcama?firma=${t.firma}`
  // satır menüsü sütunu eklenince tablo hiçbir genişlikte yatay taşmaz (iç kaydırma kutusu yok)
  for (const [w, h] of [[412, 915], [768, 1024], [1366, 768], [1536, 864], [1920, 1080]] as const) {
    await page.setViewportSize({ width: w, height: h })
    await page.goto(adres)
    await expect(page.getByTestId('rapor-cevap')).toBeVisible({ timeout: 20_000 })
    await expect(page.getByRole('button', { name: /^Satır eylemleri: / }).first()).toBeVisible()
    const tasma = await page.evaluate(() => {
      const kok = document.documentElement.scrollWidth - document.documentElement.clientWidth
      const kap = [...document.querySelectorAll('.dui-gtable__wrap')].map((e) => e.scrollWidth - e.clientWidth)
      return Math.max(kok, ...kap, 0)
    })
    expect(tasma, `${w}: yatay taşma`).toBeLessThanOrEqual(1)
    if (w === 1366) await ekran(page, 'hazir-satir-menusu@1366')
  }
  await page.setViewportSize({ width: 1366, height: 768 })
  await page.goto(adres)
  const menu = page.getByRole('table', { name: 'Rapor tablosu' }).getByRole('button', { name: /^Satır eylemleri: / }).first()
  await menu.click()
  await page.getByRole('menuitem', { name: /Rapordan çıkar/ }).click()
  const dlg = page.getByTestId('cikar-dialog')
  await expect(dlg.getByTestId('cikar-cikan')).toContainText('tedarikçi')
  await expect(dlg.getByRole('radio', { name: /Kalıcı kural/ })).toHaveCount(0) // Tur 66-A: kapsam seçimi yok
  await dlg.getByRole('radio', { name: /Yıllık anlaşma/ }).click()
  await dlg.getByTestId('cikar-aciklama').fill('E2E: hazır rapordan yıllık anlaşmalı tedarikçi.')
  await dlg.getByRole('textbox', { name: 'Rapor adı' }).fill('E2E Hariç hazır kopya')
  await ekran(page, 'hazir-cikar-dialog@1366')
  await dlg.getByRole('button', { name: 'Rapordan çıkar' }).click()
  await expect(page).toHaveURL(/\/app\/raporlar\/\d+(\?|$)/)
  await expect(page.getByRole('heading', { level: 1, name: 'E2E Hariç hazır kopya' })).toBeVisible()
  await expect(page.getByTestId('cikarma-isareti').first()).toContainText('1 satır çıkarıldı')
  // hazır rapor herkes için değişmedi: işaret yok, satır yerinde
  await page.goto(adres)
  await expect(page.getByTestId('cikarma-isareti')).toHaveCount(0)
  await expect(page.getByRole('button', { name: /^Satır eylemleri: / }).first()).toBeVisible()
})

test('kalıcı kural satırının Ayarlar bağlantısı Hariç tutma bölümünü açar', async ({ page }) => {
  test.setTimeout(120_000)
  const k = await page.request.post('/api/ayarlar/haric-tutma', {
    data: { duzey: 'urun', hedefler: [t.urunler['E2E-HRC-02']], neden: 'yillik_anlasma', aciklama: 'E2E: kalıcı kural bağlantı sınaması', firma_id: t.firma },
  })
  expect(k.status(), await k.text()).toBe(200)
  // Kalıcı kural TÜM hesaplara girer (paylaşılan e2e DB): vaka sonunda hemen geri alınır — afterAll'a kalırsa paralel işçideki
  // t63i "başlangıçta etkili kural yok" ön koşulunu bozar (kapı Tur 67: --workers=2'de "1 ürün kural gereği hariç")
  const kurallar = [((await k.json()) as { kural_id: number | number[] }).kural_id].flat()
  try {
    const tanim = { taban: 'urun', gruplar: [], olculer: ['harcama', 'kalem_sayisi', 'ort_birim_fiyat'], siralama: { alan: 'olcu:harcama', yon: 'azalan' }, suzgec: { firma: t.firma, yil: null, f: [] } }
    const r = await page.request.post('/api/raporlar', { data: { name: 'E2E Hariç kural raporu', tanim, shared: false } })
    expect(r.status(), await r.text()).toBe(200)
    const id = ((await r.json()) as { id: number }).id
    await page.setViewportSize({ width: 1366, height: 768 })
    await page.goto(`/app/raporlar/${id}?gorunum=gelismis&firma=${t.firma}`)
    await page.getByTestId('not-goster').click()
    const bag = page.getByTestId('haric-not-acik').getByTestId('not-kural-ayar')
    await expect(bag).toHaveAttribute('href', /\/ayarlar\/kurallar\/haric$/)
    await bag.click()
    await expect(page).toHaveURL(/\/app\/ayarlar\/kurallar\/haric$/)
    await expect(page.getByTestId('haric-tutma')).toBeVisible({ timeout: 20_000 })
    await expect(page.getByTestId('haric-tutma')).toContainText('E2E Hariç Koli')
  } finally {
    for (const kid of kurallar) await page.request.post(`/api/ayarlar/haric-tutma/${kid}/geri-al`)
  }
})

test('telefon alt sayfası: eylem düğmeleri kaydırmadan görünür (390 / 412 / 360)', async ({ page }) => {
  test.setTimeout(120_000)
  const id = await raporKur(page, 'E2E Hariç alt sayfa raporu')
  for (const [w, h] of [[390, 844], [412, 915], [360, 740]] as const) {
    await page.setViewportSize({ width: w, height: h })
    await page.goto(`/app/raporlar/${id}?firma=${t.firma}`)
    await satirMenusu(page, 'E2E Hariç Palet · E2E-HRC-01').click()
    await page.getByRole('menuitem', { name: /Rapordan çıkar/ }).click()
    const dlg = page.getByTestId('cikar-dialog')
    await expect(dlg.getByTestId('cikar-etki')).toContainText('7.250')
    const dugme = dlg.getByRole('button', { name: 'Rapordan çıkar' })
    const b = await dugme.boundingBox()
    expect(b, `${w}: düğme kutusu`).not.toBeNull()
    expect(Math.round((b?.y ?? 0) + (b?.height ?? 0)), `${w}: düğme ekranın içinde (kaydırmasız)`).toBeLessThanOrEqual(h)
    const govde = await dlg.locator('.dui-dialog__body').evaluate((e) => ({ kayar: e.scrollHeight > e.clientHeight, tasma: document.documentElement.scrollWidth - document.documentElement.clientWidth }))
    expect(govde.tasma, `${w}: yatay taşma`).toBeLessThanOrEqual(1)
    await ekran(page, `cikar-alt-sayfa-sabit@${w}${govde.kayar ? '-govde-kayar' : ''}`)
    await page.keyboard.press('Escape')
  }
})

// ── EK-H3: ürün satırlı hazır rapor (motor karşılığı eklendi) — E-PAL benzeri uydurma palet çıkarılır → kopya, toplam değişir
test('hazır ÜRÜN raporu: palet satırı çıkarılır → kopya Raporlarım’a, toplam 7.250 → 1.650; kopyaya geçmeyen sütun yazılı', async ({ page }) => {
  test.setTimeout(150_000)
  await page.setViewportSize({ width: 1366, height: 768 })
  const adres = `/app/raporlar/hazir/en-cok-urun?firma=${t.firma}`
  await page.goto(adres)
  await expect(page.getByTestId('rapor-cevap')).toBeVisible({ timeout: 20_000 })
  await expect(toplam(page)).toContainText('7.250')
  await satirMenusu(page, 'E2E Hariç Palet').click()
  await page.getByRole('menuitem', { name: /Rapordan çıkar/ }).click()
  const dlg = page.getByTestId('cikar-dialog')
  await expect(dlg.getByTestId('cikar-cikan')).toContainText('E2E Hariç Palet')
  await expect(dlg.getByTestId('cikar-etki')).toContainText('1.650')
  await expect(dlg.getByTestId('cikar-kopya-notu')).toContainText('Pay %')
  await dlg.getByRole('radio', { name: /Depozitolu iade/ }).click()
  await dlg.getByTestId('cikar-aciklama').fill('E2E: palet depozitolu, fiyat kıyası yanıltır.')
  await dlg.getByRole('textbox', { name: 'Rapor adı' }).fill('E2E Hariç ürün kopyası')
  await ekran(page, 'hazir-urun-cikar-dialog@1366')
  await dlg.getByRole('button', { name: 'Rapordan çıkar' }).click()
  await expect(page).toHaveURL(/\/app\/raporlar\/\d+(\?|$)/)
  await expect(page.getByRole('heading', { level: 1, name: 'E2E Hariç ürün kopyası' })).toBeVisible()
  await expect(page.getByTestId('cikarma-isareti').first()).toContainText('1 satır çıkarıldı')
  await expect(toplam(page)).toContainText('1.650')
  await expect(page.getByRole('table', { name: 'Rapor tablosu' })).not.toContainText('E2E Hariç Palet')
  await ekran(page, 'hazir-urun-kopya@1366')
  await page.goto(adres)              // hazır rapor herkes için değişmedi
  await expect(toplam(page)).toContainText('7.250')
  await expect(page.getByTestId('cikarma-isareti')).toHaveCount(0)
})

test('412: Ayarlar › Hariç tutma › Ekle alt sayfa — başlık ve eylem düğmesi kaydırmadan görünür, yatay taşma yok', async ({ page }) => {
  test.setTimeout(90_000)
  for (const [w, h] of [[412, 915], [360, 740]] as const) {
    await page.setViewportSize({ width: w, height: h })
    await page.goto('/app/ayarlar/kurallar/haric')
    await page.getByTestId('haric-ekle-ac').click()
    const dlg = page.getByTestId('haric-ekle')
    await expect(dlg).toBeVisible()
    const k = await dlg.evaluate((e) => {
      const r = e.getBoundingClientRect()
      const bas = e.querySelector('.dui-dialog__head')?.getBoundingClientRect()
      const ayak = e.querySelector('.dui-dialog__foot')?.getBoundingClientRect()
      return { alt: r.bottom, sol: r.left, gen: r.width, bas: bas?.top ?? -1, ayak: ayak?.bottom ?? -1, tasma: document.documentElement.scrollWidth - document.documentElement.clientWidth }
    })
    expect(Math.round(k.alt), `${w}: alt sayfa ekranın dibine oturur`).toBe(h)
    expect(Math.round(k.gen), `${w}: tam genişlik`).toBe(w)
    expect(k.bas, `${w}: başlık ekranda`).toBeGreaterThanOrEqual(0)
    expect(Math.round(k.ayak), `${w}: eylemler ekranda (kaydırmasız)`).toBeLessThanOrEqual(h)
    expect(k.tasma, `${w}: yatay taşma`).toBeLessThanOrEqual(1)
    await expect(dlg.getByTestId('haric-ekle-onay')).toBeInViewport()
    await ekran(page, `kural-ekle-alt-sayfa@${w}`)
    await page.keyboard.press('Escape')
  }
})
