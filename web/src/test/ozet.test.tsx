import { describe, expect, it } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler, bilgiMetni } from './harness'
import { buildComparison, buildDecision } from '../pages/ozet/karar'
import { ParaninYolu, defaultMiddle, riskMarkers } from '../pages/ozet/ParaninYolu'
import { parseFlowBasis, parseFlows, parseKpis, parseRisk, parseTrend } from '../pages/ozet/veri'

const basis = (n: number) => ({
  order_count: 10,
  item_count: 40,
  date_range: { min: '2026-01-02', max: '2026-07-30' },
  avg_lead_time: { n: 30, missing_stock_date: 10 },
  otif_pct: { n: 40, missing_delivery_status: 0 },
  total_spend: { n, missing_amount: 0, non_try_items: 2, missing_rate: 0, zero_because_no_data: n === 0 },
})
const KPI_2026 = { order_count: 10, supplier_count: 4, total_spend: 1_120_000, otif_pct: 80, avg_lead_time: 12, basis: basis(40) }
const KPI_2025 = { order_count: 9, supplier_count: 4, total_spend: 1_000_000, otif_pct: 70, avg_lead_time: 15, basis: basis(38) }
const TREND_2026 = [
  { month: '2026-01', total_spend: 520_000, order_count: 5 },
  { month: '2026-02', total_spend: 600_000, order_count: 5 },
]
const TREND_2025 = [
  { month: '2025-01', total_spend: 500_000, order_count: 4 },
  { month: '2025-02', total_spend: 500_000, order_count: 5 },
]
const SANKEY = [
  { company: 'Firma A', category: 'Diğer', supplier: 'Tedarikçi X', value: 700_000 },
  { company: 'Firma B', category: 'Diğer', supplier: 'Tedarikçi Y', value: 420_000 },
]
const RISK = {
  single_source_products: [{ product_name: 'Ürün 1', supplier_count: 1, total_spend: 300_000 }],
  late_invoice_suppliers: [{ supplier_name: 'Tedarikçi Y', count: 2, total_amount: 40_000 }],
  old_pending_orders: [{ order_no: '52', supplier_name: 'Tedarikçi X', approval_date: '2026-01-02', age_days: 200, total_spend: 25_000 }],
  basis: {
    single_source_products: { single_source_groups: 1, returned: 1, unknown_product_items: 0 },
    late_invoice_suppliers: { supplier_groups: 1, item_count: 2, returned: 1, delivered_missing_invoice_status: 0 },
    old_pending_orders: { order_count: 1, returned: 1, excluded_null_delivery_status: 0, filter_applied: false },
  },
}

const ozetHandler: Handler = (url) => {
  const y = url.searchParams.get('year')
  switch (url.pathname) {
    case '/api/auth/me':
      return { status: 200, body: ADMIN }
    case '/api/analytics/companies':
      return { status: 200, body: COMPANIES }
    case '/api/analytics/kpis':
      return { status: 200, body: y === '2025' ? KPI_2025 : KPI_2026 }
    case '/api/analytics/monthly-trend':
      // yıl süzgeçsiz çağrı gerçek API gibi TÜM yılları döner (X1 çipi/Özet kilidi bu çağrıdan karar verir)
      return { status: 200, body: y === '2025' ? TREND_2025 : y ? TREND_2026 : [...TREND_2025, ...TREND_2026] }
    case '/api/analytics/sankey':
      return { status: 200, body: SANKEY }
    case '/api/analytics/risk':
      return { status: 200, body: RISK }
  }
  return undefined
}

describe('Özet ekranı (gerçek API sözleşmesiyle)', () => {
  it('harcama farkı NÖTR ("arttı · bütçe tanımlı değil"); OTIF yargılı; risk türleri ayrı', async () => {
    mockServer(ozetHandler)
    renderApp('/ozet?yil=2026')
    const spend = await screen.findByRole('article', { name: 'Harcama' })
    // 1.120.000 vs 1.000.000 aynı aylar → +%12,0, renk yargısı yok
    await waitFor(() => expect(spend).toHaveTextContent('+%12,0'))
    // mesaj18: fark notu (i) içinde
    expect(bilgiMetni(spend)).toContain('arttı · bütçe tanımlı değil')
    expect(spend.querySelector('[data-tone]')).toHaveAttribute('data-tone', 'notr')
    const otif = screen.getByRole('article', { name: 'Tam teslim' })
    expect(otif.querySelector('[data-tone]')).toHaveAttribute('data-tone', 'iyi')

    const sentence = screen.getByTestId('karar-cumlesi')
    expect(sentence).toHaveTextContent('artarak')
    expect(sentence).not.toHaveTextContent(/kötüleş/)
    // Açık risk türleri ayrı yazılır; 40 Bin + 25 Bin = 65 Bin gibi bir toplam YOK
    const ledger = screen.getByRole('region', { name: 'Risk defteri' })
    expect(ledger).toHaveTextContent('maruz kalan harcama')
    expect(ledger).toHaveTextContent('açık tutar')
    expect(ledger).toHaveTextContent('toplanmaz')
    expect(document.body).not.toHaveTextContent('65,0 Bin')
    expect(document.body).not.toHaveTextContent('365,0 Bin')
  })

  it('yıl seçili değilse (Tüm dönemler) önceki dönem kavramı yok: rozet ve cümle eki çizilmez (Tur 94-C B2)', async () => {
    mockServer(ozetHandler)
    renderApp('/ozet')
    const spend = await screen.findByRole('article', { name: 'Harcama' })
    await waitFor(() => expect(spend).toHaveTextContent('1,1 Mn TL'))
    expect(spend).not.toHaveTextContent('önceki dönem: veri yok')
    expect(screen.getByTestId('karar-cumlesi')).not.toHaveTextContent(/önceki (dönem|yıl)/)
    expect(screen.getByTestId('karar-cumlesi')).not.toHaveTextContent('geçen döneme göre')
  })
})

