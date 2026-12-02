/// <reference types="node" />
import { describe, expect, it, vi } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ADMIN, COMPANIES, hizaUyumsuzlari, KPIS, menudenAl, mockServer, renderApp, type Handler } from './harness'
import { parseDrawerRef } from '../drawer/drawerState'
import { buildRiskSentence, TANIM_YOK } from '../pages/RiskPage'
import { monthlySeries, orderState, parseRiskData, parseScorecards, sumByCurrency } from '../pages/satinalma/veri'
import { todayIso } from '../ui'
import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const uiCss = readFileSync(resolve(dirname(fileURLToPath(import.meta.url)), '../ui/ui.css'), 'utf8')
const tokensCss = readFileSync(resolve(dirname(fileURLToPath(import.meta.url)), '../ui/tokens.css'), 'utf8')

const loc = () => screen.getByTestId('location').textContent ?? ''
const TODAY = todayIso()

const row = (id: number, o: Record<string, unknown>) => ({
  id,
  order_no: `00${id}`,
  supplier_name: `Tedarikçi ${id}`,
  supplier_vkn: '111',
  company_code: '01',
  approval_date: TODAY,
  total_excl_tax: 100,
  currency: 'TL',
  item_count: 1,
  delivery_statuses: 'OK',
  invoice_statuses: 'OK',
  ...o,
})
// A: gecikmiş (eski, teslim yok) · B: faturası gelmemiş (teslim tam, fatura Hiç, USD) · C: normal
const A = row(1, { approval_date: '2020-01-01', delivery_statuses: 'Hiç', invoice_statuses: 'Hiç', total_excl_tax: 1000 })
const B = row(2, { invoice_statuses: 'Hiç', currency: 'USD', total_excl_tax: 500 })
const C = row(3, { total_excl_tax: 200 })

const ORDER_1 = {
  order: { id: 1, order_no: '001', supplier_id: 45, supplier_name: 'Tedarikçi <b>X</b>', approval_date: '2020-01-01', currency: 'TL' },
  items: [{ id: 11, product_id: 7, product_name: 'Vida', quantity: 2, unit_price: 500, amount_excl_tax: 1000, delivery_status: 'Hiç', invoice_status: 'Hiç' }],
}

const RISK = {
  single_source_products: [{ product_name: 'Ürün 1', supplier_count: 1, total_spend: 300_000 }],
  late_invoice_suppliers: [{ supplier_name: 'Tedarikçi Y', count: 2, total_amount: 40_000 }],
  old_pending_orders: [{ order_no: '001', supplier_name: 'Tedarikçi 1', approval_date: '2020-01-01', age_days: 200, total_spend: 25_000 }],
  basis: {
    single_source_products: { single_source_groups: 2370, product_count: 2758, returned: 1 },
    late_invoice_suppliers: { supplier_groups: 1, item_count: 2, returned: 1 },
    old_pending_orders: { order_count: 1, item_count: 1, returned: 1, filter_applied: false },
  },
}

