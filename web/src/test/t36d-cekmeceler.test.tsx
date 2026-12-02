/** Tur 36-D — Kişi · Karşılaştır · Teklif grubu · Bulgu · Yükleme çekmeceleri (Mesaj 25 r2). Uydurma veri. */
import { describe, expect, it } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler } from './harness'
import { splitTabs } from '../ui'
import { kisiSekmeleri, kisiSeridi } from '../pages/ekip/KisiCekmece'
import type { KisiDetayi, KpiTanim } from '../pages/ekip/ekipVeri'
import { bulguSeridi, parseBulgular, KANIT_SAYFA } from '../pages/BulgularPage'
import { grupSekmeleri, parseGroup } from '../pages/TekliflerPage'
import { karsilastirSeridi, kimUcuzSayimi, KARSILASTIR_SEKME } from '../drawer/KarsilastirCekmece'
import { parseKarsilastirma } from '../pages/secim/veri'
import { yuklemeSekmeleri, yuklemeSeridi } from '../pages/iceriAktar/YuklemeGecmisi'
import { parseRunDetay } from '../pages/iceriAktar/gecmis'

const kaynak = (yol: string) => readFileSync(resolve(__dirname, '..', yol), 'utf8')

// ── Kişi ──────────────────────────────────────────────────────────────────────
const TANIM: KpiTanim[] = [
  { anahtar: 'dongu', ad: 'Döngü süresi', birim: 'gün', tanim: 'talep→sipariş', durum: 'hazir', gerekli_alan: null } as unknown as KpiTanim,
  { anahtar: 'tam', ad: 'Zamanında ve tam', birim: '%', tanim: 'OTIF', durum: 'veri_yok', gerekli_alan: 'teslim durumu' } as unknown as KpiTanim,
]
const KISI = {
  kisi_id: 'k1',
  bulundu: true,
  rol: 'satinalmaci',
  ad: 'Uyd Kişi',
  yazimlar: [],
  roller: {},
  az_veri: false,
  n: 501,
  ozet: {
    kpi: { dongu: { deger: 9.4, n: 400, ekip_medyan: 6.5, konum: 'ust' }, tam: { deger: null, n: 0, ekip_medyan: null } },
    trend: [{ ay: '2026-01', adet: 3, tutar_tl: 100 }, { ay: '2026-02', adet: 5, tutar_tl: null }],
    ekip_trend: [{ ay: '2026-01', adet: 2, tutar_tl: 80 }, { ay: '2026-02', adet: 4, tutar_tl: null }],
    sparkline_aylari: ['2026-01', '2026-02'],
    medyan_cizgisi: true,
    hacim_adet: 501,
    hacim_tutar_tl: null,
  },
  isler: { satirlar: [], toplam: 501, sayfa: 1, sayfa_boyu: 50 },
  surec: null,
  portfoy: { birim: 'TL', gruplar: [], tedarikciler: [{ tedarikci: 'T1', tedarikci_id: 1, tutar_tl: 5, pay_pct: 100 }], tedarikci_toplam: 28, fark_pct: null, esik_pct: 30, portfoy_farki: false, benzer_kisi_sayisi: 0, tanim: '' },
} as unknown as KisiDetayi

