import { expect, test, type Page } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { mkdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { yatayTasma, yuklemeleriSil, yuklemeTabani, type YuklemeTabani } from './yardimci'

/**
 * Tur 19C (Mesaj 15): toplu içe aktarma paketi — gerçek sunucu (e2e/sunucu_e2e.py, uydurma veri).
 * 3 uydurma dosya + 1 çok sayfalı Excel → önizleme → tür onayı → çift "Tümünü yaz" reddi ekranda (hiçbir şey yazılmaz)
 * → Tümünü yaz onay penceresi (KAPI 2, vazgeçilir; tohum veri silinmez) → uygula → sonuç → bir kaynağı geri al
 * (Ayarlar › Veri yönetimi akışı) → geri dönünce sonuç yeniden açılır. 390'da yatay taşma 0.
 * E2E_EKRAN verilirse tasarım karşılaştırması için ekran görüntüleri o klasöre yazılır.
 */
const EKRAN = process.env.E2E_EKRAN
async function ekran(p: Page, ad: string): Promise<void> {
  if (!EKRAN) return
  mkdirSync(EKRAN, { recursive: true })
  await p.screenshot({ path: join(EKRAN, `${ad}.png`), fullPage: true })
}

/**
 * Onay tarihi: bugünden GERİYE göreli ve ortak tohumun en yeni siparişinden (bugün − 64 gün) ESKİ. Mutlak tarih
 * (eski '01.09.2026') takvim ilerledikçe tohumun önüne geçip sunucunun veri tarihini (reference_date) ileri itiyordu;
 * bu dosyanın yüklemeleri DB'de kaldığından sonraki dosyaların göreli tarih beklentisi bozuluyordu (z2 "Son 30 gün"
 * n=0 — D1 kök neden). gg.aa.yyyy biçimi korunur.
 */
function onayTarihi(gunOnce: number): string {
  const d = new Date()
  d.setDate(d.getDate() - gunOnce)
  return `${String(d.getDate()).padStart(2, '0')}.${String(d.getMonth() + 1).padStart(2, '0')}.${d.getFullYear()}`
}
// Tur 62-D: yüklenen siparişler KENDİ firma kodunda — ortak tohum firması Z01'e yazılsaydı paralel koşan disa-aktarma
// ?firma=Z01 sayımları (Sipariş 60, Risk › Gecikmiş) vaka süresince yanlış sayı görürdü. İçe aktarma firmayı açar; vaka
// sonunda siparişsiz kalan firma satırı da silinir (afterEach).
const FIRMA = 'E2ETOP'
const SB = ['Sipariş No', 'Firma Kodu', 'Tedarikçi Adı', 'Ürün Adı', 'Onay Tarihi', 'Tutar', 'Miktar', 'Birim Fiyat', 'Para Birimi']
const TB = ['Dahili Sipariş No', 'Firma Kodu', 'Tedarikçi Adı', 'Ürün Adı', 'Fiyat', 'Para Birimi']
const sip = (on: string, n: number): string[][] => [
  SB,
  ...Array.from({ length: n }, (_, i) => [
    `${on}-${String(i + 1).padStart(4, '0')}`,
    FIRMA,
    `E2E Tedarikci ${String((i % 3) + 1).padStart(2, '0')}`,
    `E2E Urun ${String((i % 5) + 1).padStart(2, '0')}`,
    onayTarihi(200),
    String(10 * (i + 1)),
    '2',
    String(5 * (i + 1)),
    'TRY',
  ]),
]
const tek = (on: string, n: number): string[][] => [
  TB,
  ...Array.from({ length: n }, (_, i) => [
    `${on}-${String(i + 1).padStart(3, '0')}`,
    FIRMA,
    `E2E Tedarikci ${String((i % 2) + 1).padStart(2, '0')}`,
    `E2E Urun ${String((i % 4) + 1).padStart(2, '0')}`,
    String(20 + i),
    'TRY',
  ]),
]
const csv = (ad: string, rows: string[][]) => ({
  name: ad,
  mimeType: 'text/csv',
  buffer: Buffer.from(rows.map((r) => r.join(',')).join('\n'), 'utf-8'),
})
/** 19C ek: Türkçe Excel'in "CSV" çıktısı — noktalı virgül, BOM, CRLF, ondalık virgül, gg.aa.yyyy tarih. */
const turkCsv = (ad: string, on: string, n: number) => ({
  name: ad,
  mimeType: 'text/csv',
  buffer: Buffer.from(
    '\ufeff' +
      [
        SB,
        ...Array.from({ length: n }, (_, i) => [
          `${on}-${i + 1}`,
          FIRMA,
          'E2E Tedarikci 01',
          'E2E Urun 01',
          onayTarihi(200 + i),
          `${i + 10},50`,
          '2',
          `${i + 5},25`,
          'TRY',
        ]),
      ]
        .map((r) => r.join(';'))
        .join('\r\n'),
    'utf-8',
  ),
})

/** Çok sayfalı xlsx (Siparisler · Teklifler · boş Ozet) — openpyxl ile, sunucunun python'u (E2E_PYTHON). */
function cokSayfali(): { name: string; mimeType: string; buffer: Buffer } {
  const gec = process.env.E2E_GECICI ?? '.'
  mkdirSync(gec, { recursive: true })
  const yol = join(gec, 'uyd-cok-sayfa.xlsx')
  const betik = [
    'import json, sys, openpyxl',
    'v = json.loads(sys.argv[2])',
    'wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Siparisler"',
    '[ws.append(r) for r in v["s"]]',
    't = wb.create_sheet("Teklifler"); [t.append(r) for r in v["t"]]',
    'wb.create_sheet("Ozet"); wb.save(sys.argv[1])',
  ].join('\n')
  execFileSync(process.env.E2E_PYTHON ?? 'python', ['-c', betik, yol, JSON.stringify({ s: sip('E2E-PKS', 8), t: tek('E2E-PKT', 6) })])
  return {
    name: 'uyd-cok-sayfa.xlsx',
    mimeType: 'application/octet-stream',
    buffer: readFileSync(yol),
  }
}

const kart = (p: Page, id: string) => p.locator(`[data-testid=paket-kaynak][data-kaynak="${id}"]`)
const uygula = (p: Page) => p.getByRole('button', { name: /^Paketi uygula/ })

test.describe.configure({ mode: 'serial' })

// Tur 62-B (BORC B12): vaka sonunda (kırmızı da olsa) kendi yüklemelerinin yazdığı satırlar ve yükleme kayıtları silinir —
// ortak e2e DB'de kalmaz; tekrar koşusu ve sonraki dosyalar vaka öncesi veriyi görür (yöntem: yardimci.ts yuklemeleriSil).
let taban: YuklemeTabani | null = null
test.beforeEach(() => {
  taban = yuklemeTabani()
})
test.afterEach(() => {
  if (taban !== null) yuklemeleriSil(taban)
  taban = null
  execFileSync(process.env.E2E_PYTHON ?? 'python', [
    '-c',
    'import sqlite3, sys; c = sqlite3.connect(sys.argv[1]); c.execute("DELETE FROM companies WHERE code = ? AND id NOT IN (SELECT company_id FROM purchase_orders WHERE company_id IS NOT NULL) AND id NOT IN (SELECT company_id FROM quotes WHERE company_id IS NOT NULL)", (sys.argv[2],)); c.commit()',
    join(process.env.E2E_GECICI ?? '.', 'db', 'procurement.db'),
    FIRMA,
  ])
})

test('toplu içe aktarma: önizleme → tür onayı → çift tümünü yaz reddi → uygula → sonuç → bir kaynağı geri al', async ({ page }) => {
  test.setTimeout(240_000)
  // Tur 21-B: bu senaryo Mesaj 15 KAYNAK kartı yolunu korur (tür kümelemesi `turler` yanıttan çıkarılır → ekran bugünkü
  // kartları çizer; kapsam küçülmez). Tür kartı yolu gerçek sunucuyla aşağıdaki "tür kartı" senaryosunda.
  await page.route('**/api/import/paket**', async (r) => {
    const res = await r.fetch()
    const j = (await res.json().catch(() => null)) as Record<string, unknown> | null
    if (!j || typeof j !== 'object' || !('paket' in j) || !('turler' in j)) return r.fulfill({ response: res })
    delete j.turler
    return r.fulfill({ response: res, json: j })
  })
  await page.goto('/app/iceri-aktar')
  await page
    .getByLabel('bilgisayardan seçin')
    .setInputFiles([
      csv('uyd-siparis.csv', sip('E2E-PKA', 12)),
      csv('uyd-teklif.csv', tek('E2E-PTC', 5)),
      csv('uyd-ikinci.csv', sip('E2E-PKB', 4)),
      cokSayfali(),
      turkCsv('uyd-tr-excel.csv', 'E2E-PTR', 3),
    ])
  await expect(page.getByTestId('paket')).toBeVisible()
  // dosyalar teker teker eklenir; 5 dosya → 7 kaynak (çok sayfalı dosyanın 3 sayfası)
  await expect(page.getByTestId('paket-kaynak')).toHaveCount(7, {
    timeout: 90_000,
  })
  await expect(page.getByTestId('paket-alt-bar')).not.toContainText('sürüyor')
  await expect(kart(page, 'd4-s3')).toHaveAttribute('data-durum', 'atlandi')
  // noktalı virgüllü + BOM'lu Türkçe CSV sipariş olarak tanınır (eskiden puan 0, atlandı); kanıt Türkçe alan etiketiyle
  await expect(kart(page, 'd5-s1')).toHaveAttribute('data-durum', 'hazir')
  await expect(kart(page, 'd5-s1').getByRole('radio', { name: 'Sipariş' })).toHaveAttribute('aria-checked', 'true')
  await expect(kart(page, 'd5-s1')).toContainText('Sipariş No → Sipariş No')
  await expect(page.getByTestId('paket')).not.toContainText('order_no')
  await expect(page.getByTestId('paket-sira')).toContainText('Sipariş')
  const bekleyen = page.locator('[data-testid=paket-kaynak][data-durum=onay_bekler]')
  await expect(bekleyen).toHaveCount(2)
  await expect(uygula(page)).toBeDisabled()
  await expect(page.getByTestId('paket-alt-bar')).toContainText('2 kaynak kararınızı bekliyor.')
  await ekran(page, '1440-onizleme-onay-bekliyor')

  // 390 ve 820: tek sütun, yatay taşma yok
  await page.setViewportSize({ width: 390, height: 844 })
  await expect.poll(() => yatayTasma(page), { timeout: 5_000 }).toBe(0)
  await ekran(page, '390-onizleme')
  await page.setViewportSize({ width: 820, height: 1180 })
  await expect.poll(() => yatayTasma(page), { timeout: 5_000 }).toBe(0)
  await ekran(page, '820-onizleme')
  await page.setViewportSize({ width: 1440, height: 900 })

  // tür onayı: belirsiz iki teklif kaynağı "Teklif" olarak onaylanır
  for (const id of ['d2-s1', 'd4-s2']) await kart(page, id).getByRole('radio', { name: 'Teklif' }).click()
  await expect(bekleyen).toHaveCount(0)
  await expect(uygula(page)).toBeEnabled()
  await expect(uygula(page)).toHaveText('Paketi uygula (6 kaynak)')

  // aynı tür + ortak firmaya iki "Tümünü yaz": ön kontrol reddi, hiçbir şey yazılmaz, iki kart işaretli
  for (const id of ['d1-s1', 'd3-s1']) {
    await kart(page, id).getByRole('combobox').selectOption('replace')
    await kart(page, id).getByLabel('Anladım, silip yeniden yaz').check()
  }
  await uygula(page).click()
  const ret = page.getByTestId('paket-ret')
  await expect(ret).toContainText('Paket uygulanmadı · hiçbir şey yazılmadı')
  await expect(ret.getByRole('button', { name: 'Karta git' })).toHaveCount(2)
  await expect(kart(page, 'd1-s1').locator('.dui-card')).toHaveAttribute('data-tone', 'tehlike')
  await expect(page.getByTestId('paket-sonuc')).toHaveCount(0)
  await ekran(page, '1440-on-kontrol-reddi')

  // KAPI 2: tek "Tümünü yaz" → Paketi uygula önce dener, TEK onay penceresi (silinecek + firmalar); vazgeç
  await kart(page, 'd3-s1').getByRole('combobox').selectOption('merge')
  await uygula(page).click()
  const pencere = page.getByRole('dialog')
  await expect(pencere.getByTestId('replace-onay')).toContainText('silinecek')
  await expect(pencere).toContainText('Geri alınamaz değil: her kaynak kendi yedeğiyle ayrı geri alınır.')
  await ekran(page, '1440-tumunu-yaz-onay')
  await pencere.getByRole('button', { name: 'Vazgeç' }).click()
  await kart(page, 'd1-s1').getByRole('combobox').selectOption('merge')

  // uygula → sonuç: 6 kaynak, her biri ayrı yükleme kaydı + Geri al
  await uygula(page).click()
  const sonuc = page.getByTestId('paket-sonuc')
  await expect(sonuc).toHaveAttribute('data-durum', /^tamam/, {
    timeout: 120_000,
  })
  await expect(sonuc.getByTestId('sonuc-satir')).toHaveCount(6)
  await expect(sonuc.locator('[data-testid=sonuc-satir][data-durum=uygulandi]')).toHaveCount(6)
  // sıra sunucuda: siparişler önce, teklifler sonra
  const turler = await sonuc.locator('[data-testid=sonuc-satir] td:nth-child(3)').allTextContents()
  expect(turler).toEqual(['Sipariş', 'Sipariş', 'Sipariş', 'Sipariş', 'Teklif', 'Teklif'])
  await expect(sonuc).toContainText('Paket kimliği')
  await ekran(page, '1440-sonuc')
  await page.setViewportSize({ width: 390, height: 844 })
  await expect.poll(() => yatayTasma(page), { timeout: 5_000 }).toBe(0)
  await ekran(page, '390-sonuc')
  await page.setViewportSize({ width: 1440, height: 900 })

  // bir kaynağı geri al: Mesaj 38 (Tur 53 P3) — sonuç ekranında kaynak başına Geri al yok; tek giriş Ayarlar › Veri
  // bakımı › Yüklemeler ve yalnız SON yükleme (sunucu da zorlar). Paketin son yazdığı kaynak (teklif) geri alınır.
  await sonuc.getByTestId('yuklemelere-git').click()
  await expect(page).toHaveURL(/\/ayarlar\/veri\/yuklemeler/)
  const geriAlDugme = page.getByTestId('son-yuklemeler').getByTestId('yukleme-geri-al')
  await expect(geriAlDugme).toHaveCount(1)
  await geriAlDugme.click()
  await expect(page).toHaveURL(/\/ayarlar.*islem=geri_al.*run=\d+/)
  await page.getByRole('button', { name: 'Deneme sayımı' }).click()
  await page.getByRole('button', { name: 'Devam: yedek ve onay' }).click()
  const metin = (await page.locator('.dui-field').filter({ hasText: 'Yazılacak:' }).locator('.dui-num').first().textContent())?.trim() ?? ''
  expect(metin).not.toBe('')
  await page.getByLabel('Onaylamak için yükleme numarasını yazın').fill(metin)
  await page.getByRole('button', { name: /^Yüklemeyi geri al \(/ }).click()
  await expect(page.getByRole('button', { name: 'Veri yönetimine dön' })).toBeVisible({ timeout: 60_000 })
  // geri dönünce (geri al → Yüklemeler → içe aktarma) paket sonucu (oturum içi kayıt) yeniden açılır; diğer kaynaklar
  // yerinde, geri alınan kaynak işaretli (Tur 20-D)
  await page.goBack()
  await page.goBack()
  await expect(page).toHaveURL(/\/app\/iceri-aktar/)
  await expect(page.getByTestId('paket-sonuc')).toBeVisible()
  await expect(page.getByTestId('sonuc-satir')).toHaveCount(6)
  await expect(page.getByTestId('sonuc-satir').filter({ hasText: 'Geri alındı' })).toHaveCount(1)
})

test('paket halleri (ağ taklidi): hepsi atlandı · süre doldu · yarım paket (koyu)', async ({ page }) => {
  const atl = (id: string, sayfa: string, n: number) => ({
    kaynak: id,
    dosya_id: 'd1',
    dosya: 'uyd-ozet.xlsx',
    sayfa,
    sayfa_sirasi: n,
    sayfa_sayisi: 2,
    yukleme_belirteci: 'y',
    durum: 'atlandi',
    nedenler: ['Boş sayfa — veri satırı yok'],
    satir: 0,
    tur: null,
    esleme: null,
    kapi: null,
    baslik: null,
  })
  const hazir = {
    kaynak: 'd2-s1',
    dosya_id: 'd2',
    dosya: 'uyd-hazir.csv',
    sayfa: null,
    sayfa_sirasi: 1,
    sayfa_sayisi: 1,
    yukleme_belirteci: 'y2',
    durum: 'hazir',
    nedenler: [],
    satir: 4,
    tur: {
      veri_turu: 'orders',
      puan: 97,
      emin: true,
      uymuyor: false,
      kanit: ['Sipariş No var'],
      adaylar: [],
    },
    esleme: {
      veri_turu: 'orders',
      mapping: {
        order_no: 0,
        company_code: 1,
        supplier_name: 2,
        product_name: 3,
      },
      kaynagi: 'oneri',
      profil: null,
      eksik_zorunlu: [],
      tam: true,
      alan_sayisi: 4,
      sutun_sayisi: 4,
    },
    kapi: null,
    baslik: null,
  }
  let kaynaklar: unknown[] = [atl('d1-s1', 'Kapak', 1), atl('d1-s2', 'Pivot', 2)]
  let uygulaYaniti: { status: number; body: unknown } = {
    status: 410,
    body: { detail: 'Paket bulunamadı ya da süresi doldu' },
  }
  await page.route('**/api/import/paket**', async (r) => {
    const u = new URL(r.request().url())
    if (u.pathname.endsWith('/uygula'))
      return r.fulfill({
        status: uygulaYaniti.status,
        contentType: 'application/json',
        body: JSON.stringify(uygulaYaniti.body),
      })
    if (r.request().method() === 'DELETE')
      return r.fulfill({
        status: 200,
        contentType: 'application/json',
        body: '{"ok":true}',
      })
    const ds = [...new Set((kaynaklar as { dosya_id: string; dosya: string }[]).map((k) => `${k.dosya_id}|${k.dosya}`))].map((x) => {
      const [id, ad] = x.split('|')
      return {
        dosya_id: id,
        ad,
        hata: null,
        kaynaklar: (kaynaklar as { dosya_id: string; kaynak: string }[]).filter((k) => k.dosya_id === id).map((k) => k.kaynak),
      }
    })
    return r.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        paket: 'pk-t',
        dosyalar: ds,
        kaynaklar,
        sira: [],
        ozet: {},
        sure_sn: 900,
      }),
    })
  })
  await page.goto('/app/iceri-aktar')
  const f = (ad: string) => ({
    name: ad,
    mimeType: 'text/csv',
    buffer: Buffer.from('a,b\n1,2', 'utf-8'),
  })
  await page.getByLabel('bilgisayardan seçin').setInputFiles([f('uyd-ozet.xlsx'), f('uyd-ek.csv')])
  await expect(page.getByText(/Uygulanabilir kaynak yok/)).toBeVisible()
  await expect(uygula(page)).toBeDisabled()
  await ekran(page, '1280-hepsi-atlandi')

  // süre doldu: yeni seçimle tek hazır kaynak → uygula 410
  kaynaklar = [hazir]
  await page.getByRole('button', { name: 'Tümünü temizle' }).click()
  await expect(page.getByTestId('paket-bos')).toBeVisible()
  await ekran(page, '1280-bos')
  await page
    .getByTestId('paket-bos')
    .getByLabel('Dosya seç')
    .setInputFiles([f('uyd-hazir.csv')])
  await expect(uygula(page)).toBeEnabled()
  await uygula(page).click()
  await expect(page.getByTestId('paket-sure')).toContainText('Paketin süresi doldu')
  await ekran(page, '1280-sure-doldu')

  // yarım paket, koyu tema
  await page.evaluate(() => (document.documentElement.dataset.tema = 'koyu'))
  await page.getByLabel('Pakete dosya ekle').setInputFiles([f('uyd-hazir.csv')])
  await expect(uygula(page)).toBeEnabled()
  uygulaYaniti = {
    status: 200,
    body: {
      ok: false,
      durum: 'yarim',
      metin: 'yarım',
      paket_kimligi: 'pk-yarim',
      dry_run: false,
      kaynaklar: [
        {
          kaynak: 'd2-s1',
          dosya: 'uyd-hazir.csv',
          sayfa: null,
          veri_turu: 'orders',
          sira: 1,
          mode: 'merge',
          durum: 'uygulandi',
          import_run_id: 991,
          inserted: 4,
          updated: 0,
          skipped: 0,
          hata_sayisi: 0,
          yedek: 'yedek-e2e.db',
        },
        {
          kaynak: 'd9-s1',
          dosya: 'uyd-bozuk.csv',
          sayfa: null,
          veri_turu: 'orders',
          sira: 2,
          mode: 'merge',
          durum: 'hata',
          hata: { kaynak: 'd9-s1', http: 409, mesaj: 'Bakım kapısı meşgul' },
        },
        {
          kaynak: 'd9-s2',
          dosya: 'uyd-son.csv',
          sayfa: null,
          veri_turu: 'quotes',
          sira: 3,
          mode: 'merge',
          durum: 'yapilmadi',
        },
      ],
      hata: { kaynak: 'd9-s1', http: 409, mesaj: 'Bakım kapısı meşgul' },
      uyarilar: [],
      geri_alinabilir: [{ kaynak: 'd2-s1', import_run_id: 991 }],
    },
  }
  await uygula(page).click()
  const s = page.getByTestId('paket-sonuc')
  await expect(s).toHaveAttribute('data-durum', 'yarim')
  // Tur 53 P3 (Mesaj 38): "Uygulananı geri al" kısayolu yerine tek giriş — Yüklemeler’de geri al
  await expect(s.getByRole('button', { name: 'Yüklemeler’de geri al' })).toBeVisible()
  await expect(s).toContainText('HTTP 409')
  await ekran(page, '1280-koyu-yarim')
  await page.setViewportSize({ width: 390, height: 844 })
  await expect.poll(() => yatayTasma(page), { timeout: 5_000 }).toBe(0)
  await ekran(page, '390-koyu-yarim')
})

