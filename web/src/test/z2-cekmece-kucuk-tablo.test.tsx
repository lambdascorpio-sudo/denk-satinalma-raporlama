/**
 * Filtre yayma Z2 — çekmecelerin küçük sabit tabloları (sipariş Teklifler · Kalemler · Üç yönlü eşleşme · Süreler,
 * firma Kategoriler, kişi Kademe) tablo filtresine bağlı; çekmecede göreli tarih SUNUCUNUN veri tarihine göre (bugüne
 * göre değil); tedarikçi › Siparişler tutarı siparişin kendi para biriminde (TL değil); Ürünler 390 "Filtre N".
 * Veri UYDURMA.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router'
import type { ReactNode } from 'react'
import { createQueryClient } from '../api/query'
import { MeContext } from '../auth/MeContext'
import type { Me } from '../auth/session'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler } from './harness'
import { SiparisKalemleri2, SiparisSureci2, SiparisTeklifleri2, TedarikciGecmisi } from '../drawer/SiparisCekmece'
import { FirmaKategorilerSekmesi } from '../drawer/FirmaSekmeleri'
import { TedarikciSiparisSekmesi } from '../drawer/TedarikciSekmeleri'
import { IslerSekmesi, SurecSekmesi } from '../pages/ekip/KisiCekmece'
import type { KisiDetayi } from '../pages/ekip/ekipVeri'

const ok = (body: unknown) => ({ status: 200, body })
const noop = () => {}

function sar(el: ReactNode) {
  const qc = createQueryClient()
  qc.setDefaultOptions({ queries: { ...qc.getDefaultOptions().queries, retry: false } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <MeContext.Provider value={ADMIN as Me}>{el}</MeContext.Provider>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

// Veri tarihi 2024-03-31 (sunucu basis.reference_date) — bugünden çok eski: "Son 30 gün" bugüne göre hesaplansa hiçbir satır kalmaz
const REF = '2024-03-31'
const SIPARIS = {
  order: { id: 1, order_no: 'UYD-1', supplier_id: 5, supplier_name: 'Uyd Ted', currency: 'USD', donem_tarihi: '2024-03-20', approval_date: '2024-03-20' },
  items: [
    { id: 11, product_id: 21, product_name: 'Koli Uyd', quantity: 2, unit: 'ad', unit_price: 5, amount_excl_tax: 10, delivery_status: 'Tam', invoice_status: 'Hiç' },
    { id: 12, product_id: 22, product_name: 'Bant Uyd', quantity: 3, unit: 'ad', unit_price: 4, amount_excl_tax: 12, delivery_status: 'Hiç', invoice_status: 'Hiç' },
    { id: 13, product_id: 23, product_name: 'Kraft Uyd', quantity: 1, unit: 'ad', unit_price: 9, amount_excl_tax: 9, delivery_status: 'Tam', invoice_status: 'Tam' },
  ],
  basis: { reference_date: REF, threshold_days: 30 },
}
const teklif = (id: number, ted: string, tarih: string, fiyat: number) => ({
  id,
  supplier_name: ted,
  supplier_id: id + 100,
  product_name: 'Koli Uyd',
  product_id: 21,
  price: fiyat,
  quantity: 2,
  unit: 'ad',
  currency: 'USD',
  quote_date: tarih,
})
const SUREC = {
  items_timeline: [],
  linked_requisitions: [],
  actual_quotes: [teklif(1, 'Uyd Ted', '2024-03-15', 5), teklif(2, 'Uyd Diger', '2023-01-10', 6), teklif(3, 'Uyd Ucuncu', '2024-03-25', 7)],
  diger_quotes: [],
  supplier_history: [],
  order_scorecard: {
    order: { avg_req_to_order_days: 3, avg_delivery_days: 12, avg_invoice_days: 20, otif_pct: 80 },
    supplier: { avg_req_to_order_days: 4, avg_delivery_days: 10, avg_invoice_days: 18, otif_pct: 70 },
    global: { avg_req_to_order_days: 5, avg_delivery_days: 9, avg_invoice_days: 15, otif_pct: 75 },
  },
}
const GECMIS = {
  data: [
    { id: 41, order_no: 'UYD-41', ana_urun: 'Koli Uyd', donem_tarihi: '2024-03-10', total_spend: 100, missing_rate_items: 0 },
    { id: 42, order_no: 'UYD-42', ana_urun: 'Bant Uyd', donem_tarihi: '2023-06-10', total_spend: 200, missing_rate_items: 0 },
  ],
  total: 2,
}
const siparisSunucusu: Handler = (u) => {
  if (u.pathname === '/api/orders/1') return ok(SIPARIS)
  if (u.pathname === '/api/orders/1/process') return ok(SUREC)
  if (u.pathname === '/api/orders/1/tedarikci-gecmisi') return ok(GECMIS)
  return undefined
}

const serit = (kok: HTMLElement) => within(kok).getAllByRole('region', { name: 'Bu tablo' })
async function filtreSec(baslik: string, deger: RegExp) {
  fireEvent.click(screen.getAllByRole('button', { name: `${baslik} filtresi` })[0]!)
  const pen = await screen.findByRole('dialog', { name: `${baslik} filtresi` })
  fireEvent.click(await within(pen).findByRole('checkbox', { name: deger }))
  fireEvent.click(within(pen).getByRole('button', { name: /^Uygula/ }))
  await waitFor(() => expect(screen.queryByRole('dialog', { name: `${baslik} filtresi` })).toBeNull())
}
async function son30(baslik: string) {
  fireEvent.click(screen.getAllByRole('button', { name: `${baslik} filtresi` })[0]!)
  const pen = await screen.findByRole('dialog', { name: `${baslik} filtresi` })
  fireEvent.click(within(pen).getByRole('button', { name: 'Son 30 gün' }))
  fireEvent.click(within(pen).getByRole('button', { name: /^Uygula/ }))
  await waitFor(() => expect(screen.queryByRole('dialog', { name: `${baslik} filtresi` })).toBeNull())
}
const satirSayisi = (ad: string) => within(screen.getByRole('grid', { name: ad })).getAllByRole('row').length - 1

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('Sipariş çekmecesi — küçük tablolar filtreye bağlı', () => {
  it('Teklifler: huni + "Bu tablo" şeridi; tedarikçi filtresi satırı daraltır, sonuç satırı = tablo satırı', async () => {
    mockServer(siparisSunucusu)
    const { container } = sar(<SiparisTeklifleri2 id={1} onOpen={noop} />)
    await screen.findByRole('grid', { name: 'Teklifler' })
    expect(serit(container).length).toBeGreaterThan(0)
    expect(satirSayisi('Teklifler')).toBe(3)
    await filtreSec('Tedarikçi', /Uyd Diger/)
    await waitFor(() => expect(satirSayisi('Teklifler')).toBe(1))
    expect(within(serit(container)[0]!).getByTestId('tablo-ozet').textContent).toMatch(/^1 \/ 3 satır/)
  })

  it('Teklifler: "Son 30 gün" SUNUCUNUN veri tarihine göre (2024-03-31), bugüne göre değil', async () => {
    mockServer(siparisSunucusu)
    sar(<SiparisTeklifleri2 id={1} onOpen={noop} />)
    await screen.findByRole('grid', { name: 'Teklifler' })
    await son30('Tarih')
    // 2024-03-02 … 2024-03-31 → 15.03 ve 25.03 kalır; 2023 düşer (bugüne göre olsaydı 0 satır)
    await waitFor(() => expect(satirSayisi('Teklifler')).toBe(2))
  })

  it('Kalemler + Üç yönlü eşleşme: ikisi de ayrı filtreli tablo; teslim filtresi yalnız kendi tablosunu daraltır', async () => {
    mockServer(siparisSunucusu)
    const { container } = sar(<SiparisKalemleri2 id={1} onOpen={noop} />)
    await screen.findByRole('grid', { name: 'Üç yönlü eşleşme' })
    await screen.findByRole('grid', { name: 'Kalemler' })
    expect(serit(container)).toHaveLength(2)
    await filtreSec('Teslim · fatura', /^Hiç/)
    await waitFor(() => expect(satirSayisi('Üç yönlü eşleşme')).toBe(1))
    expect(satirSayisi('Kalemler')).toBe(3)
  })

  it('Sipariş düzeyi süreler: gösterge filtresi; sayı sütunu sayı olarak filtrelenir', async () => {
    mockServer(siparisSunucusu)
    const { container } = sar(<SiparisSureci2 id={1} onOpen={noop} />)
    await screen.findByRole('grid', { name: 'Sipariş düzeyi süreler' })
    expect(serit(container).length).toBeGreaterThan(0)
    await filtreSec('Gösterge', /Onay → teslim/)
    await waitFor(() => expect(satirSayisi('Sipariş düzeyi süreler')).toBe(1))
    fireEvent.click(screen.getAllByRole('button', { name: 'Bu sipariş filtresi' })[0]!)
    const pen = await screen.findByRole('dialog', { name: 'Bu sipariş filtresi' })
    expect(within(pen).getByText('sayı')).toBeInTheDocument()
  })

  it('Tedarikçi geçmişi: göreli tarih sunucunun veri tarihine göre', async () => {
    mockServer(siparisSunucusu)
    sar(<TedarikciGecmisi id={1} onOpen={noop} />)
    await screen.findByText('UYD-42')
    await son30('Tarih')
    await waitFor(() => expect(screen.queryByText('UYD-42')).toBeNull())
    expect(screen.getByText('UYD-41')).toBeInTheDocument()
  })
})

describe('Firma çekmecesi › Kategoriler', () => {
  it('kategori tablosu filtreye bağlı; harcama para olarak filtrelenir', async () => {
    mockServer((u) =>
      u.pathname === '/api/icgoru/firma/3/profil'
        ? ok({
            durum: 'hesaplandi',
            kategoriler: {
              satirlar: [
                { grup_id: 1, kod: 'AMB', harcama_try: 1000, pay_pct: 50, hhi: 3000, tedarikci: 2, yogun: true },
                { grup_id: 2, kod: 'KIM', harcama_try: 600, pay_pct: 30, hhi: 1000, tedarikci: 4, yogun: false },
                { grup_id: 3, kod: 'YED', harcama_try: 400, pay_pct: 20, hhi: 900, tedarikci: 5, yogun: false },
              ],
              kategorisiz_kalem: 0,
              kur_yok: 0,
            },
          })
        : undefined,
    )
    const { container } = sar(<FirmaKategorilerSekmesi id={3} />)
    await screen.findByRole('grid', { name: 'Kategoriler' })
    expect(serit(container).length).toBeGreaterThan(0)
    await filtreSec('Kategori', /^KIM/)
    await waitFor(() => expect(satirSayisi('Kategoriler')).toBe(1))
    fireEvent.click(screen.getAllByRole('button', { name: 'Harcama · TL filtresi' })[0]!)
    const pen = await screen.findByRole('dialog', { name: 'Harcama · TL filtresi' })
    expect(within(pen).getByText('tutar')).toBeInTheDocument()
  })
})

describe('Kişi çekmecesi › Süreç (kademe)', () => {
  it('kademe tablosu filtreye bağlı', async () => {
    const d = {
      surec: {
        tur: 'kademe',
        veri_yok: null,
        kisi: [
          { kademe: 1, onay: 10, medyan_gun: 1, ortalama_gun: 1.5 },
          { kademe: 2, onay: 4, medyan_gun: 3, ortalama_gun: 3.2 },
        ],
        ekip: [{ kademe: 1, ortalama_gun: 1.1 }],
      },
    } as unknown as KisiDetayi
    const { container } = sar(<SurecSekmesi d={d} />)
    await screen.findByRole('grid', { name: 'Kuyrukta bekleme' })
    expect(serit(container).length).toBeGreaterThan(0)
    await filtreSec('Kademe', /Kademe 2/)
    await waitFor(() => expect(satirSayisi('Kuyrukta bekleme')).toBe(1))
  })
})

describe('Kişi çekmecesi › İşler (veri tarihi)', () => {
  it('"Son 30 gün" sunucunun veri tarihine (reference_date) göre, bugüne göre değil', async () => {
    const d = {
      kisi_id: 'k1',
      reference_date: REF,
      isler: {
        satirlar: [
          { tur: 'siparis', kimlik: 41, no: 'UYD-41', tedarikci: 'Uyd Ted', tedarikci_id: 5, tarih: '2024-03-10', tutar_tl: 100, gun: 3 },
          { tur: 'siparis', kimlik: 42, no: 'UYD-42', tedarikci: 'Uyd Ted', tedarikci_id: 5, tarih: '2023-06-10', tutar_tl: 200, gun: 4 },
        ],
        toplam: 2,
        sayfa: 1,
        sayfa_boyu: 50,
      },
    } as unknown as KisiDetayi
    sar(<IslerSekmesi d={d} kisiId="k1" rol="satinalmaci" kapsamSorgusu={{}} />)
    await screen.findByText('UYD-42')
    await son30('Tarih')
    await waitFor(() => expect(screen.queryByText('UYD-42')).toBeNull())
    expect(screen.getByText('UYD-41')).toBeInTheDocument()
  })
})

describe('Tedarikçi çekmecesi › Siparişler', () => {
  it('tutar siparişin kendi para biriminde: başlık "TL" demez, hücre para birimini yazar; göreli tarih veri tarihine göre', async () => {
    mockServer((u) => {
      if (u.pathname === '/api/suppliers/5') return ok({ supplier: { id: 5, name: 'Uyd Ted' }, basis: { reference_date: REF }, company_breakdown: [] })
      if (u.pathname === '/api/orders/')
        return ok({
          total: 2,
          data: [
            { id: 41, order_no: 'UYD-41', donem_tarihi: '2024-03-10', total_excl_tax: 1500, currency: 'USD', company_name: 'Uyd Firma' },
            { id: 42, order_no: 'UYD-42', donem_tarihi: '2023-06-10', total_excl_tax: 2500, currency: 'EUR', company_name: 'Uyd Firma' },
          ],
        })
      return undefined
    })
    sar(<TedarikciSiparisSekmesi id={5} onOpen={noop} />)
    await screen.findByText('UYD-41')
    expect(screen.queryByRole('columnheader', { name: /Tutar · TL/ })).toBeNull()
    expect(screen.getByText(/1,5 B USD|1\.500 USD/)).toBeInTheDocument()
    expect(screen.getByText(/2,5 B EUR|2\.500 EUR/)).toBeInTheDocument()
    await son30('Tarih')
    await waitFor(() => expect(screen.queryByText('UYD-42')).toBeNull())
    expect(screen.getByText('UYD-41')).toBeInTheDocument()
  })
})

describe('Ürünler 390 — "Filtre N"', () => {
  // Tur 86 (telefon liste düzeni): ilk tablo kendi "Bu tablo" çatısını çizmez — filtre sayısı üst şeridin Filtre
  // düğmesinde, çipler etiket satırında, sonuç tablonun üstünde kalır. Sayı ve tf isteği aynı kuralla doğrulanır.
  it('telefonda tablo filtresi şeritte: "Filtre · 1"; tf liste isteğine gider', async () => {
    vi.stubGlobal('matchMedia', (q: string) => ({
      matches: ['(max-width: 767px)', '(max-width: 1023px)', '(max-width: 1279px)'].includes(q),
      media: q,
      addEventListener: () => {},
      removeEventListener: () => {},
    }))
    const s = (anahtar: string, o: Record<string, unknown> = {}) => ({ anahtar, ad: anahtar.toUpperCase(), grup: 'urun', tur: 'metin', varsayilan_gorunur: true, filtrelenir: true, siralanir: false, veri_yok: false, suzgec_anahtari: null, ...o })
    const { calls } = mockServer((url) => {
      const p = url.pathname
      if (p === '/api/auth/me') return ok(ADMIN)
      if (p === '/api/analytics/companies') return ok(COMPANIES)
      if (p === '/api/tablolar/urunler/sutunlar') return ok({ tablo: 'urunler', gruplar: [{ anahtar: 'urun', ad: 'Ürün' }], sutunlar: [s('code'), s('name', { siralanir: true }), s('currency', { tur: 'durum' })] })
      if (p === '/api/products/')
        return ok({ total: 1, data: [{ product_id: 4, code: 'U-4', name: 'Uyd Vida', total_spend: 40, currency: 'TL' }], counts: {}, basis: null, tablo_ozet: { satir: 1, toplam_satir: 30, toplam_try: null, kural: 'k', n: 0 } })
      if (p === '/api/views') return ok([])
      return ok({})
    })
    renderApp('/urunler?tf=currency:in:TL')
    await screen.findByTestId('urun-kartlari')
    expect(await screen.findByTestId('telefon-filtre-ac')).toHaveTextContent(/Filtre · 1/)
    expect(within(screen.getByTestId('telefon-etiketler')).getByRole('button', { name: 'CURRENCY: TL' })).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Bu tablo' })).toBeNull()
    expect(await screen.findByTestId('tablo-ozet')).toHaveTextContent('1 / 30 satır')
    await waitFor(() => {
      const l = calls.filter((c) => c.path === '/api/products/' && new URLSearchParams(c.search).get('page_size') === '20')
      expect(l.at(-1) && new URLSearchParams(l.at(-1)!.search).getAll('tf')).toEqual(['currency:in:TL'])
    })
  })
})