describe('Kişi çekmecesi (m25-kisi-r)', () => {
  it('sekmeler: Özet · 12 ay · İşler (gerçek toplam) · Portföy (tam tedarikçi toplamı) · Süreç', () => {
    const s = kisiSekmeleri(KISI)
    expect(s.map((x) => x.label)).toEqual(['Özet', '12 ay', 'İşler', 'Portföy', 'Süreç'])
    expect(s.find((x) => x.key === 'isler')?.count).toBe(501)
    expect(s.find((x) => x.key === 'portfoy')?.count).toBe(28) // ilk 10 değil, sunucunun toplamı
    expect(kisiSekmeleri(undefined).every((x) => x.count === null || x.count === undefined)).toBe(true) // sayı uydurulmaz
  })
  it('üst şerit: tutar yoksa "veri yok" (0 değil); sipariş sparkline; KPI alt satırında ekip medyanı', () => {
    const s = kisiSeridi(KISI, 'satinalmaci', TANIM)
    expect(s.find((x) => x.key === 'tutar')?.value).toBeNull()
    expect(s.find((x) => x.key === 'hacim')?.spark).toEqual([3, 5])
    expect(s.find((x) => x.key === 'dongu')?.sub).toBe('ekip medyanı 6,5')
    expect(s.find((x) => x.key === 'tam')?.value).toBeNull()
  })
  it('420 px: 5 sekme sığmaz → "Diğer" menüsüne iner, açık sekme görünür kalır', () => {
    const items = kisiSekmeleri(KISI).map((x) => ({ key: x.key, label: x.label, count: x.count }))
    const r = splitTabs(items, 'surec', 300)
    expect(r.overflow.length).toBeGreaterThan(0)
    expect(r.visible.map((x) => x.key)).toContain('surec')
  })
  it('kaynak: ham dui-ptable yok; İşler Toplamlı liste + onNearEnd yolu; bağlantılar Varlık bağlantısı', () => {
    const src = kaynak('pages/ekip/KisiCekmece.tsx')
    expect(src).not.toMatch(/dui-ptable/)
    expect(src).not.toMatch(/LinkButton/)
    expect(src).toMatch(/<(Filtreli)?TotalList/) // Mesaj 30 G3: filtreli toplamlı liste de TotalList çizer
    expect(src).toMatch(/ekip_trend/)
  })
})

// ── Bulgu ─────────────────────────────────────────────────────────────────────
const satir = (i: number) => ({ ad: `Kayıt ${i}`, alt: 'Ted', deger: `${i}`, tutar_try: 1000 - i, cekmece: { kind: 'kalem', id: i + 1 } })
const BULGU = {
  items: [
    {
      kural: 'son-alim-pahali', alan: 'Fiyat', baslik: 'Son alıma göre pahalı', olcu: 'fazla ödeme', grup: 'firsat', hedef: '/analizler/fiyat', hedef_ad: 'Fiyat',
      hesap: 'bulgu', neden: null, sayi: 45, birim: 'kalem', alt: 'alt metin', tutar_try: 9000, kur_yok: 2, haric: [], tanim: 'tanım', not: null,
      kanit: { sutunlar: ['Kayıt', 'Değer', 'TRY'], satirlar: Array.from({ length: 20 }, (_, i) => satir(i)), toplam: 45, liste: 45, kesik: null },
      durum: 'acik', atanan: null, kapanis_nedeni: null,
    },
  ],
  sayac: { bulgu: 1, acik: 1, bana_atanan: 0, isaretli: 0, kapatilan: 0 },
  basis: { yazabilir: true, kisitli: false, nedenler: {}, erp: "ERP'ye hiçbir şey yazılmaz." },
}

function bulguSunucu(): { handler: Handler; kanitIstekleri: URL[] } {
  const kanitIstekleri: URL[] = []
  const handler: Handler = (url) => {
    switch (url.pathname) {
      case '/api/auth/me':
        return { status: 200, body: ADMIN }
      case '/api/analytics/companies':
        return { status: 200, body: COMPANIES }
      case '/api/bulgular/':
        return { status: 200, body: BULGU }
      case '/api/bulgular/gecmis':
        return { status: 200, body: { rows: [] } }
      case '/api/bulgular/kanit': {
        kanitIstekleri.push(url)
        const sayfa = Number(url.searchParams.get('sayfa'))
        const boy = Number(url.searchParams.get('sayfa_boyu'))
        const tum = Array.from({ length: 45 }, (_, i) => satir(i))
        return { status: 200, body: { satirlar: tum.slice((sayfa - 1) * boy, sayfa * boy), toplam: 45, liste: 45 } }
      }
    }
    return undefined
  }
  return { handler, kanitIstekleri }
}

