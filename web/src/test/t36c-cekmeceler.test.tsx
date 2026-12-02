import { describe, expect, it } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { ADMIN, KPIS, mockServer, renderApp } from './harness'
import { cekmeceTanimi, CEKMECE_TANIMLARI } from '../drawer/DrawerBody'
import { cekmeceListeAdresi, yonetici } from '../drawer/cekmeceYoneticisi'
import { OverflowTabs } from '../ui'

/**
 * Tur 36-C — Mesaj 25 r2: Tedarikçi · Ürün · Firma çekmeceleri yeni sekme tanımıyla (K1–K8). Fixture UYDURMA.
 * Her sekme: tek soru + görsel; listeler "yüklenen / GERÇEK toplam" (sessiz kesme yok); varlıklar bağlantı; 420'de Diğer.
 */
type Res = { status: number; body?: unknown }
const ok = (body: unknown): Res => ({ status: 200, body })
const loc = () => decodeURIComponent(screen.getByTestId('location').textContent ?? '')

const URUN_TOPLAM = 47
const SIPARIS_TOPLAM = 45
const TED_TOPLAM = 33
const urun = (i: number) => ({ product_id: 1000 + i, name: `Deneme ürün ${i}`, total: 10_000 - i, cnt: 2, missing_rate_items: 0 })
const siparis = (i: number) => ({ id: 500 + i, order_no: `PO-T-${i}`, supplier_id: 45, supplier_name: 'Ted Deneme', company_code: 'DF', approval_date: '2026-03-01', donem_tarihi: '2026-03-01', total_try: 1000 + i, item_count: 1 })
const tedSatir = (i: number) => ({ id: 600 + i, name: `Firma ted ${i}`, total_spend: 9000 - i * 10, share: 10 - i * 0.1, order_count: 3 })

