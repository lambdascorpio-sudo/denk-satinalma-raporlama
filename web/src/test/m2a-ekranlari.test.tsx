import { describe, expect, it } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ADMIN, COMPANIES, KPIS, mockServer, renderApp, type Handler, bilgiMetni } from './harness'
import { NAV } from '../nav'
import { buildAbc, buildAnalizSentence, type ParetoItem } from '../pages/AnalizPage'
import { judged } from '../pages/PerformansPage'
import { buildTeklifSentence, groupState, parseSummary } from '../pages/TekliflerPage'
import { parseBreakdown } from '../pages/KesfetPage'
import { nextSteps } from '../pages/VeriKapsamiPage'
import { parseCaps } from '../pages/satinalma/kapsam'

type Res = { status: number; body?: unknown; headers?: Record<string, string> }
const ok = (body: unknown, basis?: unknown): Res => ({ status: 200, body, headers: basis ? { 'x-basis': JSON.stringify(basis) } : undefined })

const field = (f: string, label: string, pct: number | null, status: 'acik' | 'kismi' | 'kapali') => ({
  field: f,
  label,
  source: 'standart',
  base: 'kalem',
  filled: pct === null ? 0 : pct,
  total: 100,
  pct,
  status,
  action: `${label} sütununu eşle`,
})
const analysis = (key: string, title: string, status: 'acik' | 'kismi' | 'kapali', req = [field('kalem.tutar', 'Tutar', 100, 'acik')]) => ({
  key,
  title,
  status,
  threshold_pct: 90,
  requires: req,
  action: req.find((r) => r.status !== 'acik')?.action ?? null,
})
const KEYS: [string, string][] = [
  ['pareto_abc', 'Pareto / ABC'],
  ['kraljic', 'Kraljic matrisi'],
  ['otif', 'OTIF'],
  ['teslim_suresi', 'Teslim süresi'],
  ['talep_onay_suresi', 'Talep → onay süresi'],
  ['mali_isler_vade', 'Mali işler / vade'],
  ['faturalama', 'Faturalama'],
  ['teklif_karsilastirma', 'Teklif karşılaştırma'],
  ['serbest_kirilim', 'Serbest kırılım'],
]
function caps(over: Record<string, ReturnType<typeof analysis>> = {}) {
  const analyses = KEYS.map(([k, t]) => over[k] ?? analysis(k, t, 'acik'))
  const count = (s: string) => analyses.filter((a) => a.status === s).length
  return {
    analyses,
    summary: { acik: count('acik'), kismi: count('kismi'), kapali: count('kapali') },
    fields: [{ ...field('alan:masraf', 'Masraf merkezi', 62, 'kismi'), source: 'taninan', key: 'masraf', entity: 'order_items', distinct_values: 9, breakdown_dim: 'alan:masraf' }],
    breakdown_dims: [
      { dim: 'firma', title: 'Firma', source: 'standart' },
      { dim: 'tedarikci', title: 'Tedarikçi', source: 'standart' },
      { dim: 'alan:masraf', title: 'Masraf merkezi', source: 'taninan' },
    ],
    basis: { bases: { kalem: { label: 'sipariş kalemi', total: 100 } }, standard_fields: [field('kalem.tutar', 'Tutar', 100, 'acik'), field('siparis.tedarikci', 'Tedarikçi', null, 'kapali')] },
  }
}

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
      case '/api/capabilities':
        return ok(caps())
      case '/api/analytics/sankey':
        return ok([])
      case '/api/analytics/risk':
        return ok({ single_source_products: [], late_invoice_suppliers: [], old_pending_orders: [], basis: {} })
    }
    return undefined
  }
}

// ── Analiz ───────────────────────────────────────────────────────────────────