describe('Bulgu çekmecesi (m25-bulgu-r)', () => {
  it('sekmeler Kanıt · Kayıtlar (gerçek toplam) · Geçmiş; Kanıt: üst şerit + kanıt çubukları + Eylem + sekme dizini', async () => {
    mockServer(bulguSunucu().handler)
    renderApp('/bulgular?bulgu=son-alim-pahali')
    const cek = await screen.findByRole('dialog')
    const tabs = within(cek).getByRole('tablist', { name: 'Bulgu sekmeleri' })
    expect(within(tabs).getAllByRole('tab').map((t) => t.textContent?.replace(/[\d.]/g, '').trim())).toEqual(['Kanıt', 'Kayıtlar', 'Geçmiş'])
    expect(within(tabs).getByRole('tab', { name: /^Kayıtlar/ })).toHaveTextContent('45')
    expect(within(cek).getByRole('group', { name: 'Bulgu şeridi' })).toBeTruthy()
    expect(within(cek).getByRole('group', { name: 'En büyük kanıt kayıtları' })).toBeTruthy()
    expect(within(cek).getByRole('button', { name: 'Ata' })).toBeTruthy() // Eylem
    expect(within(cek).getByText('Sekmelerde')).toBeTruthy()
  })
  it('Kayıtlar: ilk 20 sessiz kesilmez — sonraki sayfa /api/bulgular/kanit?sayfa=2 ile, toplam başlıkta', async () => {
    const s = bulguSunucu()
    mockServer(s.handler)
    renderApp('/bulgular?bulgu=son-alim-pahali')
    const cek = await screen.findByRole('dialog')
    fireEvent.click(within(cek).getByRole('tab', { name: /^Kayıtlar/ }))
    const liste = await within(cek).findByTestId('bulgu-kayitlar')
    // toplam başlıkta ve (Mesaj 30 yayma) tablo filtresi şeridinde de: "20 / 45" iki yerde
    expect(within(liste).getAllByText('45', { exact: false }).length).toBeGreaterThanOrEqual(1)
    expect(within(liste).getByTestId('tablo-ozet').textContent).toMatch(/45/)
    // sona kaydırma (onNearEnd) yerine: liste sonuna gelindi sayılır → TotalList onLoadMore
    const kap = liste.querySelector('.dui-tlist__scroll') as HTMLElement
    Object.defineProperty(kap, 'clientHeight', { configurable: true, value: 400 })
    Object.defineProperty(kap, 'scrollHeight', { configurable: true, value: 400 })
    fireEvent.scroll(kap)
    await waitFor(() => expect(s.kanitIstekleri.length).toBeGreaterThan(0))
    const ilk = s.kanitIstekleri[0]!
    expect(ilk.searchParams.get('kural')).toBe('son-alim-pahali')
    expect(ilk.searchParams.get('sayfa')).toBe('2')
    expect(ilk.searchParams.get('sayfa_boyu')).toBe(String(KANIT_SAYFA))
  })
  it('üst şerit: tutar yoksa "veri yok"; kur yok dikkat işareti; kısıtlı görünümde durum yok', () => {
    const b = parseBulgular({ ...BULGU, items: [{ ...BULGU.items[0], tutar_try: null }] })!.items[0]!
    const s = bulguSeridi(b, { kisitli: true })
    expect(s.find((x) => x.key === 'etki')?.value).toBeNull()
    expect(s.find((x) => x.key === 'kuryok')?.mark).toBe('dikkat')
    expect(s.some((x) => x.key === 'durum')).toBe(false)
  })
})

// ── Karşılaştır ───────────────────────────────────────────────────────────────
const h = (deger: number | null, isaret: string | null = null) => ({ deger, dayanak: 'son alım', isaret })
const KARS = parseKarsilastirma({
  tur: 'tedarikci',
  sutunlar: [{ id: 1, baslik: 'Uyd A' }, { id: 2, baslik: 'Uyd B' }],
  satirlar: [],
  ortak_urunler: {
    hepsinde: 3, en_az_iki: 3, ciftler: [{ a: 1, b: 2, ortak_urun: 3 }], toplam_satir: 3, ilk_gosterilen: 50,
    satirlar: [
      { urun_id: 1, urun: 'P1', para_birimi: 'TRY', birim: 'KG', satan: 2, fiyatlar: [h(1, 'en_iyi'), h(2, 'en_kotu')] },
      { urun_id: 2, urun: 'P2', para_birimi: 'TRY', birim: 'KG', satan: 2, fiyatlar: [h(3, 'en_kotu'), h(2, 'en_iyi')] },
      { urun_id: 3, urun: 'P3', para_birimi: 'TRY', birim: 'KG', satan: 2, fiyatlar: [h(2, 'en_iyi'), h(2, 'en_iyi')] },
    ],
  },
  basis: {},
})!

