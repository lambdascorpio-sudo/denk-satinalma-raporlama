import { describe, expect, it } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { ADMIN, KPIS, mockServer, renderApp } from './harness'
import { urunEk } from '../drawer/UrunSekmeleri'

/**
 * Tur 45-B — saklı ama gösterilmeyen alanlar çekmecelerde (mevcut kalıp: dl.dui-kv satırı / tabloya sütun). Değer
 * yoksa "veri yok" (NoData). Fixture UYDURMA.
 */
type Res = { status: number; body?: unknown }
const ok = (body: unknown): Res => ({ status: 200, body })

const ts = (yt: string | null, odeme: string | null, gun: number | null, son: string | null) => ({ yukleme_tipi: yt, odeme_kosulu: odeme, teslim_gunu: gun, gecerlilik_tarihi: son })
const GRUP = {
  group: { key: 'G45', product_code: 'UYD-45', product_name: 'Uyd Ürün', product_id: 5, currency: 'USD', quote_count: 2, supplier_count: 2, min_price: 10, winner: null },
  quotes: [
    { id: 1, supplier_id: 3, supplier_name: 'Uyd Dolu', price: 10, quantity: 50, unit: 'AD', currency: 'USD', quote_date: '2024-11-12', rfq_no: 'RFQ-45', exchange_rate: 32.5, supplier_vkn: '111', is_winner: false, is_lowest: true, excluded_reason: null, notes: null, ticari_sartlar: ts('nakliye_dahil', '30 GÜN', 5, '2024-11-30') },
    { id: 2, supplier_id: 4, supplier_name: 'Uyd Bos', price: 11, quantity: null, unit: null, currency: 'USD', quote_date: '2024-11-13', rfq_no: null, exchange_rate: null, supplier_vkn: null, is_winner: false, is_lowest: false, excluded_reason: null, notes: null, ticari_sartlar: ts(null, null, null, null) },
  ],
  basis: {},
  ticari_ozet: { yukleme_tipi: { bilinen: 1, teklif: 2 }, nakliye_bedeli: { bilinen: 0, gereken: 0 }, miktar: null, kural: 'k' },
}

const TALEP = {
  talep: { id: 88, talep_no: 'T-45', firma: { id: 3, kod: 'DF', ad: 'Deneme Firma' }, talep_tarihi: '2026-02-01', talep_eden: 'Uyd Talepci', talep_tipi: null, departman: null, notlar: 'Acil — uyd not' },
  eksik_alanlar: [],
  durum: { deger: null, neden: 'n' },
  kalemler: [
    { anahtar: 'k1', satir_no: 10, urun_id: 77, urun_adi: 'Deneme vida', miktar: 10, birim: 'AD' },
    { anahtar: 'k2', satir_no: null, urun_id: 78, urun_adi: 'Deneme somun', miktar: 5, birim: 'AD' },
  ],
  teklif_gruplari: [
    {
      kalem_anahtar: 'k1',
      teklifler: [
        { id: 1, tedarikci_id: 45, tedarikci: 'Ted Dolu', fiyat: 5, para_birimi: 'TRY', tarih: '2026-02-10', secilen: true, teklif_no: 'RFQ-T1', odeme_kosulu: '60 GÜN', teslim_gunu: 7, son_tarih: '2026-03-01' },
        { id: 2, tedarikci_id: 46, tedarikci: 'Ted Bos', fiyat: 6, para_birimi: 'TRY', tarih: '2026-02-11', secilen: false, teklif_no: null, odeme_kosulu: null, teslim_gunu: null, son_tarih: null },
      ],
    },
    { kalem_anahtar: 'k2', teklifler: [] },
  ],
  siparis_gruplari: [
    { kalem_anahtar: 'k1', siparisler: [] },
    { kalem_anahtar: 'k2', siparisler: [] },
  ],
  ozet: { kalem: 2, teklif: 2, siparis: 0, talepten_siparise_gun: null },
  onay_akisi: { durum: 'veri_yok', neden: 'n', kademeler: [] },
}

