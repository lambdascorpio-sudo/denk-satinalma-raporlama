/**
 * Filtre yayma G1 — sunucu sayfalı listeler: Tedarikçiler, Ürünler, Teklifler (grup + Tasarruf). Katalog gelince:
 * başlık hunisi + "Bu tablo" şeridi + sütun seçici; `tf` yalnız liste (+ Excel) isteğine gider, KPI/sayaç istekleri
 * daralmaz; varsayılan görünüm eski tablonun sütunları (sayfanın zengin hücreleri katalog sütununa bağlı).
 */
import { describe, expect, it } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler } from './harness'
import { parseKatalog, type Katalog } from '../ui/tabloKurali'
import { hamSatirlar, katalogVarsayilani, katalogaYerelSutunlar, parseTabloSiralama, tabloKolonlari } from '../pages/satinalma/tabloFiltreBag'
import { TED_VARSAYILAN, TED_YEREL, tedarikciSiralamasi } from '../pages/TedarikcilerPage'
import { urunSiralamasi } from '../pages/UrunlerPage'
import { grupSiralamasi, tasarrufSayfasi } from '../pages/TekliflerPage'

const s = (anahtar: string, o: Partial<Record<string, unknown>> = {}) => ({
  anahtar,
  ad: anahtar.toUpperCase(),
  grup: 'tedarikci',
  tur: 'metin',
  varsayilan_gorunur: true,
  filtrelenir: true,
  siralanir: false,
  veri_yok: false,
  suzgec_anahtari: null,
  ...o,
})
const katalog = (tablo: string, sutunlar: ReturnType<typeof s>[]) => ({ tablo, gruplar: [{ anahtar: 'tedarikci', ad: 'Tedarikçi' }], sutunlar })
const OZET = (satir: number, toplam: number) => ({ satir, toplam_satir: toplam, toplam_try: null, kural: 'k', n: 0 })

/** Liste ucu çağrıları (sayaç/ozet istekleri hariç) */
const listeCagrilari = (calls: { path: string; search: string }[], path: string, ayirt: (q: URLSearchParams) => boolean) =>
  calls.filter((c) => c.path === path && ayirt(new URLSearchParams(c.search)))

describe('ortak yardımcılar (tabloFiltreBag G1 ekleri)', () => {
  const K = parseKatalog(katalog('tedarikciler', [s('supplier_code'), s('name', { siralanir: true }), s('total_spend', { tur: 'para', siralanir: true }), s('vkn', { varsayilan_gorunur: true })]))!
  it('yerel sütun kataloğa eklenir (filtrelenmez), varsayılan görünüm verilen sırayla başa gelir, kalan gizlenir', () => {
    const k = katalogVarsayilani(katalogaYerelSutunlar(K, TED_YEREL), TED_VARSAYILAN)
    const gorunen = k.sutunlar.filter((x) => x.varsayilanGorunur).map((x) => x.anahtar)
    expect(gorunen).toEqual(['name', 'total_spend', 'yerel_pay', 'yerel_egilim', 'yerel_risk', 'yerel_otif', 'yerel_karne', 'yerel_zamaninda', 'yerel_durum'])
    expect(k.sutunlar[0]!.anahtar).toBe('name')
    expect(k.sutunlar.find((x) => x.anahtar === 'vkn')?.varsayilanGorunur).toBe(false)
    expect(k.sutunlar.find((x) => x.anahtar === 'yerel_pay')).toMatchObject({ filtrelenir: false, siralanir: true })
    expect(k.gruplar.some((g) => g.anahtar === 'hesaplanan')).toBe(true)
  })
  it('tabloKolonlari: özel hücre katalog anahtarına bağlanır; katalogdaki sıralanır sütun sıralanır; bilinmeyen düşer', () => {
    type R = { ham: Record<string, unknown>; ad: string }
    const ozel = { name: { key: 'ad', header: 'Tedarikçi', cell: (r: R) => r.ad } }
    const c = tabloKolonlari<R>(K as Katalog, ['name', 'vkn', 'yok'], ozel, { vkn: 150 })
    expect(c.map((x) => x.key)).toEqual(['name', 'vkn'])
    expect(c[0]!.header).toBe('Tedarikçi')
    expect(c[0]!.sortValue).toBeDefined()
    expect(c[1]!.width).toBe('150px')
  })
  it('ham satırlar kimliğe göre; sıralama adresi eski kısa anahtar ve katalog anahtarını kabul eder', () => {
    const m = hamSatirlar({ data: [{ id: 3, vkn: '1' }, { x: 1 }] }, (r) => (typeof r.id === 'number' ? String(r.id) : null))
    expect([...m.keys()]).toEqual(['3'])
    expect(parseTabloSiralama('alan:proje:asc', { key: 'tutar', dir: 'desc' })).toEqual({ key: 'alan:proje', dir: 'asc' })
    expect(parseTabloSiralama('x;y', { key: 'tutar', dir: 'desc' })).toEqual({ key: 'tutar', dir: 'desc' })
  })
  it('sıralama: eski kısa anahtar ile katalog anahtarı AYNI sort_by (katalog gelince liste yeniden istenmez)', () => {
    expect(tedarikciSiralamasi({ key: 'tutar', dir: 'desc' }, null)).toEqual(tedarikciSiralamasi({ key: 'total_spend', dir: 'desc' }, K))
    expect(tedarikciSiralamasi({ key: 'yerel_pay', dir: 'asc' }, K)).toEqual({ sort_by: 'spend_share', sort_dir: 'asc' })
    const K2 = parseKatalog(katalog('tedarikciler', [s('name'), s('current_balance_tl', { tur: 'sayi', siralanir: true })]))
    expect(tedarikciSiralamasi({ key: 'current_balance_tl', dir: 'asc' }, K2)).toEqual({ siralama: 'current_balance_tl:asc' })
    expect(urunSiralamasi({ key: 'pay', dir: 'asc' }, null)).toEqual(urunSiralamasi({ key: 'share_pct', dir: 'asc' }, null))
    expect(grupSiralamasi({ key: 'fark', dir: 'desc' }, null)).toEqual(grupSiralamasi({ key: 'yerel_fark', dir: 'desc' }, null))
  })
  it('tasarruf yanıtı: ham satır ürün × para birimi anahtarıyla eşlenir; tablo_ozet okunur', () => {
    const t = tasarrufSayfasi({
      total: 2,
      data: [
        { product_id: 1, product_code: 'U-1', currency: 'TL', saving: 20, orders: 3 },
        { product_id: 1, product_code: 'U-1', currency: 'EUR', saving: 5, orders: 1 },
      ],
      totals_by_currency: {},
      basis: {},
      tablo_ozet: OZET(2, 9),
    })!
    expect(t.rows.map((r) => r.ham.orders)).toEqual([3, 1])
    expect(t.tabloOzet).toMatchObject({ satir: 2, toplamSatir: 9 })
  })
})

