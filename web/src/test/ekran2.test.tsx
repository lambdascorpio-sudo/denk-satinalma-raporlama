/**
 * Tur 4 Dalga 2 — M1 sonrası ekran güncellemeleri (E1–E7).
 * Her bağlanan uç için: alan var → gösterilir · alan yok → "veri yok" (0 değil) · para birimleri toplanmaz ·
 * Excel bağlantısı ekrandaki süzgeci taşır.
 */
import { describe, expect, it } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ADMIN, COMPANIES, excelOgesi, hizaUyumsuzlari, KPIS, menudenAl, mockServer, renderApp, type Handler } from './harness'
import { buildPerformansSentence, parseFirmOtif } from '../pages/PerformansPage'
import { ZAYIF_HALKA_MIN_KALEM, parseScorecardList, weakestLink } from '../pages/satinalma/veri'
import { parseSavings, priceText } from '../pages/TekliflerPage'
import { abcFromSummary, parsePareto, parseSingleSource, strategicSingle, parseKraljic } from '../pages/AnalizPage'
import { parseRisk } from '../pages/ozet/veri'
import { minTableWidth } from '../ui'
import { parseSupplierPage } from '../pages/satinalma/veri'
import { parseRiskData } from '../pages/satinalma/veri'
import { SECILI_KALEM_SINIRI, itemsExportUrl, parseItemPage } from '../pages/SiparislerPage'

type Res = { status: number; body?: unknown; headers?: Record<string, string> }
/** Sunucu gibi: X-Basis ASCII (\u kaçışlı) JSON — başlık Latin-1 dışı karakter taşıyamaz. */
const asciiJson = (v: unknown) => JSON.stringify(v).replace(/[^\x20-\x7e]/g, (c) => '\\u' + c.charCodeAt(0).toString(16).padStart(4, '0'))
const ok = (body: unknown, basis?: unknown): Res => ({ status: 200, body, headers: basis ? { 'x-basis': asciiJson(basis) } : undefined })
const text = (parts: ReturnType<typeof buildPerformansSentence>) => parts.map((p) => (typeof p === 'string' ? p : p.text)).join('')

function handler(over: Record<string, (url: URL) => Res> = {}): Handler {
  return (url) => {
    const o = over[url.pathname]
    if (o) return o(url)
    switch (url.pathname) {
      case '/api/auth/me':
        return ok(ADMIN)
      case '/api/analytics/companies':
        return ok(COMPANIES)
      case '/api/analytics/kpis':
        return ok(KPIS)
    }
    return undefined
  }
}

// ── Performans (E3) ─────────────────────────────────────────────────────────

const KARNE = (id: number, name: string, items: number, otif: number | null, extra: Record<string, unknown> = {}) => ({
  supplier_id: id,
  supplier_name: name,
  total_items: items,
  order_count: 2,
  otif_pct: otif,
  invoice_pct: 90,
  price_stability: null,
  speed_score: 70,
  trend_score: null,
  total_score: 80,
  total_score_dims: 3,
  null_reasons: { price_stability: 'aynı ürün + para birimi + ölçü biriminde ≥2 fiyat yok', trend_score: 'önceki dönemde kalem yok' },
  otif_6m: [
    { month: '2026-06', otif_pct: null, otif_n: 0 },
    { month: '2026-07', otif_pct: otif, otif_n: items },
  ],
  ...extra,
})