function handler(over: Partial<Record<string, () => { status: number; body?: unknown }>> = {}): Handler {
  return (url) => {
    const o = over[url.pathname]
    if (o) return o()
    const st = url.searchParams.get('status')
    switch (url.pathname) {
      case '/api/auth/me':
        return { status: 200, body: ADMIN }
      case '/api/analytics/companies':
        return { status: 200, body: COMPANIES }
      case '/api/analytics/kpis':
        return { status: 200, body: KPIS }
      case '/api/orders/': {
        // Dalga 2: sekmeler sunucu süzgecine gider (gecikmis/faturasiz/tek_kaynak); kural istemcide tekrarlanmaz.
        const f = (k: string) => url.searchParams.get(k) === 'true'
        const data = f('gecikmis') ? [A] : f('faturasiz') ? [B] : f('tek_kaynak') ? [C] : st === 'pending_delivery' ? [A] : [A, B, C]
        const suzgecler: Record<string, unknown> = {}
        if (f('gecikmis')) suzgecler.gecikmis = { tanim: 'API gecikmiş tanımı', reference_date: TODAY, threshold_days: 90 }
        if (f('faturasiz')) suzgecler.faturasiz = { tanim: 'API faturasız tanımı' }
        if (f('tek_kaynak')) suzgecler.tek_kaynak = { tanim: 'API tek kaynak tanımı' }
        // T10B2: KPI kartları `ozet=true` isteğinin özetinden (kart süzgeci yalnız değer varken düğmedir)
        const ozet = url.searchParams.get('ozet') === 'true' ? { siparis: data.length, kalem: data.length, aylik: [] } : undefined
        return { status: 200, body: { total: data.length, page: 1, page_size: 500, data, basis: { suzgecler }, ozet } }
      }
      case '/api/orders/1':
        return { status: 200, body: ORDER_1 }
      case '/api/orders/1/process':
        return { status: 200, body: { ...ORDER_1, items_timeline: ORDER_1.items, actual_quotes: [], linked_requisitions: [], supplier_history: [], benchmarks: {}, item_price_avgs: {}, surec: { adimlar: [{ key: 'teslim', ad: 'Teslim', durum: 'veri_yok', kayit: 0, toplam: 1 }], araliklar: [], etiketler: [], kalem: 1, basis: {} } } }
      case '/api/suppliers/45':
        return { status: 200, body: { supplier: { id: 45, name: 'Tedarikçi <b>X</b>' }, company_breakdown: [], top_products: [], monthly_trend: [], lead_times: {} } }
      case '/api/suppliers/45/scorecard':
        return { status: 200, body: { supplier_id: 45, scores: null } }
      case '/api/analytics/supplier-scorecard':
        return { status: 200, body: [] }
      case '/api/analytics/risk':
        return { status: 200, body: RISK }
    }
    return undefined
  }
}

describe('Siparişler', () => {
  it('tablo klavyesi: j/k gezer, x seçer (para birimi başına toplam), Enter çekmeceyi açar', async () => {
    const user = userEvent.setup()
    mockServer(handler())
    renderApp('/siparisler')
    const grid = await screen.findByRole('grid', { name: 'Sipariş listesi' })
    // Tur 56 EK-2: sütun hizası türden — başlık ve hücre aynı (metin sol · sayı/tutar sağ · kod/tarih/durum orta)
    expect(grid.querySelectorAll('.dui-table__cell[class*="dui-tur-"]').length).toBeGreaterThan(0)
    expect(hizaUyumsuzlari(grid)).toEqual([])
    grid.focus()
    await user.keyboard('x')
    await user.keyboard('j')
    await user.keyboard('x')
    const bar = await screen.findByRole('region', { name: 'Seçim' })
    expect(bar).toHaveTextContent('2 sipariş seçili')
    // TL ve USD toplanmaz: iki ayrı toplam
    expect(bar).toHaveTextContent('1.000 TL')
    expect(bar).toHaveTextContent('500 USD')
    await user.keyboard('k')
    await user.keyboard('{Enter}')
    expect(await screen.findByRole('dialog', { name: '001' })).toBeInTheDocument()
    expect(loc()).toContain('cekmece=siparis%3A1')
  })

  it('sekme filtreleri URL’de ve SUNUCU süzgecinde; tanım API’den; Excel aynı süzgeci taşır (E6)', async () => {
    const user = userEvent.setup()
    const { calls } = mockServer(handler())
    renderApp('/siparisler?firma=3')
    await screen.findByRole('grid', { name: 'Sipariş listesi' })
    // T10B2: sekme satırı yok — Gecikmiş/Faturası gelmemiş kartla, Tek kaynak "⋯" menüsünden süzülür
    await waitFor(() => expect(screen.getByTestId('kpi-gecikmis').tagName).toBe('BUTTON'))
    // Tur 47-F (Mesaj 36 karar 1): Gecikmiş sekmesi kalktı — kart Açık siparişler › Gecikmiş açık'a gider (süzgeç korunur)
    expect(calls.some((c) => c.path === '/api/orders/' && c.search.includes('gecikmis=true') && c.search.includes('company_id=3'))).toBe(true)
    // Tur 39: özet cümlesinin info simgesi (durum kuralı) Siparişler'de kalktı
    expect(screen.queryByTestId('sekme-kurali')).toBeNull()
    await user.click(screen.getByTestId('kpi-faturasiz'))
    await waitFor(() => expect(loc()).toContain('sekme=faturasiz'))
    const g2 = await screen.findByRole('grid', { name: 'Sipariş listesi' })
    expect(await within(g2).findByText('002')).toBeInTheDocument()
    expect(within(g2).queryByText('001')).toBeNull()
    await user.click((screen.getByTestId('sayfa-eylemleri').querySelector('[aria-haspopup="menu"]') as HTMLElement))
    await user.click(await screen.findByRole('menuitem', { name: /Tek kaynak siparişleri 1/ }))
    await waitFor(() => expect(loc()).toContain('sekme=tekkaynak'))
    const g3 = await screen.findByRole('grid', { name: 'Sipariş listesi' })
    expect(await within(g3).findByText('003')).toBeInTheDocument()
    expect(menudenAl('siparis-excel').getAttribute('data-url')).toContain('tek_kaynak=true')
    expect(screen.queryByText(/süzgecini almaz/)).toBeNull()
  })

  it('derin bağlantı: sekme + sıralama URL’den API’ye gider', async () => {
    const { calls } = mockServer(handler())
    renderApp('/siparisler?sekme=faturasiz&siralama=tutar:asc')
    await screen.findByRole('grid', { name: 'Sipariş listesi' })
    await waitFor(() => expect(screen.getByTestId('kpi-faturasiz')).toHaveAttribute('aria-pressed', 'true'))
    expect(screen.getByText('Faturası gelmemiş', { selector: '.dui-dchip__value' })).toBeInTheDocument()
    expect(calls.some((c) => c.search.includes('sort_by=total_excl_tax') && c.search.includes('sort_dir=asc'))).toBe(true)
  })

  it('hata: eski liste yerine hata kartı; boş: dürüst boş durum', async () => {
    mockServer(handler({ '/api/orders/': () => ({ status: 500, body: { detail: 'Veritabanı kilitli' } }) }))
    renderApp('/siparisler')
    expect(await screen.findByText('Siparişler alınamadı')).toBeInTheDocument()
    expect(screen.getByText(/Veritabanı kilitli/)).toBeInTheDocument()
  })

  it('boş sonuç "kayıt yok" der, 0 satırlık tablo çizmez', async () => {
    mockServer(handler({ '/api/orders/': () => ({ status: 200, body: { total: 0, page: 1, page_size: 500, data: [] } }) }))
    renderApp('/siparisler?ara=zzz')
    expect(await screen.findByText('Bu süzgeçte sipariş yok')).toBeInTheDocument()
  })
})