describe('karar kuralları', () => {
  it('harcama verisi yoksa (sunucu sessiz 0) cümle BOŞ — iddia yok', () => {
    const kpis = parseKpis({ ...KPI_2026, total_spend: 0, basis: basis(0) })
    expect(kpis.spend).toBeNull()
    const parts = buildDecision({
      yil: 2026,
      kpis,
      comparison: buildComparison(2026, parseTrend(TREND_2026), parseTrend(TREND_2025), kpis, null),
      flows: parseFlows(SANKEY),
      risk: parseRisk(RISK),
      filtered: true,
    })
    expect(parts).toEqual([])
  })

  it('yarım yıl tam yılla kıyaslanmaz: yalnız aynı aylar', () => {
    const full2025 = [...TREND_2025, { month: '2025-03', total_spend: 9_000_000, order_count: 99 }]
    const c = buildComparison(2026, parseTrend(TREND_2026), parseTrend(full2025), null, null)
    expect(c.spend).toEqual({ cur: 1_120_000, prev: 1_000_000 })
    expect(c.otif).toBeNull() // ay kümesi farklı → oran kıyaslanmaz
  })
})

describe('Paranın yolu — orta sütun yedeği', () => {
  it('kategori verisi yokken varsayılan GİZLE ve bunu söyler', () => {
    const rows = parseFlows(SANKEY)
    const fb = parseFlowBasis({ item_count: 40, uncategorized_items: 40 })
    expect(defaultMiddle(rows, fb)).toBe('gizle')
    render(<ParaninYolu rows={rows} basis={fb} loading={false} error={null} risk={null} filtered={false} />)
    const group = screen.getByRole('radiogroup', { name: 'Orta sütun' })
    expect(within(group).getByRole('radio', { name: 'Gizle' })).toHaveAttribute('aria-checked', 'true')
    expect(within(group).getByRole('radio', { name: 'Kategori' })).toBeDisabled()
    expect(screen.getByText('kategori verisi henüz yok')).toBeInTheDocument()
    const svg = screen.getByRole('group', { name: /Harcama akış haritası/ })
    expect(svg).toHaveTextContent('Firma')
    expect(svg).toHaveTextContent('Tedarikçi X')
    expect(svg).not.toHaveTextContent('Kategori')
  })

  it('kategori verisi varsa varsayılan Kategori (3 sütun)', () => {
    const rows = parseFlows([{ company: 'F', category: 'Enerji', supplier: 'T', value: 5 }])
    expect(defaultMiddle(rows, parseFlowBasis({ item_count: 10, uncategorized_items: 2 }))).toBe('kategori')
  })
})

describe('Paranın yolu · /risk faturası gelmemiş kümesi adı', () => {
  it('şerit işareti "faturası gelmemiş (tümü)" der — eşiksiz /risk kümesi, 30+ gün geç fatura değil', () => {
    const risk = parseRisk({ late_invoice_suppliers: [{ supplier_id: 4, supplier_name: 'Ted D', count: 2, total_amount: 1500 }] })
    const m = riskMarkers(risk, true)
    expect(m).toHaveLength(1)
    expect(m[0]!.text).toMatch(/^faturası gelmemiş \(tümü\) · /)
  })
})

describe('Paranın yolu · gecikmiş işaretleri TAM kümeden (Tur 5 g1 takip)', () => {
  it('liste kesik (TL sırası, ilk satır yeni): işaret sunucu tedarikçi sayacındaki en eski yaşı yazar', () => {
    const risk = parseRisk({
      old_pending_orders: [{ order_id: 1, order_no: 'U1', supplier_name: 'Ted A', age_days: 95, total_spend: 90_000 }],
      basis: {
        old_pending_orders: {
          order_count: 7,
          returned: 1,
          suppliers: [
            { supplier_id: 1, supplier_name: 'Ted A', order_count: 5, oldest_age_days: 310, total_spend: 200_000 },
            { supplier_id: 2, supplier_name: 'Ted B', order_count: 2, oldest_age_days: 120, total_spend: 5_000 },
          ],
        },
      },
    })
    const m = riskMarkers(risk, false).filter((x) => x.icon === 'clock')
    expect(m.map((x) => [x.nodeId, x.text])).toEqual([
      ['t:Ted A', 'gecikmiş · 310 gün'],
      ['t:Ted B', 'gecikmiş · 120 gün'],
    ])
  })
})