describe('Performans · karne (E3)', () => {
  it('en zayıf halka: eşik altı küçük örneklem (2 kalem %0) manşete çıkmaz', () => {
    const rows = parseScorecardList([KARNE(1, 'Küçük', 2, 0), KARNE(2, 'Büyük zayıf', 40, 55), KARNE(3, 'Büyük iyi', 90, 95)])
    expect(weakestLink(rows)?.name).toBe('Büyük zayıf')
    expect(weakestLink(parseScorecardList([KARNE(1, 'Küçük', 2, 0)]))).toBeNull() // eşiği geçen yoksa manşet yok
    const s = text(buildPerformansSentence({ ...parseKpisLike(), otif: 70 } as never, null, weakestLink(rows), null))
    expect(s).toContain('en zayıf halka Büyük zayıf')
    expect(s).not.toContain('Küçük')
  })

  it('ekran: 5 boyut, null boyut "veri yok" + API nedeni; eşik yazılı; firma OTIF tek kırılım çağrısı', async () => {
    const srv = mockServer(
      handler({
        '/api/analytics/supplier-scorecard': () =>
          ok([KARNE(1, 'Küçük Ltd', 2, 0), KARNE(2, 'Zayıf AŞ', 40, 55)], {
            excluded_under_2_orders: 4,
            null_dimension_counts_eligible: { otif_pct: 0, invoice_pct: 0, price_stability: 2, speed_score: 0, trend_score: 2 },
            total_score_null_eligible: 0,
            total_score_rule: 'dolu boyutların ortalaması',
            min_dims_for_total: 3,
          }),
        '/api/analytics/breakdown': () => ok({ rows: [{ key: 3, kind: 'deger', label: 'Üç A.Ş.', value: 64.5, n: 200 }], basis: {} }),
        '/api/analytics/lead-time': () => ok({ stats: {}, histogram: {}, basis: {} }),
      }),
    )
    renderApp('/performans')
    await screen.findByText('Tedarikçi karnesi · 5 boyut')
    const tablo = await screen.findByRole('grid', { name: 'Tedarikçi karnesi' })
    expect(within(tablo).getByText('Zayıf AŞ')).toBeInTheDocument()
    expect(within(tablo).queryByText('Küçük Ltd')).toBeNull() // varsayılan: eşik üstü
    const nulls = within(tablo).getAllByTestId('karne-null')
    expect(nulls.some((n) => n.getAttribute('title')?.includes('≥2 fiyat yok'))).toBe(true)
    expect(screen.getByText(new RegExp(`${ZAYIF_HALKA_MIN_KALEM} kalem eşiği ekranın sabitidir`))).toBeInTheDocument()
    expect(screen.getByTestId('karne-dayanak').textContent).toContain('Fiyat istikrarı 2')
    // Tümü → küçük tedarikçi de listelenir
    await userEvent.click(screen.getByRole('radio', { name: /Tümü · 2/ }))
    expect(await within(tablo).findByText('Küçük Ltd')).toBeInTheDocument()
    // firma OTIF: 14 ayrı /kpis yerine tek breakdown; kırılımda olmayan firma veri yok
    expect(await screen.findByText(/Beş Ltd\.: bu firmada teslim durumu bilinen kalem yok/)).toBeInTheDocument()
    const bd = srv.calls.filter((c) => c.path === '/api/analytics/breakdown')
    expect(bd.length).toBeGreaterThan(0)
    expect(bd.every((c) => c.search.includes('dim=firma') && c.search.includes('measure=otif'))).toBe(true)
    expect(srv.calls.filter((c) => c.path === '/api/analytics/kpis' && c.search.includes('company_id=5'))).toHaveLength(0)
  })

  it('firma kırılımı: null değer 0 olmaz; "deger" dışı satır firma sayılmaz', () => {
    const r = parseFirmOtif({ rows: [{ key: 3, kind: 'deger', label: 'A', value: null, n: 0 }, { key: null, kind: 'diger', label: 'Diğer', value: 50, n: 3 }] })
    expect(r.rows).toEqual([{ id: 3, name: 'A', otif: null, n: 0 }])
  })
})

// ── Teklifler (E5) ──────────────────────────────────────────────────────────

const Q_SUMMARY = {
  total_groups: 4,
  overpaid_by_currency: { TRY: 1000, EUR: 22050 },
  top_overpaid_products: {},
  basis: { groups_overpaid_computed: 3, overpaid_not_computed: {}, quotes_total: 10, quotes_used: 10, excluded_quotes: {} },
}
const Q_GROUP = {
  key: 'G1',
  product_code: 'FK',
  product_name: 'Filtre kağıdı',
  currency: 'EUR',
  quote_count: 3,
  min_price: 4.6,
  max_price: 5.1,
  overpaid_status: 'computed',
  overpaid: 22050,
  winner: { supplier_name: 'Kazanan', quote_price: 4.93, ordered_qty: 67810, order_nos: [], order_ids: [] },
}
const SAVINGS = {
  total: 2,
  data: [
    { product_id: 402, product_code: 'FK', product_name: 'Filtre kağıdı', currency: 'EUR', items: 8, orders: 4, quantity: 100, actual_amount: 500, cheapest_amount: 460, saving: 40, items_with_saving: 5, min_quote_price: 4.6 },
    { product_id: 7, product_code: 'KB', product_name: 'Kablo', currency: 'TL', items: 3, orders: 1, quantity: 10, actual_amount: 900, cheapest_amount: 600, saving: 300, items_with_saving: 1, min_quote_price: 60 },
  ],
  totals_by_currency: { TL: { products: 1, items: 3, saving: 300, items_with_saving: 1 }, EUR: { products: 1, items: 8, saving: 40, items_with_saving: 5 } },
  basis: {
    tanim: 'kalem başına (birim fiyat − en ucuz teklif) × miktar',
    window_days: 365,
    items_total: 20,
    items_matched: 11,
    matched_by: { talep: 11, pencere: 0 },
    olasi_teklif: { kalem: 3 },
    items_with_saving: 6,
    already_at_or_below_min: 5,
    excluded: { no_quote_for_product: 9, other_currency: 0 },
    excluded_reasons: { no_quote_for_product: 'bu ürün için teklif yok', other_currency: 'başka para birimi' },
  },
}