const TEDARIKCI = {
  supplier: { id: 45, name: 'Ted Deneme' },
  company_breakdown: [
    { company_id: 3, company_name: 'Deneme Firma', order_count: 30, total_spend: 5000, otif_pct: 80, missing_delivery_status: 4, missing_rate_items: 2, last_order_date: '2026-05-02' },
    { company_id: 5, company_name: 'Öbür Firma', order_count: 2, total_spend: 100, otif_pct: null, missing_delivery_status: 1, missing_rate_items: 0, last_order_date: '2025-11-20' },
  ],
  top_products: Array.from({ length: 10 }, (_, i) => urun(i)),
  top_products_total: URUN_TOPLAM,
  monthly_trend: [
    { month: '2026-04', total_spend: 1000, order_count: 2 },
    { month: '2024-09', total_spend: 700, order_count: 1 },
  ],
  spend_by_year: [
    { year: '2025', total: 2000, missing_rate_items: 0 },
    { year: '2026', total: 3100, missing_rate_items: 2 },
  ],
  lead_times: { avg_order_to_stock: 12, avg_order_to_invoice: 20, tutarsiz_tarih: { order_to_stock: 3, order_to_invoice: 1 } },
  total_spend: 5100,
  basis: { missing_rate_items: 2, item_count: 60, reference_date: '2026-05-02' },
}
const ZENGINLIK = {
  supplier_id: 45,
  cuzdan_payi: { durum: 'hesaplandi', satirlar: [{ grup_id: 10, grup: 'Deneme Grup', pay_pct: 71, harcama_try: 3000, grup_harcama_try: 4225, alternatif_tedarikci: 3 }], kategorisiz_kalem: 0, kural: 'k' },
  kardes: { durum: 'hesaplanamaz', neden: 'aynı ürünü en az 2 firma bu tedarikçiden almadı' },
}
const URUN = {
  product: { id: 77, name: 'Deneme vida', code: 'DV-1', category_id: 13, category_name: 'Deneme Alt' },
  abc_class: 'A',
  spend_by_year: [
    { year: '2025', total_spend: 1000, order_count: 3 },
    { year: '2026', total_spend: 2000, order_count: 4 },
  ],
  supplier_comparison: [
    { supplier_id: 45, supplier_name: 'Ted Deneme', currency: 'TRY', order_count: 4, total_spend: 2000, min_price: 4, max_price: 6, avg_price: 5, avg_lead_days: 12, last_order_date: '2026-04-01', otif_pct: 90 },
    { supplier_id: 46, supplier_name: 'Rakip Deneme', currency: 'TRY', order_count: 2, total_spend: 800, min_price: 3.5, max_price: 4.5, avg_price: 4, avg_lead_days: null, last_order_date: '2026-02-01', otif_pct: null },
  ],
  recent_orders: [],
  basis: {},
}
const alim = (k: number, t: string, f: number, sid: number, ad: string) => ({ kalem_id: k, tarih: t, fiyat: f, miktar: 10, tedarikci_id: sid, tedarikci: ad, sinif: 'temiz' })
const SON_ALIM = { kalem_id: 3, tarih: '2026-04-01', tedarikci_id: 45, tedarikci: 'Ted Deneme', fiyat: 5.5, para_birimi: 'TRY', birim: 'AD', sinif: 'temiz', ayni_gun: 1, durum: 'hesaplandi', neden: null, pct: 37.5, ton: 'kotu', onceki_fiyat: 4, onceki_tarih: '2026-02-01', onceki_ayni_gun: 1 }
const FIYAT = {
  seriler: [
    {
      anahtar: 'DF|TRY|AD',
      firma: 'DF',
      para_birimi: 'TRY',
      birim: 'AD',
      grafik: true,
      ozet: { alim: 3, olcekte: 3, agirlikli_ort: 4.5, son: { tarih: '2026-04-01', fiyat: 5.5, durum: 'hesaplandi', pct: 10, ton: 'kotu' }, son_alim: SON_ALIM },
      // karar 2026-10-04: her satır bir alım (sunucu alim_degisimleri), yeniden eskiye
      son_alimlar: [SON_ALIM, { ...SON_ALIM, kalem_id: 2, tarih: '2026-02-01', fiyat: 4, tedarikci_id: 46, tedarikci: 'Rakip Deneme', pct: -20, ton: 'iyi', onceki_fiyat: 5, onceki_tarih: '2026-01-10' }, { ...SON_ALIM, kalem_id: 1, tarih: '2026-01-10', fiyat: 5, pct: null, ton: null, durum: 'ilk_alim', neden: 'ilk alım · önceki yok', onceki_fiyat: null, onceki_tarih: null }],
      alimlar: [alim(1, '2026-01-10', 5, 45, 'Ted Deneme'), alim(2, '2026-02-01', 4, 46, 'Rakip Deneme'), alim(3, '2026-04-01', 5.5, 45, 'Ted Deneme')],
      gunler: [],
      degisim: [{ tarih: '2026-04-01', fiyat: 5.5, durum: 'hesaplandi', pct: 10, ton: 'kotu' }],
      aylik: [
        { ay: '2026-01', fiyat: 5, alim: 1 },
        { ay: '2026-02', fiyat: 4, alim: 1 },
        { ay: '2026-04', fiyat: 5.5, alim: 1 },
      ],
      tedarikciler: [
        { id: 45, ad: 'Ted Deneme', alim: 2 },
        { id: 46, ad: 'Rakip Deneme', alim: 1 },
      ],
      teklif: { durum: 'teklif_yok' },
    },
  ],
  basis: { notr_esik_pct: 2, haric: {} },
}
const PROFIL = {
  company_id: 3,
  durum: 'hesaplandi',
  harcama: { try: 9000, kalem: 40, kur_yok: 0, tutar_bos: 0, tedarikci: TED_TOPLAM },
  yogunlasma: { hhi: 1240, esik: 1500, yogun: false, tedarikci: TED_TOPLAM, ilk3: [], ilk3_pay_pct: 38, tedarikcisiz_kalem: 0, kur_yok: 0, kural: 'HHI kuralı' },
  kategoriler: {
    satirlar: [
      { grup_id: 10, kod: 'Deneme Grup', harcama_try: 6000, pay_pct: 66.7, hhi: 900, tedarikci: 12, yogun: false },
      { grup_id: 20, kod: 'Başka Grup', harcama_try: 3000, pay_pct: 33.3, hhi: 2000, tedarikci: 4, yogun: true },
    ],
    kategorisiz_try: null,
    kategorisiz_kalem: 0,
    kur_yok: 0,
  },
  egilim: {
    aylar: [
      { ay: '2026-03', harcama_try: 4000, kalem: 10, kur_yok: 0 },
      { ay: '2026-04', harcama_try: 5000, kalem: 12, kur_yok: 0 },
    ],
    onceki_yil_verisi: false,
    donem: '2026',
  },
  basis: {},
}