const P = (id: number, spend: number, sup = 2): ParetoItem => ({ productId: id, name: `Ürün ${id}`, spend, suppliers: sup })
const PARETO = [P(1, 500, 1), P(2, 300), P(3, 150), P(4, 50)]
const paretoRaw = (items: ParetoItem[]) => items.map((i) => ({ product_id: i.productId, product_name: i.name, total_spend: i.spend, supplier_count: i.suppliers }))

describe('Analiz', () => {
  it('ABC tüm harcamaya göre; eşiği geçiren ürün kendi sınıfında kalır', () => {
    const r = buildAbc(PARETO, 1000, 4, '80/95', new Set([1])) // E1: tek kaynak = Risk kimlik kümesi
    expect(r?.topCount).toBe(2)
    expect(r?.classes.map((c) => c.products)).toEqual([2, 1, 1])
    expect(r?.classes[0]?.single).toBe(1)
  })

  it('uydurma yok: liste kesikse ve üst eşiğe ulaşmıyorsa kalanlara sınıf verilmez, cümle iddia kurmaz', () => {
    const r = buildAbc(PARETO, 2000, 10, '80/95')
    expect(r?.topCount).toBeNull()
    expect(r?.unlisted).toEqual({ products: 6, spend: 1000, classKnown: false })
    expect(r?.classes.map((c) => c.products)).toEqual([4, 0, 0]) // kalan 6 ürün C'ye EKLENMEDİ
    const text = buildAnalizSentence(r, 10, [], 80).map((p) => (typeof p === 'string' ? p : p.text)).join('')
    expect(text).not.toMatch(/%80’i/)
    expect(buildAbc(PARETO, null, 4, '80/95')).toBeNull() // toplam bilinmeden sınıf yok
  })

  it('ekran: karar cümlesi + kapalı Kraljic kilitli, nokta çizilmez', async () => {
    mockServer(
      handler({
        '/api/analytics/pareto': () => ok(paretoRaw(PARETO), { spend_total: 1000, product_groups: 4, returned: 4, truncated_groups: 0, unknown_product_items: 3 }),
        '/api/capabilities': () => ok(caps({ kraljic: analysis('kraljic', 'Kraljic matrisi', 'kapali', [field('siparis.tedarikci', 'Tedarikçi', null, 'kapali')]) })),
      }),
    )
    renderApp('/analiz')
    expect(await screen.findByText('2 üründe')).toBeInTheDocument()
    expect(await screen.findByText('3 kalemde ürün kodu yok')).toBeInTheDocument()
    expect(screen.getByText('Tedarikçi sütunu', { selector: 'strong' })).toBeInTheDocument()
    expect(screen.queryByLabelText('Kraljic matrisi')).toBeNull()
  })

  it('boş durum: ürün harcaması yok', async () => {
    mockServer(handler({ '/api/analytics/pareto': () => ok([], { spend_total: null, product_groups: 0, returned: 0 }), '/api/analytics/kraljic': () => ok([], {}) }))
    renderApp('/analiz')
    expect(await screen.findByText('Bu seçimde ürün harcaması yok')).toBeInTheDocument()
    expect(await screen.findByText('Bu seçimde harcaması olan ürün yok')).toBeInTheDocument()
  })
})

// ── Performans ───────────────────────────────────────────────────────────────