describe('Teklifler (E5) · fiyat basamağı, durum sekmeleri, tasarruf bulucu', () => {
  it('küçük birim fiyat gerekli basamakla: en ucuz ≠ seçilen görünür; ≥ 1 en az 2 ondalık (Tur 90-C KAPI)', () => {
    expect(priceText(4.6, [4.93])).toBe('4,60')
    expect(priceText(4.93, [4.6])).toBe('4,93')
    expect(priceText(4.6, [4.6])).toBe('4,60')
    expect(priceText(1250, [1300])).toBe('1.250,00')
    expect(priceText(null, [1])).toBeNull()
  })

  it('tasarruf: para birimi başına ayrı, toplanmaz; tanım API basis’ten; yoksa "veri yok" der', () => {
    const sv = parseSavings(SAVINGS)!
    expect(sv.byCur.map((c) => [c.currency, c.saving])).toEqual([
      ['TL', 300],
      ['EUR', 40],
    ])
    expect(sv.excluded).toEqual([{ reason: 'no_quote_for_product', text: 'bu ürün için teklif yok', count: 9 }]) // 0 sayaç gösterilmez
    expect(parseSavings({ ...SAVINGS, basis: {} })?.tanim).toBeNull()
  })

  it('ekran: durum sekmesi ve para birimi sunucu süzgecine gider; Excel aynı süzgeci taşır; tasarruf ayrı etiketli', async () => {
    const srv = mockServer(
      handler({
        '/api/quotes/summary': () => ok(Q_SUMMARY),
        '/api/quotes/comparisons': () => ok({ total: 1, page: 1, page_size: 200, data: [Q_GROUP], basis: { status_filters: { fark_var: 'fazla ödenen hesaplandı ve > 0' } } }),
        '/api/quotes/savings': () => ok(SAVINGS),
      }),
    )
    renderApp('/teklifler?pb=EUR')
    const tablo = await screen.findByRole('grid', { name: 'Teklif grupları' })
    expect(within(tablo).getByText('4,60')).toBeInTheDocument()
    expect(within(tablo).getByText('4,93')).toBeInTheDocument()
    // T10C: üst sekmeler Grup karşılaştırma · Tasarruf; durum süzgeci "⋯" menüsünde (etkin olan "Etkin süzgeç" çipi)
    expect(screen.getByRole('tab', { name: /Grup karşılaştırma/ })).toHaveAttribute('aria-selected', 'true')
    await userEvent.click(screen.getByRole('button', { name: 'Daha fazla' }))
    await userEvent.click(await screen.findByRole('menuitem', { name: /Fark var/ }))
    await waitFor(() => expect(srv.calls.some((c) => c.path === '/api/quotes/comparisons' && c.search.includes('status=fark_var') && c.search.includes('currency=EUR'))).toBe(true))
    // Tur 39: özet cümlesinin info simgesi (durum kuralı) Teklifler'de kalktı
    expect(screen.queryByTestId('teklif-durum-kurali')).toBeNull()
    const href = menudenAl('teklif-excel').getAttribute('data-url') ?? ''
    expect(href).toContain('/api/export/quotes.xlsx')
    expect(href).toContain('status=fark_var')
    expect(href).toContain('currency=EUR')
    // tasarruf: kendi sekmesi + kendi bulgu satırı; iki para birimi iki ayrı sayı, toplam (340) yok; iki tanım ayrı etiketli
    await userEvent.click(screen.getByRole('tab', { name: /Tasarruf/ }))
    expect(await screen.findByRole('grid', { name: 'Tasarruf bulunan ürünler' })).toBeInTheDocument()
    // Tur 39 (karar): Teklifler özet cümlesinde "Ayrıntı" yok — tanım/para birimi dökümü ekranda değil
    expect(screen.queryByTestId('bulgu-ayrinti')).toBeNull()
    expect(screen.queryByTestId('tasarruf-pb')).toBeNull()
  })
})