describe('Karşılaştır çekmecesi (m25-karsilastir-r)', () => {
  it('tedarikçi sekmeleri Özet · Fiyat · Ortak ürünler', () => {
    expect(KARSILASTIR_SEKME.tedarikci.map((x) => x.label)).toEqual(['Özet', 'Fiyat', 'Ortak ürünler'])
  })
  it('kim ucuz: sunucu işaretinin sayımı (hesap yok); eşit ayrı', () => {
    expect(kimUcuzSayimi(KARS)).toEqual({ ucuz: [1, 1], esit: 1, toplam: 3 })
    const s = karsilastirSeridi(KARS)
    expect(s.find((x) => x.key === 'satir')?.value).toBe('3')
  })
  it('kaynak: ortak ürün 50 sınırı yok; matris tablo (ilk sütun sabit, yatay kaydırma)', () => {
    const src = kaynak('drawer/KarsilastirCekmece.tsx')
    expect(src).not.toMatch(/ORTAK_ILK|slice\(0, 50\)/)
    expect(src).toMatch(/matrix/)
  })
})

// ── Teklif grubu ──────────────────────────────────────────────────────────────
describe('Teklif grubu çekmecesi (m25-teklif-grubu-r)', () => {
  it('sekmeler Özet · Teklifler · Ticari şartlar · Kalemler · Bağlı siparişler; sayılar yanıttan (m29a: Koşullar → Ticari şartlar)', () => {
    const g = parseGroup({ key: 'k', quote_count: 4, winner: { supplier_name: 'A', quote_price: 2, order_ids: [7, 8], order_nos: ['S7', 'S8'] } })
    const s = grupSekmeleri(g, 4)
    expect(s.map((x) => x.label)).toEqual(['Özet', 'Teklifler', 'Ticari şartlar', 'Kalemler', 'Bağlı siparişler'])
    expect(s.find((x) => x.key === 'siparisler')?.count).toBe(2)
    expect(grupSekmeleri(null, null).every((x) => x.count === null || x.count === undefined)).toBe(true)
  })
  it('ekran: tedarikçi adı Varlık bağlantısı, Ticari şartlar gerekçeyi ERP notundan yazar', async () => {
    mockServer((url) => {
      if (url.pathname === '/api/auth/me') return { status: 200, body: ADMIN }
      if (url.pathname === '/api/quotes/comparisons/K1')
        return {
          status: 200,
          body: {
            group: { key: 'K1', product_code: 'UYD-1', product_name: 'Uyd Ürün', product_id: 5, currency: 'TRY', quote_count: 2, supplier_count: 2, min_price: 10, overpaid: 20, overpaid_status: 'computed', winner: { supplier_name: 'Uyd Kazanan', quote_price: 12, order_ids: [9], order_nos: ['S9'] } },
            quotes: [
              { id: 1, supplier_id: 3, supplier_name: 'Uyd Kazanan', price: 12, currency: 'TRY', is_winner: true, is_lowest: false, excluded_reason: null, notes: 'Uyd teslim hızı nedeniyle' },
              { id: 2, supplier_id: 4, supplier_name: 'Uyd Ucuz', price: 10, currency: 'TRY', is_winner: false, is_lowest: true, excluded_reason: null },
            ],
            basis: {},
          },
        }
      return undefined
    })
    renderApp('/teklifler?grup=K1')
    const cek = await screen.findByTestId('teklif-grubu')
    expect(within(cek).getByRole('group', { name: 'Teklif fiyatları' })).toBeTruthy()
    // DENETIM-36D B3: seçim gerekçesi = kazanan teklifin ERP notu (quotes.notes); yanlış "içeri aktarılmıyor" metni yok
    fireEvent.click(screen.getByRole('tab', { name: /^Ticari şartlar/ }))
    expect((await screen.findByTestId('grup-secim-notu')).textContent).toBe('Uyd teslim hızı nedeniyle')
    expect(screen.queryByText(/alan içeri aktarılmıyor/)).toBeNull()
    fireEvent.click(screen.getByRole('tab', { name: /^Teklifler/ }))
    fireEvent.click(await screen.findByRole('button', { name: 'Uyd Ucuz' }))
    await waitFor(() => expect(screen.getByTestId('location').textContent).toMatch(/tedarikci(%3A|:)4/))
  })
})