function handler(calls: string[]) {
  return (url: URL): Res | undefined => {
    calls.push(url.pathname + url.search)
    const sp = url.searchParams
    switch (url.pathname) {
      case '/api/auth/me':
        return ok(ADMIN)
      case '/api/analytics/kpis':
        return ok(KPIS)
      case '/api/analytics/companies':
        return ok([{ id: 3, name: 'Deneme Firma', code: 'DF', order_count: 120, total_spend: 9000 }])
      case '/api/suppliers/45':
        return ok(TEDARIKCI)
      case '/api/suppliers/46':
        return ok({ ...TEDARIKCI, supplier: { id: 46, name: 'Rakip Deneme' } })
      case '/api/suppliers/45/urunler': {
        const limit = Number(sp.get('limit'))
        const offset = Number(sp.get('offset'))
        return ok({ data: Array.from({ length: URUN_TOPLAM }, (_, i) => urun(i)).slice(offset, offset + limit), total: URUN_TOPLAM, limit, offset })
      }
      case '/api/suppliers/45/zenginlik':
        return ok(ZENGINLIK)
      case '/api/suppliers/45/scorecard':
        return ok({ scores: { delivery: 80, invoice: 70, price_stability: 90 } })
      case '/api/orders/': {
        const size = Number(sp.get('page_size'))
        const page = Number(sp.get('page'))
        const rows = Array.from({ length: SIPARIS_TOPLAM }, (_, i) => siparis(i)).slice((page - 1) * size, page * size)
        return ok({ total: SIPARIS_TOPLAM, page, page_size: size, data: rows })
      }
      case '/api/suppliers/': {
        const size = Number(sp.get('page_size'))
        const page = Number(sp.get('page'))
        const rows = Array.from({ length: TED_TOPLAM }, (_, i) => tedSatir(i)).slice((page - 1) * size, page * size)
        return ok({ total: TED_TOPLAM, page, page_size: size, data: rows, basis: {} })
      }
      case '/api/analytics/product/77':
        return ok(URUN)
      case '/api/products/77/fiyat-gecmisi':
        return ok(FIYAT)
      case '/api/analytics/product/77/siparisler': {
        const limit = Number(sp.get('limit'))
        const offset = Number(sp.get('offset'))
        const rows = Array.from({ length: 20 }, (_, i) => ({
          item_id: 900 + i, id: 300 + i, order_no: `PO-U-${i}`, donem_tarihi: '2026-03-01', company_code: 'DF', supplier_id: 45, supplier_name: 'Ted Deneme',
          quantity: 10, unit_price: 5, amount_excl_tax: 50, currency: 'TRY', delivery_status: 'OK', invoice_status: null,
        })).slice(offset, offset + limit)
        return ok({ data: rows, total: 20, limit, offset })
      }
      case '/api/icgoru/firma/3/profil':
        return ok(PROFIL)
    }
    return undefined
  }
}

const sekmeAdlari = () => within(screen.getByRole('tablist', { name: 'Çekmece sekmeleri' })).getAllByRole('tab').map((t) => t.textContent ?? '')