describe('Performans', () => {
  it('karşılaştırma: önceki yoksa fark yazılmaz; OTIF yukarı, süre aşağı iyi', () => {
    expect(judged(70, null, true, 'puan', String).available).toBe(false)
    const up = judged(75, 70, true, 'puan', String)
    expect(up.available && up.tone).toBe('iyi')
    const slow = judged(20, 15, false, 'gün', String)
    expect(slow.available && slow.tone).toBe('kotu')
  })

  it('uydurma yok: OTIF verisi olmayan firma 0 değil "veri yok"; boş karne boş durum der', async () => {
    mockServer(
      handler({
        '/api/analytics/kpis': (url) =>
          ok(
            url.searchParams.get('company_id') === '5'
              ? { ...KPIS, otif_pct: null, basis: { ...KPIS.basis, otif_pct: { n: 0, missing_delivery_status: 0 } } }
              : { ...KPIS, otif_pct: 81.25, avg_lead_time: 19.7, basis: { ...KPIS.basis, otif_pct: { n: 30, missing_delivery_status: 0 } } },
          ),
        '/api/analytics/lead-time': () => ok({ stats: { order_to_stock: { median: 15, p90: 40, count: 28 }, req_to_order: { median: 3, p90: 9, count: 20 } }, histogram: { order_to_stock: [{ label: '0-30g', count: 20 }, { label: '30-60g', count: 8 }] }, basis: {} }),
        '/api/analytics/supplier-scorecard': () => ok([], { excluded_under_2_orders: 1, truncated_suppliers: 0 }),
        // Dalga 2: firma OTIF'i tek kırılım çağrısından; Beş Ltd. kırılımda yok → veri yok
        '/api/analytics/breakdown': () => ok({ rows: [{ key: 3, kind: 'deger', label: 'Üç A.Ş.', value: 81.25, n: 30 }], basis: { measure_excluded: { missing_delivery_status: 0 } } }),
      }),
    )
    renderApp('/performans')
    expect(await screen.findByText(/OTIF 0 değil, hesaplanmadı/)).toBeInTheDocument()
    expect(screen.getByText(/Beş Ltd\./, { selector: '.dui-card__sub' })).toBeInTheDocument()
    expect(await screen.findByText('Karnede tedarikçi yok')).toBeInTheDocument()
    expect(screen.getByText('Firma bazında onay hızı yok')).toBeInTheDocument()
    expect(await screen.findByText('15 gün')).toBeInTheDocument() // medyan cümlede
  })
})

// ── Mali İşler: Tur 5 E2a'da r2'ye yükseltildi — testler t5e2a-analiz-ekranlari.test.tsx ────────────

// ── Teklifler ────────────────────────────────────────────────────────────────

const SUMMARY = {
  total_groups: 10,
  groups_no_competition: 3,
  groups_mixed_currency: 1,
  overpaid_by_currency: { TRY: 1000, EUR: 50 },
  top_overpaid_products: { TRY: [{ product_code: 'K1', product_name: 'Kablo', currency: 'TRY', overpaid: 1000, groups: 2 }] },
  basis: { groups_overpaid_computed: 6, overpaid_not_computed: { no_competition: 3, no_order: 1 }, quotes_total: 40, quotes_used: 35, excluded_quotes: { other_currency: 5, no_price: 0 } },
}
const GROUP = (key: string, status: string, overpaid: number | null) => ({
  key,
  company_code: '01',
  internal_req_no: 'T1',
  product_code: key,
  product_name: `Ürün ${key}`,
  currency: 'TRY',
  quote_count: 3,
  supplier_count: 3,
  min_price: 100,
  max_price: 130,
  spread_pct: 30,
  overpaid_status: status,
  overpaid,
  winner: { supplier_name: 'Kazanan', quote_price: 120, ordered_qty: 5, order_nos: ['0001'], order_ids: [1] },
})