// ── Yükleme ───────────────────────────────────────────────────────────────────
describe('Yükleme çekmecesi (m25-yukleme-r)', () => {
  const d = parseRunDetay({ id: 41, data_type: 'orders', satir: 100, eklenen: 10, guncellenen: null, atlanan: 3, hata: 0, esleme: { mapping: { order_no: 0, tutar: 1 } } })!
  it('sekmeler Özet · Değişenler · Yeni · Yeni tedarikçiler · Atlanan · Eşleme; sayılar kayıttan', () => {
    const s = yuklemeSekmeleri(d)
    expect(s.map((x) => x.label)).toEqual(['Özet', 'Değişenler', 'Yeni', 'Yeni tedarikçiler', 'Atlanan', 'Eşleme'])
    expect(s.find((x) => x.key === 'yeni')?.count).toBe(10)
    expect(s.find((x) => x.key === 'yeni-tedarikci')?.count ?? null).toBeNull() // sayı uydurulmaz
    expect(s.find((x) => x.key === 'atlanan')?.count).toBe(3)
  })
  it('üst şerit: bilinmeyen güncellenen "veri yok" (0 değil); atlanan dikkat işareti', () => {
    const s = yuklemeSeridi(d)
    expect(s.find((x) => x.key === 'guncel')?.value).toBeNull()
    expect(s.find((x) => x.key === 'atlanan')?.mark).toBe('dikkat')
  })
  it('kaynak: çekmece eşleme tablosu Denk UI tablo (ham dui-ptable değil)', () => {
    const src = kaynak('pages/iceriAktar/YuklemeGecmisi.tsx')
    expect(src).toMatch(/<FiltreliDataTable tablo="yukleme-esleme" rows={esli}.*label="Kayıtlı eşleme"/)
    expect(src).not.toMatch(/<table className="dui-ptable" aria-label="Kayıtlı eşleme"/)
  })
})

describe('Tur 36-D2 · DENETIM-36D Ş2 + talep bağlantısı', () => {
  it('Yükleme › Yeni / Yeni tedarikçiler: salt-okur uçtan Toplamlı liste, kesik nedeni görünür', async () => {
    const s = mockServer((url) => {
      if (url.pathname === '/api/auth/me') return { status: 200, body: ADMIN }
      if (url.pathname === '/api/import/runs/41/yeniler') {
        const ted = url.searchParams.get('tur') === 'tedarikci'
        return {
          status: 200,
          body: ted
            ? { tablo: 'purchase_orders', satirlar: [{ tedarikci_id: 7, ad: 'Uyd Yeni Ted', kayit: 2 }], toplam: 1, kesik: null, neden: null, tanim: 'tanım' }
            : { tablo: 'purchase_orders', satirlar: [{ kimlik: 9, no: 'UYD-YENI-1', tarih: '2026-02-01', firma: 'Uyd Firma', tedarikci_id: 7, tedarikci: 'Uyd Yeni Ted' }], toplam: 1, kesik: '1 tanesi sonraki bir yüklemede güncellendi', neden: null, tanim: 'tanım' },
        }
      }
      if (url.pathname === '/api/import/runs/41') return { status: 200, body: { id: 41, data_type: 'orders', satir: 3, eklenen: 2, guncellenen: 0, atlanan: 0, hata: 0 } }
      if (url.pathname === '/api/import/runs') return { status: 200, body: { kayitlar: [], toplam: 0 } }
      return undefined
    })
    renderApp('/iceri-aktar?sekme=gecmis&yukleme=41')
    const tabs = await screen.findByRole('tablist', { name: 'Yükleme sekmeleri' })
    fireEvent.click(within(tabs).getByRole('tab', { name: /^Yeni\b(?! ted)/ }))
    const yeni = await screen.findByTestId('yukleme-yeni')
    expect(await within(yeni).findByText('UYD-YENI-1')).toBeTruthy()
    expect(within(yeni).getByText(/sonraki bir yüklemede güncellendi/)).toBeTruthy()
    fireEvent.click(within(tabs).getByRole('tab', { name: /Yeni tedarikçiler/ }))
    const ted = await screen.findByTestId('yukleme-yeni-tedarikci')
    expect(await within(ted).findByText('Uyd Yeni Ted')).toBeTruthy()
    expect(s.calls.some((c) => c.path === '/api/import/runs/41/yeniler')).toBe(true)
  })
  it('kaynak: Kişi › İşler talep no → talep çekmecesi (tür "talep", kimlik); tür yoksa düz metin', () => {
    const src = kaynak('pages/ekip/KisiCekmece.tsx')
    expect(src).toMatch(/open\(\{ kind: TALEP_TURU, id: s\.kimlik \}\)/)
    expect(src).toMatch(/includes\('talep'\)/)
  })
})