describe('Tedarikçi çekmecesi (r2): 7 sekme, her biri tek soru + görsel', () => {
  it('sekmeler: Özet · Ürünler 47 · Fiyat · Karne · Siparişler · Teklifler · Firmalar ve yıllar', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=tedarikci:45')
    await waitFor(() => expect(sekmeAdlari().join('|')).toMatch(/Ürünler.*47/))
    const adlar = sekmeAdlari()
    expect(adlar.map((a) => a.replace(/[\d.]+/g, '').trim())).toEqual(['Özet', 'Ürünler', 'Fiyat', 'Karne', 'Siparişler', 'Teklifler', 'Firmalar ve yıllar'])
  })

  it('Özet: üst şerit + aylık harcama (24 ay) + Sekmelerde dizini; Özet\'te liste ve İçgörü yok (K3/K5)', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=tedarikci:45')
    const serit = await screen.findByRole('group', { name: 'Tedarikçi üst şerit' })
    expect(within(serit).getByText('Harcama')).toBeInTheDocument()
    expect(within(serit).getByText('Kategorideki payı')).toBeInTheDocument()
    expect(await within(serit).findByText(/%71/)).toBeInTheDocument()
    expect(within(serit).getByText('Son sipariş')).toBeInTheDocument()
    expect(await screen.findByRole('figure', { name: /Aylık harcama · 24 ay/ })).toBeInTheDocument()
    const dizin = screen.getByText('Sekmelerde').closest('section') as HTMLElement
    expect(within(dizin).getAllByRole('button')).toHaveLength(6)
    expect(screen.queryByRole('grid')).toBeNull()
    expect(screen.queryByText('İçgörüler')).toBeNull()
    fireEvent.click(within(dizin).getByRole('button', { name: /Karne/ }))
    await waitFor(() => expect(loc()).toContain('cekmece=tedarikci:45:karne'))
  })

  it('Ürünler: "Ne alıyoruz" HBar (kategori payı, bağlantı → kategori ağacı süzgeçli liste) + tek Toplamlı liste "10 / 47"', async () => {
    const calls: string[] = []
    mockServer(handler(calls))
    renderApp('/ozet?cekmece=tedarikci:45:urunler')
    const ne = await screen.findByTestId('ne-aliyoruz')
    // K5: ürün adları HBar'da TEKRAR ETMEZ (liste tek yerde)
    expect(within(ne).queryByText('Deneme ürün 0')).toBeNull()
    fireEvent.click(await within(ne).findByRole('button', { name: /Deneme Grup/ }))
    await waitFor(() => expect(loc()).toMatch(/\/siparisler\?.*tedarikci=45/))
    expect(loc()).toContain('f=kategori_agaci:10')
  })

  it('Tur 36 SON: "Ne alıyoruz" bağlantısı çubukla AYNI kapsamı taşır (çekmecenin yıl/firması), sayfanın sonradan değişen süzgecini değil', async () => {
    const calls: string[] = []
    mockServer(handler(calls))
    yonetici.temizle()
    // çekmece 2023 · tüm firmalar kapsamında açıldı; sayfa sonradan 2024 · firma 3 · evrak tipi süzgecine geçti
    yonetici.ac('tedarikci:45', { yil: 2023, firma: null }, null, ['tedarikci:45'])
    try {
      renderApp('/ozet?yil=2024&firma=3&f=evrak_tipi:PO002&cekmece=tedarikci:45:urunler')
      const ne = await screen.findByTestId('ne-aliyoruz')
      // çubuğun tutarı çekmece kapsamıyla alındı
      expect(calls.filter((c) => c.startsWith('/api/suppliers/45/zenginlik')).every((c) => c.includes('year=2023') && !c.includes('company_id'))).toBe(true)
      fireEvent.click(await within(ne).findByRole('button', { name: /Deneme Grup/ }))
      await waitFor(() => expect(loc()).toMatch(/^\/siparisler\?/))
      const q = new URLSearchParams(loc().split('?')[1])
      expect(q.get('tedarikci')).toBe('45')
      expect(q.get('yil')).toBe('2023')
      expect(q.has('firma')).toBe(false)
      expect(q.getAll('f')).toEqual(['kategori_agaci:10'])
    } finally {
      yonetici.temizle()
    }
  })

  it('Ürünler listesi: toplam başlıkta, satır → ürün çekmecesi', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=tedarikci:45:urunler')
    const grid = await screen.findByRole('grid', { name: 'Tedarikçinin ürünleri' })
    const liste = grid.closest('section') as HTMLElement
    await waitFor(() => expect(within(liste).getByText(/\/ 47/)).toBeInTheDocument())
    fireEvent.click(await within(grid).findByText('Deneme ürün 3'))
    await waitFor(() => expect(loc()).toContain('cekmece=urun:1003'))
  })

  it('Karne: 5 boyut HBar + Veri eksikleri (kursuz döviz, teslim durumu boş, tutarsız tarih) + İçgörüler tek yerde', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=tedarikci:45:karne')
    expect(await screen.findByTestId('karne-boyutlar')).toBeInTheDocument()
    const ve = await screen.findByTestId('veri-eksikleri')
    expect(within(ve).getByText(/Kursuz döviz kalem/)).toBeInTheDocument()
    expect(within(ve).getByText('2')).toBeInTheDocument()
    expect(within(ve).getByText(/Teslim durumu boş/)).toBeInTheDocument()
    expect(within(ve).getByText('5')).toBeInTheDocument() // 4 + 1 firma satırından
    expect(within(ve).getByText(/Tutarsız tarih/)).toBeInTheDocument()
    expect(within(ve).getByText('4')).toBeInTheDocument() // 3 stok + 1 fatura
    expect(screen.getByRole('button', { name: /İçgörüler/ })).toBeInTheDocument()
  })

  it('Siparişler: sayfalı Toplamlı liste "/ 45", satır → sipariş çekmecesi', async () => {
    const calls: string[] = []
    mockServer(handler(calls))
    renderApp('/ozet?cekmece=tedarikci:45:siparisler')
    const grid = await screen.findByRole('grid', { name: 'Tedarikçinin siparişleri' })
    const liste = grid.closest('section') as HTMLElement
    await waitFor(() => expect(within(liste).getByText(/\/ 45/)).toBeInTheDocument())
    expect(calls.some((c) => c.startsWith('/api/orders/') && c.includes('supplier_id=45'))).toBe(true)
    fireEvent.click(await within(grid).findByText('PO-T-2'))
    await waitFor(() => expect(loc()).toContain('cekmece=siparis:502'))
  })

  it('Firmalar ve yıllar: firma (son sipariş tarihiyle) → firma çekmecesi; yıllara göre tablo', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=tedarikci:45:firmalar')
    const firmalar = await screen.findByRole('grid', { name: 'Firmalar' })
    expect(within(firmalar).getByText('02.05.2026')).toBeInTheDocument()
    expect(await screen.findByRole('grid', { name: 'Yıllara göre' })).toBeInTheDocument()
    fireEvent.click(within(firmalar).getByText('Öbür Firma'))
    await waitFor(() => expect(loc()).toContain('cekmece=firma:5'))
  })
})

