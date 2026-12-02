import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, renderHook, screen, waitFor } from '@testing-library/react'
import { ADMIN, COMPANIES, mockServer, renderApp, bilgiMetni, type Handler } from './harness'
import { useRiskEkSatir } from '../pages/OzetPage'
import { DataTable } from '../ui'
import { FlowMap, sigdirAd } from '../ui/FlowMap'

/**
 * Tur 85 son paket: Özet risk defteri ek satırları (yalnız iki sütun, titreme yok) · akış haritası son sütun tutarı ·
 * DataTable yapışkan çubuk eşlemesi. Veri tamamen uydurma.
 */

/** Verilen ekran genişliğinde `max-width` sorgularını yanıtlar. */
function ekran(genislik: number) {
  vi.stubGlobal('matchMedia', (q: string) => {
    const m = /max-width:\s*(\d+)px/.exec(q)
    return {
      matches: m ? genislik <= Number(m[1]) : false,
      media: q,
      onchange: null,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
      addListener: () => undefined,
      removeListener: () => undefined,
      dispatchEvent: () => false,
    }
  })
}

const ilkGenislik = window.innerWidth
afterEach(() => {
  vi.unstubAllGlobals()
  window.innerWidth = ilkGenislik
})

const dizi = (n: number) => Array.from({ length: n }, (_, i) => i + 1)
const RISK = {
  single_source_products: dizi(4).map((i) => ({ product_name: `Ürün ${i}`, supplier_count: 1, total_spend: 300_000 - i })),
  late_invoice_suppliers: dizi(5).map((i) => ({ supplier_name: `Tedarikçi ${i}`, count: 2, total_amount: 40_000 - i })),
  old_pending_orders: dizi(5).map((i) => ({ order_no: String(50 + i), supplier_name: 'Ted', approval_date: '2026-01-02', age_days: 200 + i, total_spend: 25_000 - i })),
  basis: {
    single_source_products: { single_source_groups: 4, returned: 4, unknown_product_items: 0 },
    late_invoice_suppliers: { supplier_groups: 5, item_count: 10, returned: 5, delivered_missing_invoice_status: 0 },
    old_pending_orders: { order_count: 5, returned: 5, excluded_null_delivery_status: 0, filter_applied: false },
  },
}
const TEK_KAYITLI = {
  ...RISK,
  single_source_products: RISK.single_source_products.slice(0, 1),
  late_invoice_suppliers: RISK.late_invoice_suppliers.slice(0, 2),
  old_pending_orders: RISK.old_pending_orders.slice(0, 1),
}
const KPI = {
  order_count: 10,
  supplier_count: 4,
  total_spend: 1_120_000,
  otif_pct: 80,
  avg_lead_time: 12,
  basis: {
    order_count: 10,
    item_count: 40,
    date_range: { min: '2026-01-02', max: '2026-07-30' },
    avg_lead_time: { n: 30, missing_stock_date: 10 },
    otif_pct: { n: 40, missing_delivery_status: 0 },
    total_spend: { n: 40, missing_amount: 0, non_try_items: 2, missing_rate: 0, zero_because_no_data: false },
  },
}
const handler =
  (risk: unknown): Handler =>
  (url) => {
    switch (url.pathname) {
      case '/api/auth/me':
        return { status: 200, body: ADMIN }
      case '/api/analytics/companies':
        return { status: 200, body: COMPANIES }
      case '/api/analytics/kpis':
        return { status: 200, body: KPI }
      case '/api/analytics/monthly-trend':
        return { status: 200, body: [{ month: '2026-01', total_spend: 520_000, order_count: 5 }] }
      case '/api/analytics/sankey':
        return { status: 200, body: [{ company: 'Firma A', category: 'Diğer', supplier: 'Tedarikçi Z', value: 700_000 }] }
      case '/api/analytics/risk':
        return { status: 200, body: risk }
    }
    return undefined
  }

const var_ = (metin: string) => screen.queryAllByText(metin).length > 0
async function ozetAc(risk: unknown = RISK) {
  mockServer(handler(risk))
  renderApp('/ozet?yil=2026')
  await waitFor(() => expect(var_('Tedarikçi 1')).toBe(true))
}
const defterMetni = () => {
  const kart = document.getElementById('risk-defteri')?.closest('section') ?? document.body
  return `${kart.textContent ?? ''} ${bilgiMetni(kart)}`
}