describe('Tedarikçiler — tablo filtresi', () => {
  it('tf yalnız liste isteğine gider (sayaç/KPI daralmaz); sonuç satırı; varsayılan görünüm eski sütunlar', async () => {
    const h: Handler = (url) => {
      const p = url.pathname
      if (p === '/api/auth/me') return { status: 200, body: ADMIN }
      if (p === '/api/analytics/companies') return { status: 200, body: COMPANIES }
      if (p === '/api/tablolar/tedarikciler/sutunlar')
        return { status: 200, body: katalog('tedarikciler', [s('name', { siralanir: true }), s('vkn'), s('total_spend', { tur: 'para', siralanir: true }), s('order_count', { tur: 'sayi', siralanir: true })]) }
      if (p === '/api/suppliers/')
        return { status: 200, body: { total: 1, data: [{ id: 7, name: 'Uyd Tedarik', vkn: '123', total_spend: 500, order_count: 2 }], basis: {}, tablo_ozet: OZET(1, 12) } }
      if (p === '/api/views') return { status: 200, body: [] }
      return { status: 200, body: {} }
    }
    const { calls } = mockServer(h)
    renderApp('/tedarikciler?tf=vkn:icerir:12')
    const serit = await screen.findByRole('region', { name: 'Bu tablo' })
    expect(await within(serit).findByTestId('tablo-ozet')).toHaveTextContent('1 / 12 satır')
    await waitFor(() => {
      const l = listeCagrilari(calls, '/api/suppliers/', (q) => q.get('page_size') === '500')
      expect(l.at(-1) && new URLSearchParams(l.at(-1)!.search).getAll('tf')).toEqual(['vkn:icerir:12'])
    })
    const sayac = listeCagrilari(calls, '/api/suppliers/', (q) => q.get('page_size') === '1')
    expect(sayac.length).toBeGreaterThan(0)
    for (const c of sayac) expect(new URLSearchParams(c.search).getAll('tf')).toEqual([])
    const grid = await screen.findByRole('grid', { name: 'Tedarikçi listesi' })
    expect(await within(grid).findByText('Uyd Tedarik')).toBeInTheDocument()
    for (const b of ['Tedarikçi', '6 ay', 'Karne', 'Tam teslim']) expect(within(grid).getAllByText(b).length).toBeGreaterThan(0)
    expect(within(grid).queryByText('VKN')).toBeNull() // katalogda var ama varsayılan görünümde gizli
  })
})