describe('Ürün çekmecesi (r2)', () => {
  it('sekmeler: Özet · Fiyat geçmişi · Tedarikçiler 2 · Siparişler · Yıllar 2', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=urun:77')
    await waitFor(() => expect(sekmeAdlari().join('|')).toMatch(/Tedarikçiler.*2/))
    expect(sekmeAdlari().map((a) => a.replace(/[\d.]+/g, '').trim())).toEqual(['Özet', 'Fiyat geçmişi', 'Tedarikçiler', 'Siparişler', 'Yıllar'])
  })

  it('Özet: şeritte ABC + kategori; fiyat hikâyesi görseli; dizin', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=urun:77')
    const serit = await screen.findByRole('group', { name: 'Ürün üst şerit' })
    expect(within(serit).getByText('ABC sınıfı')).toBeInTheDocument()
    expect(within(serit).getByText('A')).toBeInTheDocument()
    expect(within(serit).getByText('Deneme Alt')).toBeInTheDocument()
    expect(await within(serit).findByText('5,50')).toBeInTheDocument() // son fiyat
    expect(await screen.findByRole('img', { name: /Fiyat hikâyesi/ })).toBeInTheDocument()
    // karar 2026-10-04: liste GERÇEK alımlar ("Son alımlar"), aylık ortalama noktaları değil; satır numarasız (37-E)
    const liste = await screen.findByRole('list', { name: 'Son alımlar' })
    const satirlar = within(liste).getAllByRole('listitem').map((li) => li.textContent ?? '')
    expect(satirlar).toHaveLength(3)
    expect(satirlar[0]).not.toMatch(/^\d+ · /)
    expect(satirlar[0]).toMatch(/^01\.04\.2026 · Ted Deneme · 5,50 TRY\/AD · önceki alıma göre \+%37,5/)
    expect(screen.getByText('Sekmelerde')).toBeInTheDocument()
  })

  it('Tedarikçiler: "Şu an en ucuz" son alım sırası (aynı para birimi) + liste min–max/toplam/teslim/son; ad → tedarikçi', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=urun:77:tedarikciler')
    const ucuz = await screen.findByTestId('su-an-en-ucuz')
    const sira = within(ucuz).getAllByRole('listitem').map((li) => li.textContent ?? '')
    expect(sira[0]).toMatch(/Rakip Deneme/) // son alım 4,00
    expect(sira[1]).toMatch(/Ted Deneme/) // son alım 5,50
    const grid = screen.getByRole('grid', { name: 'Ürünün tedarikçileri' })
    expect(within(grid).getByText(/4,00–6,00/)).toBeInTheDocument()
    fireEvent.click(within(ucuz).getByRole('button', { name: 'Rakip Deneme' }))
    await waitFor(() => expect(loc()).toContain('cekmece=tedarikci:46'))
  })

  it('Siparişler: firma, miktar, tutar ve teslim/fatura durumu görünür', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=urun:77:siparisler')
    const grid = await screen.findByRole('grid', { name: 'Ürünün sipariş kalemleri' })
    expect(within(grid).getAllByText('DF').length).toBeGreaterThan(0)
    expect(within(grid).getAllByText(/fatura veri yok/).length).toBeGreaterThan(0)
  })

  it('Yıllar: görsel + tablo', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=urun:77:yillar')
    expect(await screen.findByRole('figure', { name: /Yıllara göre harcama/ })).toBeInTheDocument()
    expect(screen.getByRole('grid', { name: 'Yıllara göre' })).toBeInTheDocument()
  })
})