describe('Tur 85c · Özet risk defteri ek satırları', () => {
  it('iki sütunlu tablet: her gruptan bir fazla satır; başlık sayıları ve Risk ekranı bağlantısı aynı', async () => {
    ekran(900)
    await ozetAc()
    expect(var_('Ürün 3')).toBe(true)
    expect(var_('Ürün 4')).toBe(false)
    expect(var_('Tedarikçi 4')).toBe(true)
    expect(var_('Tedarikçi 5')).toBe(false)
    expect(var_('Sipariş 52')).toBe(true)
    expect(var_('Sipariş 53')).toBe(false)
    expect(var_('Sonraki 3 sipariş')).toBe(true)
    const metin = defterMetni()
    expect(metin).toContain('Tek kaynak riski · 4 ürün')
    expect(metin).toContain('5 tedarikçi')
    expect(metin).toContain('Gecikmiş · 5 sipariş')
    expect(metin).toContain('ilk 3 ürün gösteriliyor')
    expect(screen.getAllByRole('button', { name: 'Risk ekranı' }).length).toBeGreaterThan(0)
  })

  // telefon burada yok: telefonda Özet kendi kart listesini çizer, RiskDefteri hiç çizilmez; kanca kararı aşağıda sınanır
  it('üç sütun (1366, dengeli değil): altı satırlık düzen değişmez', async () => {
    ekran(1366)
    await ozetAc()
    expect(var_('Ürün 2')).toBe(true)
    expect(var_('Ürün 3')).toBe(false)
    expect(var_('Tedarikçi 3')).toBe(true)
    expect(var_('Tedarikçi 4')).toBe(false)
    expect(var_('Sipariş 52')).toBe(false)
    expect(var_('Sonraki 4 sipariş')).toBe(true)
    expect(defterMetni()).toContain('ilk 2 ürün gösteriliyor')
  })

  it('grupta yeterli kayıt yoksa satır uydurulmaz, sonraki satırı da çıkmaz', async () => {
    ekran(900)
    await ozetAc(TEK_KAYITLI)
    expect(var_('Ürün 1')).toBe(true)
    expect(var_('Ürün 2')).toBe(false)
    expect(var_('Tedarikçi 2')).toBe(true)
    expect(var_('Tedarikçi 3')).toBe(false)
    expect(var_('Sipariş 51')).toBe(true)
    expect(screen.queryAllByText(/^Sonraki \d+ sipariş$/)).toHaveLength(0)
    expect(defterMetni()).toContain('ilk 1 ürün gösteriliyor')
  })

  it('tablet ve telefon kararı dengesizlik ölçümüne bağlı değil (titreşemez)', () => {
    ekran(900)
    const tablet = renderHook(({ d }) => useRiskEkSatir(d), { initialProps: { d: false } })
    expect(tablet.result.current).toBe(true)
    tablet.rerender({ d: true })
    expect(tablet.result.current).toBe(true)
    tablet.rerender({ d: false })
    expect(tablet.result.current).toBe(true)
    tablet.unmount()
    ekran(400)
    const telefon = renderHook(({ d }) => useRiskEkSatir(d), { initialProps: { d: true } })
    expect(telefon.result.current).toBe(false)
  })

  it('masaüstü: yalnız dengeli iken ek satır; ek satır kararı art arda bozarsa o genişlikte durur, genişlik değişince döner', () => {
    ekran(1366)
    window.innerWidth = 1366
    const { result, rerender } = renderHook(({ d }) => useRiskEkSatir(d), { initialProps: { d: false } })
    expect(result.current).toBe(false)
    rerender({ d: true })
    expect(result.current).toBe(true)
    // ilk bozma kilitlemez (yükleme sırasında da olabilir)
    rerender({ d: false })
    expect(result.current).toBe(false)
    rerender({ d: true })
    expect(result.current).toBe(true)
    // ikinci bozma: dengeli ↔ değil döngüsü durur, iki sütun altı satırda sabit
    rerender({ d: false })
    rerender({ d: true })
    expect(result.current).toBe(false)
    rerender({ d: false })
    rerender({ d: true })
    expect(result.current).toBe(false)
    window.innerWidth = 1500
    rerender({ d: true })
    expect(result.current).toBe(true)
  })
})