// ── Siparişler · kalem görünümü (E6) ────────────────────────────────────────

const ITEM = (id: number, o: Record<string, unknown> = {}) => ({
  item_id: id,
  order_id: 1,
  order_no: `S${id}`,
  approval_date: '2026-06-01',
  company_code: '01',
  supplier_id: 45,
  supplier_name: 'Tedarikçi',
  product_id: 7,
  product_code: 'VD',
  product_name: `Vida ${id}`,
  quantity: 10,
  unit_price: 4.63,
  currency: 'EUR',
  amount_excl_tax: 46.3,
  price_avg: 4.6,
  price_avg_n: 3,
  price_deviation_pct: 0.65,
  ...o,
})
const ITEMS = (rows: unknown[]) => ({
  total: rows.length,
  paging: { limit: 500, offset: 0 },
  data: rows,
  totals: {
    item_count: rows.length,
    by_currency: [
      { currency: 'EUR', item_count: 1, amount: 46.3, amount_try: 1800, avg_deviation_pct: 0.65, deviation_n: 1 },
      { currency: 'TL', item_count: 1, amount: 900, amount_try: 900, avg_deviation_pct: null, deviation_n: 0 },
    ],
  },
  basis: { deviation: '(birim fiyat − ortalama) / ortalama × 100', price_avg_scope: 'yıl + firma süzgeci', deviation_null: { total: 1, under_min_items: 1 } },
})

describe('Siparişler · kalem görünümü (E6)', () => {
  it('para birimi başına ayrı toplam (toplanmaz); sapma yoksa null (0 değil)', () => {
    const p = parseItemPage(ITEMS([ITEM(1), ITEM(2, { currency: 'TL', unit_price: 900, price_avg: null, price_deviation_pct: null })]))
    expect(p.byCur.map((c) => [c.currency, c.amount])).toEqual([
      ['EUR', 46.3],
      ['TL', 900],
    ])
    expect(p.byCur[1]?.avgDeviation).toBeNull()
    expect(p.rows[1]?.deviation).toBeNull()
    expect(p.deviationRule).toContain('ortalama')
  })

  it('seçili kalem Excel’i: süzgeç + tekrarlı item_ids; sınır 1000', () => {
    const u = itemsExportUrl({ year: 2026, currency: 'EUR', min_sapma: 20 }, [5, 9])
    expect(u).toMatch(/^\/api\/export\/order-items\.xlsx\?/)
    expect(u).toContain('year=2026')
    expect(u).toContain('currency=EUR')
    expect(u).toContain('min_sapma=20')
    expect(u).toContain('item_ids=5&item_ids=9')
    expect(itemsExportUrl({})).toBe('/api/export/order-items.xlsx')
    expect(SECILI_KALEM_SINIRI).toBe(1000)
  })

  it('ekran: kalem görünümü sapma + ortalama; birim fiyat gerekli basamak; >1000 seçimde açık uyarı', async () => {
    const many = Array.from({ length: 1001 }, (_, i) => ITEM(i + 1))
    many[1] = ITEM(2, { currency: 'TL', unit_price: 900, price_avg: null, price_deviation_pct: null, product_name: 'Tek kalem' })
    const srv = mockServer(
      handler({
        '/api/orders/items': () => ok(ITEMS(many)),
        '/api/orders/': () => ok({ total: 0, data: [], basis: {} }),
      }),
    )
    renderApp('/siparisler?gorunum=kalem&firma=3')
    const grid = await screen.findByRole('grid', { name: 'Sipariş kalemleri' })
    expect(within(grid).getAllByText('4,63 EUR').length).toBeGreaterThan(0)
    expect(within(grid).getAllByText('4,60').length).toBeGreaterThan(0)
    const pb = screen.getByTestId('kalem-pb')
    expect(pb.textContent).toContain('sapması hesaplanan 0 kalem') // TL: sapma hesaplanan kalem yok — sıfır sayılır, ortalama uydurulmaz
    expect(srv.calls.some((c) => c.path === '/api/orders/items' && c.search.includes('company_id=3'))).toBe(true)
    expect(menudenAl('kalem-excel').getAttribute('data-url')).toContain('company_id=3')
    await userEvent.click(within(grid).getByRole('checkbox', { name: 'Tümünü seç' }))
    expect(await screen.findByText(/1\.001 kalem seçili — Excel en çok 1\.000 kalem alır/)).toBeInTheDocument()
    expect(screen.queryByTestId('kalem-secili-excel')).toBeNull()
  })
})