describe('Firma çekmecesi (r2)', () => {
  it('sekmeler: Özet · Eğilim · Tedarikçiler 33 · Kategoriler 2', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=firma:3')
    await waitFor(() => expect(sekmeAdlari().join('|')).toMatch(/Kategoriler.*2/))
    expect(sekmeAdlari().map((a) => a.replace(/[\d.]+/g, '').trim())).toEqual(['Özet', 'Eğilim', 'Tedarikçiler', 'Kategoriler'])
  })

  it('Özet: yoğunlaşma ilk 5 HBar + "N tedarikçi daha" + HHI (i); tedarikçi → çekmece', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=firma:3')
    const y = await screen.findByTestId('yogunlasma')
    await waitFor(() => expect(within(y).getAllByRole('button', { name: /Firma ted/ })).toHaveLength(5))
    expect(within(y).getByText(/28 tedarikçi daha/)).toBeInTheDocument()
    expect(screen.getByRole('group', { name: 'Firma üst şerit' })).toBeInTheDocument()
    fireEvent.click(within(y).getByRole('button', { name: 'Firma ted 1' }))
    await waitFor(() => expect(loc()).toContain('cekmece=tedarikci:601'))
  })

  it('Tedarikçiler: TAM liste (ilk 3 değil) — "/ 33", kaydırınca sunucudan devamı', async () => {
    const calls: string[] = []
    mockServer(handler(calls))
    renderApp('/ozet?cekmece=firma:3:tedarikciler')
    const grid = await screen.findByRole('grid', { name: 'Firmanın tedarikçileri' })
    const liste = grid.closest('section') as HTMLElement
    await waitFor(() => expect(within(liste).getByText(/\/ 33/)).toBeInTheDocument())
    expect(calls.some((c) => c.startsWith('/api/suppliers/?') && c.includes('company_id=3'))).toBe(true)
  })

  it('Kategoriler: karışım HBar + liste; satır → kategori AĞACI süzgeçli sipariş listesi (firma kapsamıyla)', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=firma:3:kategoriler')
    const grid = await screen.findByRole('grid', { name: 'Kategoriler' })
    fireEvent.click(within(grid).getByText('Başka Grup'))
    await waitFor(() => expect(loc()).toMatch(/\/siparisler\?.*firma=3/))
    expect(loc()).toContain('f=kategori_agaci:20')
  })

  it('Eğilim: aylık harcama BarTrend', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=firma:3:egilim')
    expect(await screen.findByRole('figure', { name: /Aylık harcama/ })).toBeInTheDocument()
  })
})