describe('Teklifler', () => {
  it('para birimleri ayrı yazılır, toplanmaz; durum çipi satırın gerçek durumu', () => {
    const s = parseSummary(SUMMARY)
    const text = buildTeklifSentence(s!).map((p) => (typeof p === 'string' ? p : p.text)).join('')
    expect(text).toContain('TRY 1.000')
    expect(text).toContain('EUR 50')
    expect(text).not.toContain('1.050')
    expect(groupState({ status: 'no_competition', overpaid: null }).text).toBe('hesaplanmaz · rekabet yok (karşılaştırılabilir rakip teklifi yok)')
    expect(groupState({ status: 'computed', overpaid: 0 }).text).toBe('en ucuz seçildi')
    expect(groupState({ status: 'computed', overpaid: 10 }).text).toBe('fark var')
  })

  it('ekran: tablo + grup çekmecesi URL’den açılır; ERP notu "veri yok"', async () => {
    mockServer(
      handler({
        '/api/quotes/summary': () => ok(SUMMARY),
        '/api/quotes/comparisons': () => ok({ total: 2, page: 1, page_size: 200, data: [GROUP('A1', 'computed', 100), GROUP('B2', 'no_order', null)], basis: {} }),
        '/api/quotes/comparisons/A1': () => ok({ group: GROUP('A1', 'computed', 100), quotes: [{ id: 1, supplier_name: 'Kazanan', price: 120, currency: 'TRY', is_winner: true, is_lowest: false, excluded_reason: null }], basis: {} }),
      }),
    )
    renderApp('/teklifler?grup=A1')
    const table = await screen.findByRole('grid', { name: 'Teklif grupları' }).catch(() => screen.findByLabelText('Teklif grupları'))
    expect(within(table).getByText('hesaplanmaz · siparişe bağlantı yok')).toBeInTheDocument()
    // Tur 36-D (m25-teklif-grubu-r): seçim gerekçesi Koşullar sekmesinde — m29a: sekmenin adı "Ticari şartlar"
    fireEvent.click(await screen.findByRole('tab', { name: /^Ticari şartlar/ }))
    expect(await screen.findByText('Seçim gerekçesi (ERP notu)')).toBeInTheDocument()
    expect(screen.queryByText(/alan içeri aktarılmıyor/)).toBeNull() // DENETIM-36D B3: notes içe aktarılan alan
    expect(screen.getAllByText('veri yok').length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText('Seçim gerekçesi (ERP notu)')).toBeInTheDocument()
  })

  it('boş durum', async () => {
    mockServer(handler({ '/api/quotes/summary': () => ok({ ...SUMMARY, total_groups: 0, overpaid_by_currency: {}, top_overpaid_products: {} }), '/api/quotes/comparisons': () => ok({ total: 0, data: [], basis: {} }) }))
    renderApp('/teklifler')
    expect(await screen.findByText('Bu seçimde teklif grubu yok')).toBeInTheDocument()
  })
})

// ── Keşfet ───────────────────────────────────────────────────────────────────

const BD = (additive: boolean, rows: unknown[]) => ({
  dim: { dim: 'alan:masraf', title: 'Masraf merkezi' },
  dim2: null,
  measure: { key: additive ? 'harcama' : 'otif', title: additive ? 'Harcama (TRY, kur çevrimli)' : 'OTIF %', additive },
  total: additive ? 1000 : 80,
  rows,
  columns: null,
  basis: { dim_empty_items: 4, item_count: 20, other_groups: 0 },
})

describe('Keşfet', () => {
  it('uydurma yok: "(boş)" satırı ayrı kalır, payı yazılır', async () => {
    mockServer(handler({ '/api/analytics/breakdown': () => ok(BD(true, [{ key: '110', kind: 'deger', label: '110 · Üretim', value: 600, n: 10 }, { key: null, kind: 'bos', label: '(boş)', value: 400, n: 4 }])) }))
    renderApp('/kesfet?boyut=alan:masraf')
    expect(await screen.findByText('4 kalem “boş” satırında')).toBeInTheDocument()
    expect(screen.getByText(/%40/, { selector: '.dui-notice__body' })).toBeInTheDocument()
    expect(within(screen.getByTestId('karar-cumlesi')).getByText('110 · Üretim')).toBeInTheDocument()
  })

  it('oran ölçüsünde satır payı yazılmaz (toplanmaz)', () => {
    const b = parseBreakdown(BD(false, [{ key: 'x', kind: 'deger', label: 'X', value: 70, n: 3 }]))
    expect(b?.additive).toBe(false)
  })

  it('boş durum', async () => {
    mockServer(handler({ '/api/analytics/breakdown': () => ok(BD(true, [])) }))
    renderApp('/kesfet')
    expect(await screen.findByText('Bu seçimde kayıt yok')).toBeInTheDocument()
  })
})