const TED = (o: Record<string, unknown>) => ({
  supplier: { id: 45, name: 'Ted Deneme', supplier_code: 'T-045', vkn: '1234567890', country: 'Türkiye' },
  company_breakdown: [{ company_id: 3, company_name: 'Deneme Firma', order_count: 3, total_spend: 500, last_order_date: '2026-05-02' }],
  top_products: [],
  top_products_total: 0,
  monthly_trend: [],
  spend_by_year: [{ year: '2026', total: 500, missing_rate_items: 0 }],
  lead_times: {},
  total_spend: 500,
  balance: { balance_tl: 2450, debt_tl: 3750, credit_tl: 1300, cari_satir: 2, bakiye_eksik_satir: 0 },
  cari_satirlari: [
    { cari_code: 'C-A-2', company_id: 3, company_code: 'DF', currency: 'TRY', debt: 500, credit: 0, balance: 500, period: 'latest' },
    { cari_code: 'C-A-1', company_id: 3, company_code: 'DF', currency: 'USD', debt: 100, credit: 40, balance: 60, period: '2024-12-31' },
  ],
  basis: {},
  ...o,
})

const URUN = (extra: unknown, code: string | null = 'DV-1') => ({
  product: { id: 77, name: 'Deneme vida', code, category_name: 'Deneme Alt', extra },
  abc_class: 'A',
  spend_by_year: [],
  supplier_comparison: [],
  recent_orders: [],
  basis: {},
})

function handler(ozel: Record<string, unknown>) {
  return (url: URL): Res | undefined => {
    if (url.pathname in ozel) return ok(ozel[url.pathname])
    switch (url.pathname) {
      case '/api/auth/me':
        return ok(ADMIN)
      case '/api/analytics/kpis':
        return ok(KPIS)
      case '/api/analytics/companies':
        return ok([{ id: 3, name: 'Deneme Firma', code: 'DF', order_count: 120, total_spend: 9000 }])
    }
    return undefined
  }
}

const satirMetni = (grid: HTMLElement, ad: string) => (within(grid).getByText(ad).closest('[role="row"]') as HTMLElement).textContent ?? ''

describe('Teklif grubu çekmecesi: tüm tekliflerde teklif no, miktar, ödeme, teslim, yükleme, son tarih, kur', () => {
  it('dolu teklifte değerler, boş teklifte veri yok', async () => {
    mockServer(handler({ '/api/quotes/comparisons/G45': GRUP }))
    renderApp('/teklifler?grup=G45')
    const cek = await screen.findByTestId('teklif-grubu')
    expect(cek).toBeTruthy()
    fireEvent.click(screen.getByRole('tab', { name: /^Teklifler/ }))
    const grid = await screen.findByRole('grid', { name: 'Gruptaki teklifler' })
    for (const b of ['Teklif no', 'Miktar', 'Ödeme', 'Teslim gün', 'Yükleme', 'Son tarih', 'Kur']) expect(within(grid).getByText(b)).toBeTruthy()
    const dolu = satirMetni(grid, 'Uyd Dolu')
    for (const v of ['RFQ-45', '50 AD', '30 GÜN', '5 gün', '30.11.2024', '32,5']) expect(dolu).toContain(v)
    const bos = within(grid).getByText('Uyd Bos').closest('[role="row"]') as HTMLElement
    expect(within(bos).getAllByText('veri yok').length).toBeGreaterThanOrEqual(7)
  })
})