test('tür kartı (Tur 21-B): 4 dosya / 2 tür → tek kart + mükerrer seçimi → uygula → dosya başı mükerrer sonucu', async ({ page }) => {
  test.setTimeout(240_000)
  await page.goto('/app/iceri-aktar')
  // iki sipariş dosyası aynı sütunlu; ikincisi birincinin ilk 4 siparişini tekrarlar (dosyalar arası mükerrer) + iki teklif dosyası
  await page
    .getByLabel('bilgisayardan seçin')
    .setInputFiles([
      csv('uyd-t21-sip-a.csv', sip('E2E-T21', 6)),
      csv('uyd-t21-sip-b.csv', sip('E2E-T21', 4)),
      csv('uyd-t21-tek-a.csv', tek('E2E-T21Q', 3)),
      csv('uyd-t21-tek-b.csv', tek('E2E-T21R', 2)),
    ])
  await expect(page.getByTestId('paket')).toBeVisible()
  const turKart = (vt: string) => page.locator(`[data-testid=paket-tur][data-tur="${vt}"]`)
  await expect(page.getByTestId('paket-tur')).toHaveCount(2, {
    timeout: 90_000,
  })
  await expect(page.getByTestId('paket-alt-bar')).not.toContainText('sürüyor')
  await expect(page.getByTestId('paket-kaynak')).toHaveCount(0)
  await expect(page.getByTestId('paket-ozet')).toContainText('4 dosya · 2 tür')
  const sipKart = turKart('orders')
  await expect(sipKart).toContainText('2 dosya · 10 satır')
  // mükerrer: kimlik (firma + sipariş no) eşli → kesin; dosyalar arasında 4
  const muk = sipKart.getByTestId('tur-mukerrer')
  await expect(muk).toContainText('kesin tekrar')
  await expect(muk).toContainText('dosyalar arasında 4')
  await expect(muk.getByTestId('mukerrer-ornek').first()).toContainText('uyd-t21-sip-b.csv')
  await muk.getByRole('radio', { name: 'Güncelle' }).click()
  await muk.getByRole('radio', { name: 'Atla' }).click()
  await expect(muk.getByRole('radio', { name: 'Atla' })).toHaveAttribute('aria-checked', 'true')
  // teklif türü belirsizse türde bir kez onaylanır
  const onayla = turKart('quotes').getByRole('button', {
    name: 'Teklif olarak onayla',
  })
  if (await onayla.isVisible()) await onayla.click()
  await sipKart.getByRole('button', { name: /Dosyaları göster/ }).click()
  await expect(sipKart.getByTestId('tur-dosya')).toHaveCount(2)
  await expect(uygula(page)).toBeEnabled()
  await expect(uygula(page)).toHaveText('Paketi uygula (4 dosya · 2 tür)')
  await ekran(page, '21b-1440-tur-karti')
  await sipKart.getByRole('button', { name: 'Dosyaları gizle' }).click()
  await page.setViewportSize({ width: 390, height: 844 })
  await expect.poll(() => yatayTasma(page), { timeout: 5_000 }).toBe(0)
  await ekran(page, '21b-390-tur-karti')
  // telefonda dosya listesi alt sayfada, satır yığını
  await sipKart.getByRole('button', { name: /Dosyaları göster/ }).click()
  const sayfa = page.getByRole('dialog')
  await expect(sayfa.getByTestId('tur-dosya')).toHaveCount(2)
  await expect
    .poll(() => sayfa.evaluate((e) => e.scrollWidth - e.clientWidth), {
      timeout: 5_000,
    })
    .toBeLessThanOrEqual(0)
  await ekran(page, '21b-390-dosya-sayfasi')
  await sayfa.getByRole('button', { name: 'Kapat' }).click()
  await page.setViewportSize({ width: 1440, height: 900 })

  await uygula(page).click()
  const sonuc = page.getByTestId('paket-sonuc')
  await expect(sonuc).toHaveAttribute('data-durum', /^tamam/, {
    timeout: 120_000,
  })
  await expect(sonuc.locator('[data-testid=sonuc-satir][data-durum=uygulandi]')).toHaveCount(4)
  // dosya başı: N yazıldı · M mükerrer atlandı (ikinci sipariş dosyasının 4 satırı birincide var → atlandı)
  const b = sonuc.locator('[data-testid=sonuc-satir]').filter({ hasText: 'uyd-t21-sip-b.csv' })
  await expect(b).toContainText('4 mükerrer atlandı')
  await expect(sonuc.locator('[data-testid=sonuc-satir]').filter({ hasText: 'uyd-t21-sip-a.csv' })).toContainText('0 mükerrer atlandı')
  // Tur 53 P3 (Mesaj 38, BİLEREK): "Türdeki tümünü geri al" kalktı — geri alma tek giriş, Yüklemeler (yalnız son yükleme)
  await expect(sonuc.getByRole('button', { name: /Türdeki tümünü geri al/ })).toHaveCount(0)
  await expect(sonuc.getByRole('button', { name: 'Yüklemeler’de geri al' })).toBeVisible()
  await ekran(page, '21b-1440-sonuc')
  await page.setViewportSize({ width: 390, height: 844 })
  await expect.poll(() => yatayTasma(page), { timeout: 5_000 }).toBe(0)
  await ekran(page, '21b-390-sonuc')
  await page.setViewportSize({ width: 1440, height: 900 })
})
