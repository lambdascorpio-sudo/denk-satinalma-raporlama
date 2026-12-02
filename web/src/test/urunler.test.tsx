import { afterEach, describe, expect, it, vi } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler } from './harness'
import { parseUrunPage, riskRozetleri, sapmaTonu } from '../pages/urunler/veri'
import { URUN_VARSAYILAN, URUN_YEREL, urunExportUrl } from '../pages/UrunlerPage'
import { readFileSync } from 'node:fs'
import { join, resolve } from 'node:path'

const loc = () => screen.getByTestId('location').textContent ?? ''

function ekran(tur: 'telefon' | 'masaustu') {
  vi.stubGlobal('matchMedia', (q: string) => ({
    matches: tur === 'telefon' ? q === '(max-width: 767px)' || q === '(max-width: 1279px)' : false,
    media: q,
    addEventListener: () => {},
    removeEventListener: () => {},
  }))
}
afterEach(() => vi.unstubAllGlobals())

const cur = (currency: string, o: Record<string, unknown> = {}) => ({
  currency,
  item_count: 1,
  spend_try: 100,
  missing_rate_items: 0,
  last_unit_price: 10,
  last_price_date: '2026-01-01',
  avg_price: 10,
  avg_n: 2,
  deviation_pct: 0,
  deviation_state: 'notr',
  not_comparable: null,
  saving: null,
  ...o,
})
const urun = (id: number, o: Record<string, unknown> = {}) => ({
  product_id: id,
  code: `K-${id}`,
  name: `Ürün ${id}`,
  category_id: 1,
  category_name: 'Metal',
  total_spend: 1000 * id,
  missing_rate_items: 0,
  share_pct: 10,
  abc_class: 'A',
  cumulative_pct: 10,
  supplier_count: 1,
  items_no_supplier: 0,
  last_unit_price: 10,
  currency: 'TL',
  deviation_pct: 0,
  deviation_state: 'notr',
  not_comparable: null,
  order_count: 2,
  item_count: 3,
  last_order_date: '2026-06-01',
  units: [],
  currencies: [cur('TL')],
  currency_count: 1,
  single_source: false,
  below_threshold: false,
  single_supplier_reason: null,
  saving_by_currency: null,
  name_count: 1,
  names: [],
  risk: [],
  ...o,
})
const ROWS = [
  urun(1, { deviation_pct: 2.0, deviation_state: 'notr' }), // ±%2 dahil NÖTR
  urun(2, {
    deviation_pct: 24.0,
    deviation_state: 'sapan',
    single_source: true,
    saving_by_currency: { TL: 1200000 },
    risk: ['tek_kaynak', 'tasarruf', 'fiyati_sapan'],
  }),
  urun(3, {
    name: 'Sunucu donanımı',
    currency: 'USD',
    last_unit_price: 12400,
    missing_rate_items: 1,
    currency_count: 3,
    currencies: [
      cur('EUR', { last_unit_price: 11300, spend_try: 400000 }),
      cur('TL', { last_unit_price: 410000, spend_try: 400000 }),
      cur('USD', {
        item_count: 5,
        missing_rate_items: 1,
        last_unit_price: 12400,
        spend_try: 2900000,
        deviation_pct: 1.4,
      }),
    ],
  }),
  urun(4, {
    name: 'Laminasyon filmi',
    name_count: 2,
    names: ['Laminasyon filmi', 'Laminasyon film 30 mikron'],
    deviation_pct: null,
    deviation_state: null,
    not_comparable: 'yetersiz_kalem',
  }),
  urun(5, { single_supplier_reason: 'tek_siparis', below_threshold: false }),
]
const BASIS = {
  spend_total_try: 100000,
  kur_kurali: 'kur kuralı',
  share_denominator: 'tüm harcama',
  abc_kurali: '≤%80 A',
  sapma_kurali: 'son ÷ ort − 1',
  esikler: {
    sapma_notr_pct: 2,
    sapma_sapan_pct: 20,
    fiyat_min_kalem: 2,
    tek_kaynak_esik_try: 50000,
  },
  sekme_tanimlari: {
    tumu: 'tüm ürünler',
    a_sinifi: 'A sınıfı tanımı',
    tek_kaynakli: 'tek kaynak tanımı',
    fiyati_sapan: 'sapan tanımı',
    tasarruf: 'tasarruf tanımı',
    kategorisiz: 'kategorisiz tanımı',
  },
  tek_kaynak: { tanim: 'son 12 ay, ≥2 sipariş, tek tedarikçi, harcama ≥ eşik' },
  sayilar: {
    products: 5,
    items: 12,
    orders: 9,
    missing_rate_items: 1,
    items_no_product: 0,
    category_coverage_pct: 0,
    unit_coverage_pct: 0,
    multi_currency_products: 1,
    multi_name_products: 2,
  },
  karsilastirma: {
    karsilastirilan: 4,
    karsilastirilamayan: { fiyat_yok: 0, yetersiz_kalem: 1, birim_karisik: 0 },
    nedenler: {
      fiyat_yok: 'fiyat yok',
      yetersiz_kalem: 'tek kalem',
      birim_karisik: 'birim karışık',
    },
  },
  ozet: {
    a_products: 5,
    a_spend_try: 15000,
    a_share_pct: 80.1,
    a_single_source: 1,
    price_outliers: 1,
    top_saving_by_currency: [
      {
        product_id: 2,
        name: 'Ürün 2',
        code: 'K-2',
        currency: 'TL',
        saving: 1200000,
      },
    ],
  },
}
const COUNTS = {
  tumu: 5,
  a_sinifi: 5,
  tek_kaynakli: 1,
  fiyati_sapan: 1,
  tasarruf: 1,
  kategorisiz: 5,
}