describe('çekmece yığını', () => {
  it('sipariş → tedarikçi yığılır; sekme URL’e yazılır; Esc bir seviye kapatır', async () => {
    const user = userEvent.setup()
    mockServer(handler())
    renderApp('/siparisler?cekmece=siparis:1')
    const order = await screen.findByRole('dialog', { name: '001' })
    await user.click(within(order).getByRole('tab', { name: 'Süreç' }))
    await waitFor(() => expect(loc()).toContain('cekmece=siparis%3A1%3Asurec'))
    // T36B (Mesaj 25 r2): zaman çizelgesi Özet'in ana görseli; Süreç sekmesi onay akışı + sipariş düzeyi süreler
    expect(await within(order).findByRole('grid', { name: 'Sipariş düzeyi süreler' })).toBeInTheDocument()
    const links = await within(order).findAllByRole('button', { name: 'Tedarikçi <b>X</b>' })
    await user.click(links[0] as HTMLElement)
    await screen.findByRole('dialog', { name: 'Tedarikçi <b>X</b>' })
    expect(loc()).toContain('cekmece=siparis%3A1%3Asurec&cekmece=tedarikci%3A45')
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Tedarikçi <b>X</b>' })).toBeNull())
    expect(screen.getByRole('dialog', { name: '001' })).toBeInTheDocument()
    expect(loc()).toContain('cekmece=siparis%3A1%3Asurec')
  })

  it('eski karne derin bağlantısı Süreç açar (T36B); teklif yoksa dürüst boş', async () => {
    const user = userEvent.setup()
    mockServer(handler())
    renderApp('/siparisler?cekmece=siparis:1:karne')
    const order = await screen.findByRole('dialog', { name: '001' })
    expect(await within(order).findByRole('grid', { name: 'Sipariş düzeyi süreler' })).toBeInTheDocument()
    expect(within(order).getByRole('tab', { name: 'Süreç' })).toHaveAttribute('aria-selected', 'true')
    await user.click(within(order).getByRole('tab', { name: /Teklifler/ }))
    expect(await within(order).findByText('Bu siparişe bağlı teklif kaydı yok')).toBeInTheDocument()
  })

  it('bozuk sekme değeri reddedilir, geçerli sekme okunur', () => {
    expect(parseDrawerRef('siparis:12:surec')).toEqual({ kind: 'siparis', id: 12, tab: 'surec' })
    expect(parseDrawerRef('siparis:12:<b>')).toBeNull()
  })
})