// ── Veri kapsamı ─────────────────────────────────────────────────────────────

describe('Veri kapsamı', () => {
  it('sıradaki adım: en çok analizi açan eylem önce; sayılır, tahmin edilmez', () => {
    const c = parseCaps(
      caps({
        kraljic: analysis('kraljic', 'Kraljic', 'kapali', [field('siparis.tedarikci', 'Tedarikçi', null, 'kapali')]),
        otif: analysis('otif', 'OTIF', 'kapali', [field('siparis.tedarikci', 'Tedarikçi', null, 'kapali')]),
        faturalama: analysis('faturalama', 'Faturalama', 'kismi', [field('kalem.fatura_tarihi', 'Fatura tarihi', 50, 'kismi')]),
      }),
    )!
    const s = nextSteps(c)
    expect(s[0]?.unlocks).toEqual(['Kraljic', 'OTIF'])
    expect(s[1]?.improves).toEqual(['Faturalama'])
  })

  it('ekran: kapalı analiz kilitli, kapsamı olmayan alan "veri yok"', async () => {
    mockServer(handler({ '/api/capabilities': () => ok(caps({ kraljic: analysis('kraljic', 'Kraljic matrisi', 'kapali', [field('siparis.tedarikci', 'Tedarikçi', null, 'kapali')]) })) }))
    renderApp('/veri-kapsami')
    expect(await screen.findByRole('region', { name: 'Açılmayı bekleyen' })).toBeInTheDocument()
    expect(screen.getAllByRole('meter', { name: 'Tedarikçi: veri yok' }).length).toBeGreaterThan(0)
    // Mesaj 40 (Tur 52b): İçeri aktar bağlantı değil, eylem çubuğunun birincil eylemi
    expect(screen.getByTestId('kapsam-iceri-aktar')).toHaveTextContent(/İçeri aktar/)
  })

  it('boş durum: analiz tanımı gelmezse cümle kurulmaz', async () => {
    mockServer(handler({ '/api/capabilities': () => ok({ analyses: [], summary: {}, fields: [], breakdown_dims: [], basis: {} }) }))
    renderApp('/veri-kapsami')
    expect(await screen.findByText(/karar cümlesi kurulamadı/)).toBeInTheDocument()
  })
})

describe('Gezinme', () => {
  // Tur 5 C (gezinme 12 → 9): Keşfet ve Veri kapsamı artık Analizler merkezinin sekmesi; eski adres yönlenir.
  it('Teklifler üst çubukta; Keşfet ve Veri kapsamı çubukta değil (Analizler sekmesi) ama eski rota açılır', async () => {
    expect(NAV.map((n) => n.path)).toEqual(expect.arrayContaining(['teklifler', 'analizler']))
    expect(NAV.some((n) => n.path === 'veri-kapsami' || n.path === 'kesfet')).toBe(false)
    mockServer(handler())
    renderApp('/veri-kapsami')
    await waitFor(() => expect(screen.getByRole('heading', { level: 1, name: 'Veri kapsamı' })).toBeInTheDocument())
  })
})

// ── Tur 5 g1: X1 Performans · Keşfet kur yok · X3 Risk açık sipariş ─────────────────────────────