function handler(sekmeBos = false): Handler {
  return (url) => {
    switch (url.pathname) {
      case '/api/auth/me':
        return { status: 200, body: ADMIN }
      case '/api/analytics/companies':
        return { status: 200, body: COMPANIES }
      case '/api/products/': {
        const ara = url.searchParams.get('search')
        const sekme = url.searchParams.get('sekme')
        const data = ara || (sekmeBos && sekme === 'fiyati_sapan') ? [] : ROWS
        return {
          status: 200,
          body: {
            total: data.length,
            page: 1,
            page_size: 500,
            counts: ara ? { ...COUNTS, tumu: 0 } : COUNTS,
            data,
            basis: BASIS,
          },
        }
      }
      case '/api/analytics/product/2':
        return {
          status: 200,
          body: {
            product: { id: 2, name: 'Ürün 2' },
            supplier_comparison: [],
            recent_orders: [],
            spend_by_year: [],
            basis: {},
          },
        }
    }
    return undefined
  }
}

describe('Ürünler (Tur 5 İş B)', () => {
  it('tek istekte sekme sayıları, karar cümlesi ve kapsam şeridi; sekme sunucuya gider', async () => {
    ekran('masaustu')
    const { calls } = mockServer(handler())
    renderApp('/urunler')
    // T10B2: sekme satırı yok — görünümler "⋯" menüsünde sayılarıyla; Tümü sayısı "Ürün" kartında
    await waitFor(() => expect(screen.getByTestId('kpi-urun')).toHaveTextContent('5'))
    await userEvent.click((screen.getByTestId('sayfa-eylemleri').querySelector('[aria-haspopup="menu"]') as HTMLElement))
    expect(await screen.findByRole('menuitem', { name: /Tek kaynaklı 1/ })).toBeInTheDocument()
    await userEvent.keyboard('{Escape}')
    expect(calls.filter((c) => c.path === '/api/products/')).toHaveLength(1)
    // Tur 10 T10B (mesaj10 N2): karar cümlesi tek satır bulguya indi; kapsam şeridi "Ayrıntı" içinde (varsayılan kapalı)
    expect(screen.getByTestId('bulgu-cumle').textContent).toMatch(
      /%80,1 kadarı 5 üründe \(A sınıfı\).*1 tanesi tek kaynaklı.*Teklifle en büyük fırsat Ürün 2, 1,2 Mn TL/,
    )
    expect(screen.queryByRole('group', { name: 'Bu sayfanın dayanağı' })).not.toBeInTheDocument()
    await userEvent.click(screen.getByTestId('bulgu-ayrinti'))
    expect(screen.getByRole('group', { name: 'Bu sayfanın dayanağı' }).textContent).toMatch(/malzeme grubu sütunu yok/)
    await userEvent.click((screen.getByTestId('sayfa-eylemleri').querySelector('[aria-haspopup="menu"]') as HTMLElement))
    await userEvent.click(await screen.findByRole('menuitem', { name: /Fiyatı sapan/ }))
    await waitFor(() => expect(calls.some((c) => c.path === '/api/products/' && c.search.includes('sekme=fiyati_sapan'))).toBe(true))
    expect(loc()).toContain('sekme=fiyati_sapan')
    expect(await screen.findByText(/Fiyatı sapan/, { selector: '.dui-dchip__value' })).toBeInTheDocument()
  })

  it('sapma ±%2 dahil nötr, risk sütununda 1 rozet + "+N", tek sipariş gerekçesi, iki ad rozeti', async () => {
    ekran('masaustu')
    mockServer(handler())
    renderApp('/urunler')
    const tablo = await screen.findByRole('grid', { name: 'Ürün listesi' })
    const satir = (ad: string) => within(tablo).getByText(ad).closest('[role="row"]') as HTMLElement
    expect(satir('Ürün 1').querySelector('[data-tone]')?.getAttribute('data-tone')).toBe('notr')
    expect(satir('Ürün 2').querySelector('[data-tone]')?.getAttribute('data-tone')).toBe('kotu')
    expect(within(satir('Ürün 2')).getByText('tek kaynak')).toBeInTheDocument()
    expect(within(satir('Ürün 2')).getByText('+2')).toBeInTheDocument()
    expect(within(satir('Ürün 5')).getByText('tek tedarikçi · tek sipariş')).toBeInTheDocument()
    expect(within(satir('Laminasyon filmi')).getByText('2 ad')).toBeInTheDocument()
    expect(within(satir('Laminasyon filmi')).getByText('tek alım')).toBeInTheDocument()
  })

  it('3 para birimli ürün açılımı: satır başına ayrı, fiyat toplanmaz, kur yok sayılı', async () => {
    ekran('masaustu')
    mockServer(handler())
    renderApp('/urunler')
    await userEvent.click(await screen.findByRole('button', { name: '3 para birimi' }))
    const t = await screen.findByTestId('para-birimi-acilimi')
    expect(loc()).not.toContain('cekmece') // açılım satırı (çekmeceyi) açmaz
    expect(screen.getByText(/Sunucu donanımı · 3 para birimi/)).toBeInTheDocument()
    expect(within(t).getAllByRole('row')).toHaveLength(4)
    expect(t.textContent).toContain('12.400,00 USD')
    expect(t.textContent).toContain('1 kur yok')
    expect(t.textContent).toMatch(/7 kalemden 6’inin kurla çevrilmiş toplamıdır; 1 kalem kur yok/)
  })

  it('satır ürün çekmecesini açar; seçim Excel bağlantısı product_ids taşır', async () => {
    ekran('masaustu')
    mockServer(handler())
    renderApp('/urunler')
    await userEvent.click(await screen.findByText('Ürün 2'))
    await waitFor(() => expect(loc()).toContain('cekmece=urun%3A2'))
    expect(urunExportUrl({ sekme: 'tasarruf' }, [2, 3])).toBe('/api/export/products.xlsx?sekme=tasarruf&product_ids=2&product_ids=3')
  })

  it('boş arama ≠ gerçek sıfır', async () => {
    ekran('masaustu')
    mockServer(handler(true))
    renderApp('/urunler?ara=galvaniz')
    expect(await screen.findByText('“galvaniz” için ürün yok')).toBeInTheDocument()
    mockServer(handler(true))
    renderApp('/urunler?sekme=fiyati_sapan')
    expect(await screen.findByText('Fiyatı sapan ürün yok')).toBeInTheDocument()
    expect(screen.getByText(/Gerçek sıfır: 4 ürün karşılaştırıldı/)).toBeInTheDocument()
  })

  it('telefon: arama öncelikli kart listesi, tablo yok, kart çekmeceyi açar', async () => {
    ekran('telefon')
    mockServer(handler())
    renderApp('/urunler')
    const kartlar = await screen.findByTestId('urun-kartlari')
    expect(screen.getByTestId('urun-ara-telefon')).toBeInTheDocument()
    expect(screen.queryByRole('grid', { name: 'Ürün listesi' })).toBeNull()
    expect(within(kartlar).getAllByRole('button')).toHaveLength(5)
    await userEvent.click(within(kartlar).getByText('Ürün 2'))
    await waitFor(() => expect(loc()).toContain('cekmece=urun%3A2'))
  })
})