describe('Risk', () => {
  it('T10C: her tür bir sekme, sayı kendi biriminde; tutarlar toplanmaz; tek kaynak tanımı bulgu ayrıntısında', async () => {
    mockServer(
      handler({
        '/api/analytics/uyum': () => ({ status: 200, body: { onaysiz: { siparis: 3, rows: [], esik_metin: '250 Bin TL', toplam_try: null } } }),
      }),
    )
    renderApp('/risk')
    const satir = await screen.findByTestId('sekme-satiri')
    const sekme = (ad: string) => within(satir).getByRole('tab', { name: new RegExp(ad) })
    await waitFor(() => expect(sekme('Tek kaynak')).toHaveTextContent('2.370 ürün'))
    expect(sekme('^Gecikmiş(?! açık kalem)')).toHaveTextContent('1 sipariş')
    expect(sekme('Faturası gelmemiş')).toHaveTextContent('1 tedarikçi')
    await waitFor(() => expect(sekme('Onay kaydı boş')).toHaveTextContent('3 sipariş'))
    expect(sekme('Tek kaynak')).toHaveAttribute('aria-selected', 'true')
    // KPI şeridi yok; bulgu satırı sekmenin kendi cümlesi
    expect(screen.queryByTestId('kpi-serit')).toBeNull()
    expect(screen.getByTestId('bulgu-cumle')).toHaveTextContent('2.370 ürün tek tedarikçiden alınıyor')
    // 300.000 + 40.000 + 25.000 = 365.000 hiçbir yerde yazılmaz
    expect(document.body.textContent).not.toMatch(/365[.,]0|365 Bin/)
    await userEvent.click(screen.getByTestId('bulgu-ayrinti'))
    expect(screen.getAllByText(new RegExp(TANIM_YOK)).length).toBeGreaterThan(0)   // API tanım vermezse uydurulmaz
  })

  it('karar cümlesi kuralı: veri yoksa parça düşer; hepsi yoksa cümle yok', () => {
    const r = parseRiskData({ ...RISK, basis: {} })
    expect(r).not.toBeNull()
    expect(buildRiskSentence(r!)).toEqual([])
    const full = buildRiskSentence(parseRiskData(RISK)!)
    const texts = full.map((p) => (typeof p === 'string' ? p : p.text)).join('')
    expect(texts).toContain('2.370 ürün')
    expect(texts).toContain('2 kalem')
    expect(texts).not.toMatch(/TL|Mn/) // cümlede tutar yok → toplama da yok
  })

  it('hata kartı: eski sayı bırakılmaz', async () => {
    mockServer(handler({ '/api/analytics/risk': () => ({ status: 500, body: { detail: 'çöktü' } }) }))
    renderApp('/risk')
    expect(await screen.findByText('Risk verisi alınamadı')).toBeInTheDocument()
    expect(screen.queryByTestId('risk-turleri')).toBeNull()
  })
})