// ── Analiz (E1, E2, E7) ─────────────────────────────────────────────────────

const PARETO_BASIS = {
  spend_total: 1000,
  product_groups: 300,
  returned: 2,
  truncated_groups: 298,
  unknown_product_items: 0,
  class_summary: { A: { products: 20, spend: 800, single_source_products: 3 }, B: { products: 60, spend: 150, single_source_products: 2 }, C: { products: 220, spend: 50, single_source_products: 0 } },
  class_summary_products: 300,
}
const RISK_SINGLE = {
  single_source_products: [{ product_id: 11, product_name: 'Stratejik tek', supplier_id: 45, supplier_name: 'T', total_spend: 500 }],
  late_invoice_suppliers: [],
  old_pending_orders: [],
  totals: { single_source_products: { count: 1, amount: 500 } },
  basis: { single_source_products: { tanim: 'RİSK TANIMI: 12 ay, en az 2 sipariş, 50.000 TL' } },
}

describe('Analiz (E1, E2, E7)', () => {
  it('E2: sınıf özeti TÜM ürünlerden; 200 sınırı "sınıfı bilinemez" yaratmaz', () => {
    const p = parsePareto([], PARETO_BASIS)
    const abc = abcFromSummary(p.basis!, [])
    expect(abc?.fromServer).toBe(true)
    expect(abc?.classes.map((c) => [c.cls, c.products, c.single])).toEqual([
      ['A', 20, 3],
      ['B', 60, 2],
      ['C', 220, 0],
    ])
    expect(abc?.unlisted.classKnown).toBe(true)
    expect(abcFromSummary(parsePareto([], { ...PARETO_BASIS, class_summary: undefined }).basis!, [])).toBeNull() // özet yoksa uydurulmaz
  })

  it('E1: Kraljic yalnız bölge; tek kaynak Risk kimlik kümesinden (tedarikçi sayısı 1 olsa bile küme dışıysa değil)', () => {
    const k = parseKraljic([
      { product_id: 11, product_name: 'Stratejik tek', supplier_count: 1, quadrant: 'strategic' },
      { product_id: 12, product_name: 'Stratejik bir tedarikçi ama eşik altı', supplier_count: 1, quadrant: 'strategic' },
    ])
    const single = parseSingleSource(RISK_SINGLE)
    expect(strategicSingle(k, single.ids).map((i) => i.productId)).toEqual([11])
    expect(single.tanim).toContain('RİSK TANIMI')
  })

  it('ekran: ABC tablosu sunucu özetinden; Kraljic noktası ürün çekmecesini açar', async () => {
    const srv = mockServer(
      handler({
        '/api/analytics/pareto': () => ok([{ product_id: 11, product_name: 'Stratejik tek', total_spend: 500, supplier_count: 1 }, { product_id: 12, product_name: 'Diğer', total_spend: 100, supplier_count: 1 }], PARETO_BASIS),
        '/api/analytics/kraljic': () => ok([{ product_id: 11, product_name: 'Stratejik tek', total_spend: 500, supplier_count: 1, spend_score: 90, risk_score: 80, quadrant: 'strategic' }], {}),
        '/api/analytics/risk': () => ok(RISK_SINGLE),
        '/api/analytics/sankey': () => ok([]),
        '/api/analytics/product/11': () => ok({ product: { id: 11, name: 'Stratejik tek' } }),
      }),
    )
    renderApp('/analiz')
    const abc = await screen.findByRole('grid', { name: 'ABC sınıfları' })
    expect(within(abc).getByText('220')).toBeInTheDocument() // C sınıfı: listede olmayan ürünler dahil
    // mesaj18: kaynak cümlesi (i) içinde
    fireEvent.click(screen.getByRole('button', { name: 'Sınıf kaynağı: açıklama' }))
    expect(screen.getByTestId('abc-kaynak').textContent).toContain('tüm 300 üründen')
    expect(screen.queryByText(/sınıfı bilinemez/)).toBeNull()
    expect(srv.calls.some((c) => c.path === '/api/analytics/risk' && c.search.includes('limit=500'))).toBe(true)
    const dot = await screen.findByRole('button', { name: /Stratejik tek .*tek kaynak \(Risk tanımı\)/ })
    await userEvent.click(dot)
    await waitFor(() => expect(screen.getByTestId('location').textContent).toContain('cekmece=urun%3A11'))
  })
})