describe('ürün veri kuralları', () => {
  it('parse: veri yok null kalır, uydurulmaz; tasarruf para birimi başına', () => {
    const p = parseUrunPage({
      total: 1,
      counts: { tumu: 1 },
      data: [
        urun(9, {
          total_spend: null,
          share_pct: null,
          saving_by_currency: { EUR: 5, TL: 7 },
        }),
      ],
      basis: BASIS,
    })
    const r = p.rows[0]!
    expect(r.spend).toBeNull()
    expect(r.share).toBeNull()
    expect(r.savings).toEqual([
      { currency: 'EUR', saving: 5 },
      { currency: 'TL', saving: 7 },
    ])
    expect(riskRozetleri(r, String).map((x) => x.text)).toEqual(['daha ucuz teklif · 5 EUR', 'daha ucuz teklif · 7 TL'])
    expect(sapmaTonu('notr')).toBe('notr')
    expect(sapmaTonu(null)).toBe('notr')
    expect(p.basis?.karsilastirma.excluded.find((e) => e.key === 'yetersiz_kalem')?.count).toBe(1)
  })
})

// Tur 43 W43 (DENETIM kararı 1): "Teklif alma oranı %" — SUNUCU alanı `teklif_alma_orani` (0–100) + `teklif_kalem`
// (app/routers/products.py _teklif_alma); yerel kopya sütun yok, katalog sütunu tek. Alan yoksa "veri yok" (0 değil).
describe('Ürünler — Teklif alma oranı %', () => {
  it('sunucu alanıyla: oran yüzde, dayanak başlıkta; alan yoksa veri yok; tek sütun', async () => {
    ekran('masaustu')
    const h = handler()
    mockServer((url, init) => {
      const r = h(url, init)
      if (url.pathname === '/api/products/' && r && typeof r.body === 'object' && r.body !== null) {
        const body = r.body as { data: Record<string, unknown>[] }
        const ek = { teklif_alma_orani: 25, teklif_kalem: 1, teklif_onceki_kalem: 1, teklif_olasi_kalem: 0, teklif_teklifsiz_kalem: 2, teklif_baglanamaz_kalem: 3 }
        return { ...r, body: { ...body, data: body.data.map((x, i) => (i === 0 ? { ...x, ...ek } : x)) } }
      }
      return r
    })
    renderApp('/urunler')
    const tablo = await screen.findByRole('grid', { name: 'Ürün listesi' })
    const basliklar = within(tablo).getAllByRole('columnheader').map((x) => x.textContent ?? '')
    expect(basliklar.filter((x) => /Teklif alma/.test(x))).toHaveLength(1)
    const i = basliklar.findIndex((x) => x.includes('Teklif alma'))
    expect(i).toBeGreaterThan(-1)
    const satir = (ad: string) => within(tablo).getByText(ad).closest('[role="row"]') as HTMLElement
    const yuzde = within(satir('Ürün 1')).getByText(/^%25/)
    expect(yuzde.getAttribute('title')).toBe('1 / 4 kalemde teklif alındı')
    expect(within(satir('Ürün 2')).getAllByRole('gridcell')[i]?.textContent).toBe('veri yok')
    expect(within(satir('Ürün 1')).getAllByRole('gridcell')[i]?.textContent).toMatch(/^%25/)
  })

  it('parse: oran 0–100 dışı uydurulmaz, 0 gerçek sıfır kalır; eski ad (teklif_orani) okunmaz', () => {
    const p = parseUrunPage({
      total: 4,
      page: 1,
      page_size: 50,
      data: [urun(1, { teklif_alma_orani: 150 }), urun(2, { teklif_alma_orani: 0, teklif_kalem: 0 }), urun(3), urun(4, { teklif_orani: 0.25, teklif_alma_orani: 62.5, teklif_kalem: 5 })],
      basis: BASIS,
    })
    expect(p.rows.map((r) => r.teklifOrani)).toEqual([null, 0, null, 62.5])
    expect(p.rows[1]?.teklifKalem).toBe(0)
    expect(p.rows[3]?.teklifKalem).toBe(5)
  })

  it('katalog kipi: sunucu kataloğunun `teklif_alma_orani` sütunu zengin hücreyle, TEK sütun', async () => {
    ekran('masaustu')
    const h = handler()
    const s = (anahtar: string, ad: string, tur = 'metin') => ({ anahtar, ad, grup: 'urun', tur, varsayilan_gorunur: true, filtrelenir: true, siralanir: true, veri_yok: false, suzgec_anahtari: null })
    mockServer((url, init) => {
      if (url.pathname === '/api/tablolar/urunler/sutunlar')
        return {
          status: 200,
          body: { tablo: 'urunler', gruplar: [{ anahtar: 'urun', ad: 'Ürün' }], sutunlar: [s('name', 'Ürün'), s('total_spend', 'Harcama', 'para'), s('teklif_alma_orani', 'Teklif alma oranı %', 'sayi')] },
        }
      const r = h(url, init)
      if (url.pathname === '/api/products/' && r && typeof r.body === 'object' && r.body !== null) {
        const body = r.body as { data: Record<string, unknown>[] }
        const ek = { teklif_alma_orani: 25, teklif_kalem: 1, teklif_onceki_kalem: 1, teklif_olasi_kalem: 0, teklif_teklifsiz_kalem: 2, teklif_baglanamaz_kalem: 3 }
        return { ...r, body: { ...body, data: body.data.map((x, i) => (i === 0 ? { ...x, ...ek } : x)) } }
      }
      return r
    })
    renderApp('/urunler')
    const tablo = await screen.findByRole('grid', { name: 'Ürün listesi' })
    await waitFor(() => expect(within(tablo).getAllByRole('columnheader').map((x) => x.textContent ?? '').filter((x) => /Teklif alma/.test(x))).toHaveLength(1))
    const satir = within(tablo).getByText('Ürün 1').closest('[role="row"]') as HTMLElement
    expect(within(satir).getByText(/^%25/).getAttribute('title')).toBe('1 / 4 kalemde teklif alındı')
  })

  it('SÖZLEŞME: web alan adları sunucudaki adlarla aynı (products.py + tablo kataloğu)', () => {
    const kok = resolve(__dirname, '..', '..', '..')
    const urunler = readFileSync(join(kok, 'app', 'routers', 'products.py'), 'utf-8')
    const katalog = readFileSync(join(kok, 'app', 'services', 'tablo_filtre.py'), 'utf-8')
    const veri = readFileSync(join(kok, 'web', 'src', 'pages', 'urunler', 'veri.ts'), 'utf-8')
    for (const ad of ['teklif_alma_orani', 'teklif_kalem']) {
      expect(urunler).toContain(`"${ad}"`)
      expect(veri).toContain(`r.${ad}`)
    }
    expect(katalog).toMatch(/_s\("teklif_alma_orani"/)
    expect(URUN_YEREL.map((y) => y.anahtar)).not.toContain('teklif_orani')
    expect(URUN_VARSAYILAN).toContain('teklif_alma_orani')
  })
})