describe('veri kuralları', () => {
  it('durum: teslim durumu boş → veri yok; gecikme 90 gün üstü', () => {
    expect(orderState({ delivery: [], invoice: [], date: TODAY }).kind).toBe('veri-yok')
    expect(orderState({ delivery: ['Hiç'], invoice: ['Hiç'], date: '2020-01-01' }).kind).toBe('gecikmis')
    expect(orderState({ delivery: ['Hiç'], invoice: ['Hiç'], date: TODAY }).kind).toBe('teslim-bekliyor')
    expect(orderState({ delivery: ['OK'], invoice: ['OK', 'Hiç'], date: TODAY }).kind).toBe('faturasiz')
  })
  it('para birimleri ayrı toplanır; tutarsız satır sayılır, 0 eklenmez', () => {
    expect(sumByCurrency([{ amount: 10, currency: 'TL' }, { amount: null, currency: 'TL' }, { amount: 5, currency: 'USD' }])).toEqual([
      { currency: 'TL', total: 10, missing: 1 },
      { currency: 'USD', total: 5, missing: 0 },
    ])
  })
  it('karne (M1b sözleşmesi): null boyut "veri yok" + API nedeni; toplam API’nin (null kalır)', () => {
    const m = parseScorecards([{ supplier_id: 9, otif_pct: 80, speed_score: null, trend_score: null, total_score: null, null_reasons: { speed_score: 'süre yok' } }])
    expect(m.get(9)).toMatchObject({ speed: null, trend: null, total: null, otif: 80 })
    expect(m.get(9)?.reasons).toEqual({ invoice_pct: 'neden bildirilmedi', price_stability: 'neden bildirilmedi', speed_score: 'süre yok', trend_score: 'neden bildirilmedi' })
  })
  it('12 ay: veri dönemi dışı ay null (veri yok), içindeki boş ay 0', () => {
    const s = monthlySeries([{ month: '2026-03', total: 5, orders: 1 }], { min: '2026-01-02', max: '2026-07-23' }, '2026-09-25')
    expect(s.find((m) => m.month === '2025-12')?.value).toBeNull()
    expect(s.find((m) => m.month === '2026-02')?.value).toBe(0)
    expect(s.find((m) => m.month === '2026-03')?.value).toBe(5)
    expect(s.find((m) => m.month === '2026-08')?.value).toBeNull()
  })
})

describe('390 px (telefon)', () => {
  it('tablo kart satırına döner: başlık/rozet/değer yuvaları, diğer sütunlar gizli', async () => {
    vi.stubGlobal('matchMedia', (q: string) => ({ matches: q.includes('767') || q.includes('1279'), media: q, addEventListener() {}, removeEventListener() {} }))
    mockServer(handler())
    renderApp('/siparisler')
    const grid = await screen.findByRole('grid', { name: 'Sipariş listesi' })
    const first = within(grid).getAllByRole('row')[1] as HTMLElement
    expect(first.querySelector('.dui-table__cell--ph-title')).toHaveTextContent('Tedarikçi 1')
    expect(first.querySelector('.dui-table__cell--ph-badge')).toHaveTextContent('gecikmiş')
    expect(first.querySelector('.dui-table__cell--ph-value')).toHaveTextContent('1.000')
    expect(first.querySelectorAll('.dui-table__cell--ph-none').length).toBeGreaterThan(0)
  })

  it('CSS: telefonda başlık satırı ve yuvasız hücre gizli; çekmece tam ekran; karar cümlesi alt çizgisi metne bağlı', () => {
    const phone = uiCss.split('@media (max-width: 767px)').slice(1).join('\n')
    expect(phone).toMatch(/\.dui-table__cell--ph-none\s*\{\s*display:\s*none/)
    expect(phone).toMatch(/\.dui-table__row--head/)
    // Tur 94-E Z: telefonda çekmece soldan bağlı (sağdan bağlı 100vw çekmece kaydırma çubuğu payı kadar sola taşıyıp
    // içeriği solda kesiyordu) ve tam genişlik, taşmasız (--dui-drawer-w 100vw, sol kenar 0)
    expect(phone).toMatch(/\.dui-drawer\s*\{\s*left:\s*0;\s*right:\s*auto;/)
    expect(phone).not.toMatch(/\.dui-drawer\s*\{\s*right:\s*0/)
    expect(tokensCss.split('@media (max-width: 767px)').slice(1).join('\n')).toMatch(/--dui-drawer-w:\s*100vw/)
    const tablet = uiCss.split('@media (max-width: 1279px)').slice(1).join('\n')
    expect(tablet).toMatch(/\.dui-sentence \.dui-linked\s*\{\s*border-bottom:\s*0;\s*text-decoration:\s*underline dotted/)
  })
})