describe('Tur 85c · akış haritası son sütun tutarı', () => {
  const AD = 'ÇOK UZUN TEDARİKÇİ ANONİM ŞİRKETİ SANAYİ VE TİCARET'
  const TUTAR = '1.234.567.890 TL'
  const NODES = [
    { id: 'f', label: 'Firma', column: 0 },
    { id: 'g', label: 'Grup', column: 1 },
    { id: 't', label: AD, column: 2 },
  ]
  const LINKS = [
    { source: 'f', target: 'g', value: 5 },
    { source: 'g', target: 't', value: 5 },
  ]

  it('tutar SVG sağ kenarına yaslı ve tam; uzun ad tutarın solunda kalacak kadar kısalır', () => {
    const { container } = render(<FlowMap nodes={NODES} links={LINKS} columns={['A', 'B', 'C']} formatValue={() => TUTAR} label="Akış" minWidth={760} />)
    const svg = container.querySelector('svg.dui-flow__svg')!
    const W = Number(svg.getAttribute('width'))
    const tutarlar = [...svg.querySelectorAll('text.dui-flow__value')].filter((t) => t.getAttribute('text-anchor') === 'end' && !t.classList.contains('dui-flow__halo'))
    expect(tutarlar).toHaveLength(1)
    const tutar = tutarlar[0]!
    expect(tutar.textContent).toBe(TUTAR)
    expect(Number(tutar.getAttribute('x'))).toBeLessThanOrEqual(W)
    const adlar = [...svg.querySelectorAll('text.dui-flow__label')]
    const ad = adlar[adlar.length - 1]!
    expect(ad.textContent).toMatch(/…$/)
    expect(ad.textContent).not.toContain(TUTAR)
    // büyük harf en çok 10 px: ad, tutarın başladığı yerden önce biter
    const bitis = Number(ad.getAttribute('x')) + [...(ad.textContent ?? '')].length * 10
    expect(bitis).toBeLessThanOrEqual(W - 4 - TUTAR.length * 7.8 - 8 + 10)
  })

  it('sigdirAd: sığan ad aynen, sığmayan büyük harfli ad px içinde kısalır', () => {
    expect(sigdirAd('Kısa ad', 200)).toBe('Kısa ad')
    const kisa = sigdirAd('A'.repeat(60), 100)
    expect(kisa).toMatch(/…$/)
    expect([...kisa.slice(0, -1)].length * 10 + 8).toBeLessThanOrEqual(100)
    expect(sigdirAd('İ'.repeat(30), 100).length).toBeLessThan(sigdirAd('i'.repeat(30), 100).length)
  })
})

describe('Tur 85c · DataTable yapışkan yatay çubuk', () => {
  const olcu = (el: Element, ad: string, deger: number) => Object.defineProperty(el, ad, { configurable: true, writable: true, value: deger })

  it('çubuk tabloyu, tablo çubuğu kaydırır (başlık kabı da gelir)', () => {
    const tablo = () => <DataTable rows={[{ id: 1 }]} columns={[{ key: 'a', header: 'A', cell: () => 'x' }]} rowKey={(r: { id: number }) => String(r.id)} label="Uyd tablo" />
    const { rerender } = render(tablo())
    const kok = screen.getByRole('grid', { name: 'Uyd tablo' })
    const govde = kok.querySelector('.dui-table__govde')!
    const bas = kok.querySelector('.dui-table__bas')!
    olcu(govde, 'scrollWidth', 2000)
    olcu(govde, 'clientWidth', 800)
    rerender(tablo())
    const cubuk = kok.querySelector<HTMLElement>(':scope > .dui-table__yatay')!
    expect(cubuk).not.toBeNull()
    expect((cubuk.firstElementChild as HTMLElement).style.width).toBe('2000px')

    cubuk.scrollLeft = 500
    fireEvent.scroll(cubuk)
    expect(govde.scrollLeft).toBe(500)

    govde.scrollLeft = 120
    fireEvent.scroll(govde)
    expect(cubuk.scrollLeft).toBe(120)
    expect(bas.scrollLeft).toBe(120)
  })
})