describe('K6: 420 px\'te sığmayan sekmeler "Diğer" menüsünde', () => {
  it.each([
    ['tedarikci', 45],
    ['urun', 77],
  ] as const)('%s', (kind, id) => {
    expect(CEKMECE_TANIMLARI[kind]).toBeDefined()
    const t = cekmeceTanimi({ kind, id }, { urunler: 47, siparisler: 200, tedarikciler: 4, fiyat: 38, yillar: 2 })
    const items = t.sekmeler.map((s) => ({ key: s.key, label: s.label, count: s.sayi }))
    render(<OverflowTabs label="Çekmece sekmeleri" items={items} active="ozet" onChange={() => {}} width={340} />)
    expect(screen.getByRole('button', { name: /Diğer/ })).toBeInTheDocument()
    expect(within(screen.getByRole('tablist', { name: 'Çekmece sekmeleri' })).getByRole('tab', { name: /Özet/ })).toBeInTheDocument()
  })
})

/**
 * Tur 37-C — çekmeceden liste ekranına giden HER bağlantı çekmecenin kapsamını (yıl/firma) + varlığın kendi süzgecini
 * taşır; sayfanın sonradan değişen süzgeci (`f`, sayfa yılı/firması) TAŞINMAZ. Senaryo hepsinde aynı: çekmece 2023 ·
 * tüm firmalar kapsamında açıldı; sayfa sonradan 2024 · firma (3 ya da firma çekmecesinde 5) · evrak tipi süzgecine geçti.
 */