describe('Talep çekmecesi: teklif no + ticari şartlar, kalem satır no, talep notu', () => {
  it('Teklifler: dolu teklifte değerler, boşta veri yok', async () => {
    mockServer(handler({ '/api/talepler/88': TALEP }))
    renderApp('/ozet?cekmece=talep:88:teklifler')
    const grid = await screen.findByRole('grid', { name: 'Deneme vida teklifleri' })
    for (const b of ['Teklif no', 'Ödeme', 'Teslim gün', 'Son tarih']) expect(within(grid).getByText(b)).toBeTruthy()
    const dolu = satirMetni(grid, 'Ted Dolu')
    for (const v of ['RFQ-T1', '60 GÜN', '7 gün', '01.03.2026']) expect(dolu).toContain(v)
    const bos = within(grid).getByText('Ted Bos').closest('[role="row"]') as HTMLElement
    expect(within(bos).getAllByText('veri yok').length).toBe(4)
  })

  it('Kalemler: satır no; boşsa veri yok', async () => {
    mockServer(handler({ '/api/talepler/88': TALEP }))
    renderApp('/ozet?cekmece=talep:88:kalemler')
    const grid = await screen.findByRole('grid', { name: 'Talep kalemleri' })
    expect(within(grid).getByText('Satır')).toBeTruthy()
    expect(satirMetni(grid, 'Deneme vida')).toMatch(/^10/)
    const bos = within(grid).getByText('Deneme somun').closest('[role="row"]') as HTMLElement
    expect(within(bos).getByText('veri yok')).toBeTruthy()
  })

  it('Özet: talep notu; yoksa veri yok', async () => {
    mockServer(handler({ '/api/talepler/88': TALEP }))
    renderApp('/ozet?cekmece=talep:88')
    const kv = await screen.findByTestId('talep-bilgileri')
    expect(kv.textContent).toContain('NotAcil — uyd not')
  })

  it('Özet: not boşsa veri yok', async () => {
    mockServer(handler({ '/api/talepler/88': { ...TALEP, talep: { ...TALEP.talep, notlar: null } } }))
    renderApp('/ozet?cekmece=talep:88')
    const kv = await screen.findByTestId('talep-bilgileri')
    const dt = within(kv).getByText('Not')
    expect((dt.nextElementSibling as HTMLElement).textContent).toBe('veri yok')
  })
})