// ── Risk / Özet (E7) ────────────────────────────────────────────────────────

const RISK_IDS = {
  single_source_products: [{ product_id: 11, product_name: 'Ürün 11', supplier_id: 45, supplier_name: 'Tek T', total_spend: 300000 }],
  late_invoice_suppliers: [{ supplier_id: 46, supplier_name: 'Geç F', count: 2, total_amount: 40000 }],
  old_pending_orders: [{ order_id: 77, order_no: 'S77', supplier_id: 45, supplier_name: 'Tek T', approval_date: '2026-01-01', age_days: 200, total_spend: 25000 }],
  totals: { single_source_products: { count: 1, amount: 300000 }, late_invoice_suppliers: { count: 1, amount: 40000, item_count: 2 }, old_pending_orders: { count: 1, amount: 25000 } },
  basis: {
    single_source_products: { tanim: 'tek kaynak tanımı' },
    late_invoice_suppliers: { tanim: 'geç fatura tanımı' },
    old_pending_orders: { tanim: 'gecikmiş tanımı', reference_date: '2026-07-23', threshold_days: 60, filter_applied: true, order_count: 1, item_count: 1 },
  },
}

describe('Risk / Özet (E7)', () => {
  it('kimlikler ayrıştırılır; eşik API’den, yoksa null (sabit 90 uydurulmaz)', () => {
    const r = parseRiskData(RISK_IDS)!
    expect(r.old[0]?.orderId).toBe(77)
    expect(r.late[0]?.supplierId).toBe(46)
    expect(r.single[0]?.productId).toBe(11)
    expect(r.oldThresholdDays).toBe(60)
    expect(parseRiskData({ ...RISK_IDS, basis: {} })?.oldThresholdDays).toBeNull()
    const o = parseRisk(RISK_IDS)
    expect([o.oldOrders[0]?.orderId, o.lateInvoice[0]?.supplierId, o.singleSource[0]?.productId, o.basis.old?.thresholdDays]).toEqual([77, 46, 11, 60])
  })

  it('ekran: satır → kimlikle çekmece (ada göre arama yok); eşik 60 yazılır', async () => {
    const srv = mockServer(
      handler({
        '/api/analytics/risk': () => ok(RISK_IDS),
        '/api/orders/77': () => ok({ order: { id: 77, order_no: 'S77' }, items: [] }),
        '/api/suppliers/46': () => ok({ supplier: { id: 46, name: 'Geç F' }, company_breakdown: [], top_products: [], monthly_trend: [] }),
        '/api/analytics/product/11': () => ok({ product: { id: 11, name: 'Ürün 11' } }),
      }),
    )
    renderApp('/risk?tur=gecikmis')
    // T10C: Gecikmiş sekmesinin bulgu cümlesi eşiği ayardan yazar (sabit 90 uydurulmaz)
    await waitFor(() => expect(screen.getByTestId('bulgu-cumle')).toHaveTextContent(/60 günü aştı/))
    expect(screen.queryByText(/90 gün/)).toBeNull()
    const loc = () => screen.getByTestId('location').textContent ?? ''
    await userEvent.dblClick(within(screen.getByRole('grid', { name: 'Gecikmiş siparişler' })).getByText('S77'))
    await waitFor(() => expect(loc()).toContain('cekmece=siparis%3A77'))
    expect(srv.calls.some((c) => c.path === '/api/orders/' && c.search.includes('search='))).toBe(false)
  })
})

// ── Mali İşler (E4) ─────────────────────────────────────────────────────────