describe('Ürünler — tablo filtresi', () => {
  it('tf liste isteğine gider; sonuç satırı; katalog sütunu ham satırdan okunur', async () => {
    const h: Handler = (url) => {
      const p = url.pathname
      if (p === '/api/auth/me') return { status: 200, body: ADMIN }
      if (p === '/api/analytics/companies') return { status: 200, body: COMPANIES }
      if (p === '/api/tablolar/urunler/sutunlar')
        return { status: 200, body: katalog('urunler', [s('code'), s('name', { siralanir: true }), s('total_spend', { tur: 'para', siralanir: true }), s('currency', { tur: 'durum' }), s('category_name', { tur: 'durum' })]) }
      if (p === '/api/products/') return { status: 200, body: { total: 1, data: [{ product_id: 4, code: 'U-4', name: 'Uyd Vida', total_spend: 40, currency: 'TL', category_name: 'Uyd Kategori' }], counts: {}, basis: null, tablo_ozet: OZET(1, 30) } }
      if (p === '/api/views') return { status: 200, body: [] }
      return { status: 200, body: {} }
    }
    const { calls } = mockServer(h)
    renderApp('/urunler?tf=currency:in:TL&sutunlar=name,category_name')
    const serit = await screen.findByRole('region', { name: 'Bu tablo' })
    expect(await within(serit).findByTestId('tablo-ozet')).toHaveTextContent('1 / 30 satır')
    await waitFor(() => {
      const l = listeCagrilari(calls, '/api/products/', (q) => q.get('page_size') === '500')
      expect(l.at(-1) && new URLSearchParams(l.at(-1)!.search).getAll('tf')).toEqual(['currency:in:TL'])
    })
    const grid = await screen.findByRole('grid', { name: 'Ürün listesi' })
    expect(grid).toHaveTextContent('Uyd Vida')
    expect(grid).toHaveTextContent('Uyd Kategori') // katalog sütunu ham satırdan (kimlik product_id)
  })
})

describe('Teklifler — grup ve Tasarruf tablosu filtresi', () => {
  const h: Handler = (url) => {
    const p = url.pathname
    if (p === '/api/auth/me') return { status: 200, body: ADMIN }
    if (p === '/api/analytics/companies') return { status: 200, body: COMPANIES }
    if (p === '/api/tablolar/teklifler/sutunlar') return { status: 200, body: katalog('teklifler', [s('product_name'), s('currency', { tur: 'durum' }), s('quote_count', { tur: 'sayi', siralanir: true })]) }
    if (p === '/api/tablolar/tasarruf/sutunlar') return { status: 200, body: katalog('tasarruf', [s('product_code'), s('product_name'), s('currency', { tur: 'durum' }), s('saving', { tur: 'sayi', siralanir: true })]) }
    if (p === '/api/quotes/comparisons')
      return { status: 200, body: { total: 1, data: [{ key: 'A1|D-1|U-1', product_name: 'Uyd Grup Ürün', currency: 'EUR', quote_count: 2, status: 'computed' }], basis: {}, tablo_ozet: OZET(1, 5) } }
    if (p === '/api/quotes/savings')
      return { status: 200, body: { total: 1, data: [{ product_id: 1, product_code: 'U-1', product_name: 'Uyd Tasarruf Ürün', currency: 'EUR', saving: 20, items: 1 }], totals_by_currency: {}, basis: {}, tablo_ozet: OZET(1, 2) } }
    if (p === '/api/views') return { status: 200, body: [] }
    return { status: 200, body: {} }
  }
  it('grup: tf karşılaştırma listesine gider; sonuç satırı', async () => {
    const { calls } = mockServer(h)
    renderApp('/teklifler?tf=currency:in:EUR')
    const serit = await screen.findByRole('region', { name: 'Bu tablo' })
    expect(await within(serit).findByTestId('tablo-ozet')).toHaveTextContent('1 / 5 satır')
    await waitFor(() => {
      const l = listeCagrilari(calls, '/api/quotes/comparisons', () => true)
      expect(l.at(-1) && new URLSearchParams(l.at(-1)!.search).getAll('tf')).toEqual(['currency:in:EUR'])
    })
    // Tasarruf isteği grup sekmesinin filtresini TAŞIMAZ (ayrı tablo)
    for (const c of listeCagrilari(calls, '/api/quotes/savings', () => true)) expect(new URLSearchParams(c.search).getAll('tf')).toEqual([])
  })
  it('Tasarruf: tf tasarruf listesine gider; sonuç satırı', async () => {
    const { calls } = mockServer(h)
    renderApp('/teklifler?sekme=tasarruf&tf=saving:gt:10')
    const serit = await screen.findByRole('region', { name: 'Bu tablo' })
    expect(await within(serit).findByTestId('tablo-ozet')).toHaveTextContent('1 / 2 satır')
    await waitFor(() => {
      const l = listeCagrilari(calls, '/api/quotes/savings', () => true)
      expect(l.at(-1) && new URLSearchParams(l.at(-1)!.search).getAll('tf')).toEqual(['saving:gt:10'])
    })
    for (const c of listeCagrilari(calls, '/api/quotes/comparisons', () => true)) expect(new URLSearchParams(c.search).getAll('tf')).toEqual([])
    expect(await screen.findByRole('grid', { name: 'Tasarruf bulunan ürünler' })).toHaveTextContent('Uyd Tasarruf Ürün')
  })
})