describe('X1 Performans: önceki yıl verisi yoksa fark/önceki çizilmez; varsa davranış aynı', () => {
  const KILIT = 'önceki yıl verisi yok · ay/çeyrek ya da firma seçin'
  // yıl=2025 sorgusu kasıtlı olarak DOLU döner: kilit, veri gelse bile kabuk çipiyle aynı karardan uygulanır
  const AY = (y: number, n: number) => Array.from({ length: n }, (_, i) => ({ month: `${y}-${String(i + 1).padStart(2, '0')}`, total_spend: 5, order_count: 2 }))
  // bu yıl 7 ay; önceki yıl varsayılan AYNI 7 ay (X4) — oncekiAy ile 12 ay verilebilir
  const perf = (yillar: string[], oncekiAy = 7) =>
    handler({
      '/api/analytics/monthly-trend': (url) => {
        const y = url.searchParams.get('year')
        if (y === '2026') return ok(AY(2026, 7))
        if (y === '2025') return ok(yillar.some((m) => m.startsWith('2025')) ? AY(2025, oncekiAy) : [])
        return ok(yillar.map((m) => ({ month: m, total_spend: 5, order_count: 2 })))
      },
      '/api/analytics/kpis': (url) =>
        ok({ ...KPIS, otif_pct: url.searchParams.get('year') === '2025' ? 70 : 80, avg_lead_time: url.searchParams.get('year') === '2025' ? 15 : 12, basis: { ...KPIS.basis, otif_pct: { n: 30, missing_delivery_status: 0 } } }),
      '/api/analytics/lead-time': (url) => ok({ stats: { order_to_stock: { median: url.searchParams.get('year') === '2025' ? 20 : 15, p90: 40, count: 28 }, req_to_order: { median: 3, p90: 9, count: 20 } }, histogram: { order_to_stock: [] }, basis: {} }),
      '/api/analytics/supplier-scorecard': () => ok([], { excluded_under_2_orders: 0, truncated_suppliers: 0 }),
      '/api/analytics/breakdown': () => ok({ rows: [], basis: {} }),
    })

  it('yalnız 2026: OTIF/süre/medyan kilit nedeni, cümlede "geçen döneme göre" yok, karne alt notu kilitli', async () => {
    mockServer(perf(['2026-02']))
    renderApp('/performans?yil=2026')
    const otif = await screen.findByRole('article', { name: 'Tam teslim' })
    // mesaj18: kilit nedeni (i) içinde — varsayılan görünümde yalnız "önceki dönem: veri yok"
    await waitFor(() => expect(otif).toHaveTextContent('önceki dönem: veri yok'))
    expect(bilgiMetni(otif)).toContain(KILIT)
    expect(otif).not.toHaveTextContent('puan')
    expect(bilgiMetni(screen.getByRole('article', { name: 'Ort. teslim süresi' }))).toContain(KILIT)
    expect(bilgiMetni(screen.getByRole('article', { name: 'Medyan teslim süresi' }))).toContain(KILIT)
    expect(screen.getByTestId('karar-cumlesi')).not.toHaveTextContent('geçen döneme göre')
    // mesaj18: kart alt başlığı (i) içinde
    expect(bilgiMetni(document.body)).toContain(`önceki OTIF: ${KILIT}`)
  })

  it('2025 de varsa: fark çizilir (eski davranış)', async () => {
    mockServer(perf(['2025-02', '2026-02']))
    renderApp('/performans?yil=2026')
    const otif = await screen.findByRole('article', { name: 'Tam teslim' })
    await waitFor(() => expect(otif).toHaveTextContent('+10,0 puan'))
    expect(otif).not.toHaveTextContent(KILIT)
    await waitFor(() => expect(screen.getByTestId('karar-cumlesi')).toHaveTextContent('geçen döneme göre'))
  })

  it('X4 aynı aylar: bu yıl 7 ay, önceki yıl 12 ay → fark çizilmez, neden yazılır (Özet kuralı)', async () => {
    mockServer(perf(['2025-02', '2026-02'], 12))
    renderApp('/performans?yil=2026')
    const otif = await screen.findByRole('article', { name: 'Tam teslim' })
    await waitFor(() => expect(otif).toHaveTextContent('önceki dönem: veri yok'))
    expect(bilgiMetni(otif)).toContain('Önceki yılın ay kümesi bu yılınkinden farklı')
    expect(otif).not.toHaveTextContent('puan')
    expect(screen.getByRole('article', { name: 'Medyan teslim süresi' })).not.toHaveTextContent('+')
    expect(screen.getByTestId('karar-cumlesi')).not.toHaveTextContent('geçen döneme göre')
  })
})