describe('Tur 37-C: çekmece bağlantıları çekmecenin kapsamını taşır, sayfa süzgecini değil', () => {
  const kucuk = (calls: string[]) => {
    const h = handler(calls)
    return (url: URL): Res | undefined => {
      if (url.pathname === '/api/orders/') return ok({ total: 3, page: 1, page_size: 20, data: [0, 1, 2].map(siparis) })
      if (url.pathname === '/api/suppliers/') return ok({ total: 3, page: 1, page_size: 20, data: [0, 1, 2].map(tedSatir), basis: {} })
      return h(url)
    }
  }
  const sorgu = () => new URLSearchParams(loc().split('?')[1])
  const ac = async (ref: string, sayfa: string) => {
    yonetici.temizle()
    yonetici.ac(ref, { yil: 2023, firma: null }, null, [ref])
    renderApp(sayfa)
  }

  it('Tedarikçi › Siparişler "Tümünü göster": yil=2023, firma yok, sayfa f yok', async () => {
    mockServer(kucuk([]))
    try {
      await ac('tedarikci:45', '/ozet?yil=2024&firma=3&f=evrak_tipi:PO002&cekmece=tedarikci:45:siparisler')
      fireEvent.click(await screen.findByRole('button', { name: /Tümünü göster · Siparişler, bu tedarikçiyle/ }))
      await waitFor(() => expect(loc()).toMatch(/^\/siparisler\?/))
      const q = sorgu()
      expect(q.get('tedarikci')).toBe('45')
      expect(q.get('yil')).toBe('2023')
      expect(q.has('firma')).toBe(false)
      expect(q.has('f')).toBe(false)
    } finally {
      yonetici.temizle()
    }
  })

  it('Firma › Tedarikçiler "Tümünü göster": firma = çekmecenin firması (3), yil=2023, sayfa f yok', async () => {
    mockServer(kucuk([]))
    try {
      await ac('firma:3', '/ozet?yil=2024&firma=5&f=evrak_tipi:PO002&cekmece=firma:3:tedarikciler')
      fireEvent.click(await screen.findByRole('button', { name: /Tümünü göster · Tedarikçiler, bu firmayla/ }))
      await waitFor(() => expect(loc()).toMatch(/^\/tedarikciler\?/))
      const q = sorgu()
      expect(q.getAll('firma')).toEqual(['3'])
      expect(q.get('yil')).toBe('2023')
      expect(q.has('f')).toBe(false)
    } finally {
      yonetici.temizle()
    }
  })

  // Kategori karışımı firma PROFİLİNDEN (tüm dönem; kapsam çipi "Tüm dönem: profil") → bağlantı çubukla aynı kapsam:
  // yıl TAŞINMAZ (sayfanınki de çekmeceninki de). Sayfa f'si yine taşınmaz.
  it('Firma › Kategoriler satırı: firma=3, yıl yok (profil tüm dönem), f yalnız kategori_agaci', async () => {
    mockServer(kucuk([]))
    try {
      await ac('firma:3', '/ozet?yil=2024&firma=5&f=evrak_tipi:PO002&cekmece=firma:3:kategoriler')
      const grid = await screen.findByRole('grid', { name: 'Kategoriler' })
      fireEvent.click(within(grid).getByText('Başka Grup'))
      await waitFor(() => expect(loc()).toMatch(/^\/siparisler\?/))
      const q = sorgu()
      expect(q.getAll('firma')).toEqual(['3'])
      expect(q.has('yil')).toBe(false)
      expect(q.getAll('f')).toEqual(['kategori_agaci:20'])
    } finally {
      yonetici.temizle()
    }
  })

  it('Firma › Özet "N siparişi aç": firma=3, yil=2023, sayfa f yok', async () => {
    mockServer(kucuk([]))
    try {
      await ac('firma:3', '/ozet?yil=2024&firma=5&f=evrak_tipi:PO002&cekmece=firma:3')
      fireEvent.click(await screen.findByRole('button', { name: /siparişi aç|Siparişlerini aç/ }))
      await waitFor(() => expect(loc()).toMatch(/^\/siparisler\?/))
      const q = sorgu()
      expect(q.getAll('firma')).toEqual(['3'])
      expect(q.get('yil')).toBe('2023')
      expect(q.has('f')).toBe(false)
    } finally {
      yonetici.temizle()
    }
  })

  it('tek yardımcı: varlık süzgeci kapsamı ezer, f yalnız verilen', () => {
    expect(cekmeceListeAdresi({ yil: 2023, firma: null }, { tedarikci: 45 })).toBe('?tedarikci=45&yil=2023')
    expect(cekmeceListeAdresi({ yil: null, firma: 7 }, { firma: 3 }, ['kategori_agaci:1'])).toBe('?firma=3&f=kategori_agaci%3A1')
    expect(cekmeceListeAdresi(null, { urun: 77 })).toBe('?urun=77')
  })
})