describe('Mali İşler (E4)', () => {
  it('minTableWidth: sabit + minmax alt sınırı + boşluk + kenar; seçim sütunu dahil', () => {
    expect(minTableWidth([{ width: '100px' }, { width: 'minmax(50px, 1fr)' }])).toBe(100 + 50 + 12 + 32)
    expect(minTableWidth([{ width: '100px' }], { selectable: true })).toBe(100 + 32 + 12 + 32)
    expect(minTableWidth([{}])).toBe(120 + 32)
  })

  // Tur 5 E2a: Nakit ve vade ekranı r2'ye yükseltildi (/api/analiz/nakit) — ekran testleri t5e2a-analiz-ekranlari.test.tsx
})

// ── Tedarikçiler ────────────────────────────────────────────────────────────

const SUP = (id: number, o: Record<string, unknown> = {}) => ({
  id,
  name: `Tedarikçi ${id}`,
  order_count: 5,
  total_spend: 1_000_000,
  missing_rate_items: 0,
  spend_share_pct: 12.5,
  segment: 'strategic',
  is_strategic: true,
  is_single_source: false,
  trend_6m: [
    { month: '2026-06', spend: 10, order_count: 1 },
    { month: '2026-07', spend: null, order_count: 1 },
  ],
  risk: { single_source_products: 2, delayed_orders: 0, delivered_uninvoiced_items: 3 },
  ...o,
})
const SUP_BASIS = { grand_total_try: 8_000_000, kur_kurali: 'KUR KURALI', trend_months: ['2026-02', '2026-07'], sekme: { stratejik: 'STRATEJİK TANIMI', tek_kaynakli: 'TEK KAYNAKLI TANIMI' }, risk_tanim: {} }

describe('Tedarikçiler · kur çevrimli, pay, eğilim, risk, sekmeler', () => {
  it('ayrıştırma: kursuz ay null kalır (0 değil); risk ve pay API’den', () => {
    const p = parseSupplierPage({ total: 1, data: [SUP(1, { risk: undefined, spend_share_pct: null })], basis: SUP_BASIS })
    expect(p.rows[0]?.trend6m[1]?.spend).toBeNull()
    expect(p.rows[0]?.risk).toBeNull()
    expect(p.rows[0]?.share).toBeNull()
    expect(p.basis?.sekme.stratejik).toBe('STRATEJİK TANIMI')
  })

  it('ekran: Stratejik sekmesi sunucu süzgeci; tanım API’den; Excel aynı sekmeyle', async () => {
    const srv = mockServer(
      handler({
        '/api/suppliers/': (url) => ok({ total: url.searchParams.get('sekme') ? 1 : 2, data: url.searchParams.get('sekme') ? [SUP(1)] : [SUP(1), SUP(2, { missing_rate_items: 3 })], basis: SUP_BASIS }),
        '/api/analytics/supplier-scorecard': () => ok([]),
      }),
    )
    renderApp('/tedarikciler')
    const grid = await screen.findByRole('grid', { name: 'Tedarikçi listesi' })
    expect(within(grid).getAllByText('%12,5').length).toBe(2)
    // Tur 56 EK-2: sütun hizası türden — başlık ve hücre aynı
    expect(grid.querySelectorAll('.dui-table__cell[class*="dui-tur-"]').length).toBeGreaterThan(0)
    expect(hizaUyumsuzlari(grid)).toEqual([])
    expect(within(grid).getAllByText(/2 tek kaynak · 3 faturasız/).length).toBeGreaterThan(0)
    // T10B2: sekme satırı yok — Stratejik "⋯" menüsünde, etkin görünüm çip
    await userEvent.click((screen.getByTestId('sayfa-eylemleri').querySelector('[aria-haspopup="menu"]') as HTMLElement))
    await userEvent.click(await screen.findByRole('menuitem', { name: /Stratejik tedarikçiler 1/ }))
    await waitFor(() => expect(srv.calls.some((c) => c.path === '/api/suppliers/' && c.search.includes('sekme=stratejik') && c.search.includes('page_size=500'))).toBe(true))
    // Tur 39: özet cümlesinin info simgesi (liste kuralı) Tedarikçiler'de kalktı
    expect(screen.queryByTestId('tedarikci-kurali')).toBeNull()
    // Mesaj 40 (Tur 52 P1): Excel eylem çubuğunda, adı hep "Excel"
    const excel = excelOgesi()
    expect(excel.getAttribute('data-url')).toContain('/api/export/suppliers.xlsx')
    expect(excel.getAttribute('data-url')).toContain('sekme=stratejik')
  })
})

function parseKpisLike() {
  return { otif: null, leadTime: null, basis: null }
}