describe('Tedarikçi çekmecesi: kod/VKN/ülke + cari borç/alacak + döviz satırları', () => {
  it('Özet kimlik satırları', async () => {
    mockServer(handler({ '/api/suppliers/45': TED({}) }))
    renderApp('/ozet?cekmece=tedarikci:45')
    const kv = await screen.findByTestId('tedarikci-kimlik')
    expect(kv.textContent).toBe('KodT-045VKN1234567890ÜlkeTürkiye')
  })

  it('Özet kimlik boşsa veri yok', async () => {
    mockServer(handler({ '/api/suppliers/45': TED({ supplier: { id: 45, name: 'Ted Deneme' } }) }))
    renderApp('/ozet?cekmece=tedarikci:45')
    const kv = await screen.findByTestId('tedarikci-kimlik')
    expect(within(kv).getAllByText('veri yok')).toHaveLength(3)
  })

  it('Firmalar ve yıllar: cari TL borç/alacak/bakiye + satırlar kendi para biriminde, toplanmaz', async () => {
    mockServer(handler({ '/api/suppliers/45': TED({}) }))
    renderApp('/ozet?cekmece=tedarikci:45:firmalar')
    const cari = await screen.findByTestId('tedarikci-cari')
    const kv = cari.querySelector('dl') as HTMLElement
    expect(kv.textContent).toMatch(/Bakiye.*2\.450.*Borç.*3\.750.*Alacak.*1\.300/)
    const grid = within(cari).getByRole('grid', { name: 'Cari satırları' })
    for (const b of ['Firma', 'Cari kod', 'Döviz', 'Borç', 'Alacak', 'Bakiye', 'Dönem']) expect(within(grid).getByText(b)).toBeTruthy()
    const usd = satirMetni(grid, 'C-A-1')
    for (const v of ['USD', '100', '40', '60', '31.12.2024']) expect(usd).toContain(v)
    expect(within(grid).queryByText(/Toplam/i)).toBeNull()
  })

  it('sütun kuralında cari kapsam dışı: neden yazılır, satır/tutar yok', async () => {
    mockServer(handler({ '/api/suppliers/45': TED({ balance: null, cari_satirlari: null, kapsam_disi: { balance: { tur: 'cari', neden: 'veri yetkiniz cari kayıtlarını kapsamıyor (sütun kuralı)' } } }) }))
    renderApp('/ozet?cekmece=tedarikci:45:firmalar')
    const cari = await screen.findByTestId('tedarikci-cari')
    expect(cari.textContent).toContain('veri yetkiniz cari kayıtlarını kapsamıyor')
    expect(within(cari).queryByRole('grid')).toBeNull()
  })

  // Doğrulama bulgusu (Tur 45): kur yok satırı TL toplamına girmez → borç/alacak kısmi toplam "tam" görünmez
  it('cari TL toplamı kısmiyse not yazılır; tümü boşsa veri yok; boş satır hücresi 0 değil', async () => {
    mockServer(handler({ '/api/suppliers/45': TED({
      balance: { balance_tl: 2450, debt_tl: 3750, credit_tl: null, cari_satir: 2, bakiye_eksik_satir: 0, borc_eksik_satir: 1, alacak_eksik_satir: 2 },
      cari_satirlari: [{ cari_code: 'C-A-9', company_id: 3, company_code: 'DF', currency: 'EUR', debt: null, credit: null, balance: null, period: null }],
    }) }))
    renderApp('/ozet?cekmece=tedarikci:45:firmalar')
    const cari = await screen.findByTestId('tedarikci-cari')
    const kv = cari.querySelector('dl') as HTMLElement
    expect(kv.textContent).toMatch(/Borç.*3\.750.*kısmi · 1 cari satırı boş/)
    expect(kv.textContent).toMatch(/Alacak.*veri yok/)
    expect(kv.textContent).not.toMatch(/Bakiye[^B]*kısmi/)
    const satir = satirMetni(within(cari).getByRole('grid', { name: 'Cari satırları' }), 'C-A-9')
    expect(satir).toContain('veri yok')
    expect(satir).not.toMatch(/\b0\b/)
  })

  it('cari satırı yoksa veri yok (0 değil)', async () => {
    mockServer(handler({ '/api/suppliers/45': TED({ balance: null, cari_satirlari: [] }) }))
    renderApp('/ozet?cekmece=tedarikci:45:firmalar')
    const cari = await screen.findByTestId('tedarikci-cari')
    expect(within(cari).getAllByText('veri yok').length).toBe(3)
    expect(cari.textContent).toContain('cari satırı yok')
  })
})

describe('Ürün çekmecesi: ürün kodu + malzeme grubu / alt grup / marka (varsa)', () => {
  it('kod ve dolu serbest alanlar görünür; olmayan alan satırı yok', async () => {
    mockServer(handler({ '/api/analytics/product/77': URUN(JSON.stringify({ malzeme_grubu: 'BAĞLANTI', marka: 'Uyd Marka', proje: 'P1' })) }))
    renderApp('/ozet?cekmece=urun:77')
    const kv = await screen.findByTestId('urun-kimlik')
    expect(kv.textContent).toBe('Ürün koduDV-1Malzeme grubuBAĞLANTIMarkaUyd Marka')
  })

  it('kod boşsa veri yok', async () => {
    mockServer(handler({ '/api/analytics/product/77': URUN(null, null) }))
    renderApp('/ozet?cekmece=urun:77')
    const kv = await screen.findByTestId('urun-kimlik')
    expect(kv.textContent).toBe('Ürün koduveri yok')
  })

  it('extra okunamazsa uydurma yok', () => {
    expect(urunEk('{bozuk')).toEqual({})
    expect(urunEk({ alt_grup: 'X', bos: '' })).toEqual({ alt_grup: 'X' })
  })
})

describe('Firma çekmecesi: kod adın yanında', () => {
  it('başlık altında firma kodu', async () => {
    mockServer(handler({ '/api/icgoru/firma/3/profil': { company_id: 3, durum: 'hesaplandi', basis: {} } }))
    renderApp('/ozet?cekmece=firma:3')
    await waitFor(() => expect(screen.getByTestId('firma-kod').textContent).toBe('Kod DF'))
  })
})