describe('Keşfet: harcamada kur yok kalem kayıt sayısından ayrı', () => {
  const bd = {
    ...BD(true, [{ key: '110', kind: 'deger', label: '110 · Üretim', value: 600, n: 8, kur_yok: 2 }, { key: '120', kind: 'deger', label: '120 · Bakım', value: 400, n: 4, kur_yok: 0 }]),
    basis: { dim_empty_items: 0, item_count: 14, other_groups: 0, kur_yok: 2 },
  }
  it('ayrıştırılır, sütunu ve alt notu çizilir', async () => {
    expect(parseBreakdown(bd)?.rows[0]?.kurYok).toBe(2)
    mockServer(handler({ '/api/analytics/breakdown': () => ok(bd) }))
    renderApp('/kesfet?boyut=alan:masraf')
    expect(await screen.findByRole('columnheader', { name: 'Kur yok' })).toBeInTheDocument()
    expect(bilgiMetni(document.body) + document.body.textContent).toContain('kur yok 2 kalem TL toplamına girmedi')
  })
  it('kur yok kalem yoksa sütun yok', async () => {
    mockServer(handler({ '/api/analytics/breakdown': () => ok({ ...bd, basis: { ...bd.basis, kur_yok: 0 } }) }))
    renderApp('/kesfet?boyut=alan:masraf')
    await screen.findByRole('columnheader', { name: 'Kayıt' })
    expect(screen.queryByRole('columnheader', { name: 'Kur yok' })).toBeNull()
  })
})

describe('X3 Risk: açık sipariş listesi TL etkisine göre; sayı ve en eski TAM kümeden', () => {
  // API sırası TRY büyükten küçüğe; en eski sipariş (400 gün) listede YOK (kesik liste), dayanakta var
  const RISK = {
    single_source_products: [],
    late_invoice_suppliers: [],
    old_pending_orders: [
      { order_id: 11, order_no: 'U11', supplier_id: 1, supplier_name: 'Ted Bir', approval_date: '2026-03-01', age_days: 100, total_spend: 90_000 },
      { order_id: 12, order_no: 'U12', supplier_id: 2, supplier_name: 'Ted İki', approval_date: '2026-01-01', age_days: 200, total_spend: 10_000 },
    ],
    totals: { old_pending_orders: { count: 612, amount: 3_500_000 } },
    basis: { old_pending_orders: { order_count: 612, item_count: 700, returned: 2, oldest_age_days: 400, threshold_days: 90, filter_applied: true, tanim: 'onaydan 90+ gün, teslim yok', reference_date: '2026-07-30' } },
  }
  it('cümle en eskiyi dayanaktan yazar, sayı tam kümeden, tablo TL sırasında', async () => {
    mockServer(handler({ '/api/analytics/risk': () => ok(RISK) }))
    renderApp('/risk?tur=gecikmis')
    // T10C: sayı sekmede (tam kümeden), cümle bulgu satırında, sayaç alt çubukta, sıralama kuralı bulgu ayrıntısında
    const sekme = await screen.findByRole('tab', { name: /^Gecikmiş(?! açık kalem)/ })
    await waitFor(() => expect(sekme).toHaveTextContent('612 sipariş'))
    expect(screen.getByTestId('bulgu-cumle')).toHaveTextContent('en eskisi 400 gündür teslim yok')
    expect(screen.getByTestId('liste-alt-cubuk')).toHaveTextContent('2 / 612 sipariş')
    await userEvent.click(screen.getByTestId('bulgu-ayrinti'))
    expect(document.body).toHaveTextContent('Liste açık tutara (TL karşılığı) göre sıralı · satır → sipariş')
    const tablo = screen.getByRole('grid', { name: 'Gecikmiş siparişler' })
    const satirlar = within(tablo).getAllByRole('row').slice(1)
    expect(satirlar[0]).toHaveTextContent('U11')
    expect(satirlar[1]).toHaveTextContent('U12')
  })
})
