import { describe, expect, it } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { ADMIN, KPIS, mockServer, renderApp } from './harness'
import { parseOrderProcess } from '../pages/satinalma/veri'

/**
 * Sipariş çekmecesi › Teklifler (karar 2026-10-04): ana liste = "Karşılaştırmayı göster" pop-up'ıyla aynı küme
 * (sunucu `actual_quotes`); aynı talepteki diğer ürünler katlanmış "Aynı talepteki diğer ürünler (N)" altında;
 * fiyatı 0/boş teklif "fiyat yok" (0,0 yazmaz). Sekme sayacı ana kümeyi sayar. Fixture UYDURMA.
 */
type Res = { status: number; body?: unknown }
const ok = (body: unknown): Res => ({ status: 200, body })

const SIPARIS = {
  order: { id: 123, order_no: 'PO-TL-1', supplier_id: 45, supplier_name: 'Ted A', company_id: 3, company_name: 'Deneme Firma', currency: 'TRY' },
  items: [{ id: 901, product_id: 77, product_name: 'Kalem vida', quantity: 10, unit: 'AD', unit_price: 5, amount_excl_tax: 50 }],
  basis: {},
}
const q = (id: number, ted: string, urun: string, pid: number, price: number | null, kalem: number | null) => ({
  id, supplier_id: 40 + id, supplier_name: ted, product_id: pid, product_name: urun, price, currency: 'TRY', quote_date: '2026-02-01', kalem_id: kalem,
})
const SUREC = {
  linked_requisitions: [],
  actual_quotes: [q(1, 'Ted A', 'Kalem vida', 77, 4, 901), q(2, 'Ted B', 'Kalem vida', 77, 5, 901), q(3, 'Ted D', 'Kalem vida', 77, 0, 901)],
  diger_quotes: [q(4, 'Ted X', 'Baska somun', 80, 9, null), q(5, 'Ted Y', 'Baska pul', 81, 0, null)],
  rfq_comparison: [],
  items_timeline: [],
  supplier_history: [],
  supplier_history_total: 0,
  benchmarks: {},
  basis: {},
}

function handler(url: URL): Res | undefined {
  switch (url.pathname) {
    case '/api/auth/me':
      return ok(ADMIN)
    case '/api/analytics/kpis':
      return ok(KPIS)
    case '/api/analytics/companies':
      return ok([{ id: 3, name: 'Deneme Firma', code: 'DF', order_count: 1, total_spend: 1 }])
    case '/api/orders/123':
      return ok(SIPARIS)
    case '/api/orders/123/process':
      return ok(SUREC)
    case '/api/orders/123/teklif-karsilastirma':
      return ok({ kalemler: [], tedarikciler: [] })
    case '/api/orders/123/tedarikci-gecmisi':
      return ok({ data: [], total: 0 })
    case '/api/icgoru/siparis/123':
      return ok({ rows: [] })
    default:
      return undefined
  }
}

describe('Teklifler sekmesi = pop-up kümesi', () => {
  it('veri: 0 fiyat → null (fiyat yok); diğer ürünler ayrı listede', () => {
    const p = parseOrderProcess(SUREC)
    expect(p.quotes.map((x) => x.price)).toEqual([4, 5, null])
    expect(p.quotes[0]?.kalemId).toBe(901)
    expect(p.digerQuotes.map((x) => x.id)).toEqual([4, 5])
    expect(p.digerQuotes[1]?.price).toBeNull()
  })

  it('sekme sayacı ve başlık ana kümeyi sayar; fiyatsız satır "fiyat yok"; diğer ürünler katlanmış', async () => {
    mockServer(handler)
    renderApp('/ozet?cekmece=siparis:123:teklifler')
    const tabs = await screen.findByRole('tablist', { name: 'Çekmece sekmeleri' })
    await waitFor(() => expect(within(tabs).getByRole('tab', { name: /Teklifler/ })).toHaveTextContent('3'))
    const grid = await screen.findByRole('grid', { name: 'Teklifler' })
    expect(grid).toHaveTextContent('fiyat yok')
    expect(grid).not.toHaveTextContent('0,0')
    expect(grid).not.toHaveTextContent('Baska somun')
    expect(screen.getByTestId('teklifler-baslik')).toHaveTextContent('3 teklif')
    const ac = screen.getByRole('button', { name: /Aynı talepteki diğer ürünler \(2\)/ })
    expect(ac).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByRole('grid', { name: 'Aynı talepteki diğer ürünler' })).toBeNull()
    fireEvent.click(ac)
    const diger = await screen.findByRole('grid', { name: 'Aynı talepteki diğer ürünler' })
    expect(diger).toHaveTextContent('Baska somun')
    expect(ac).toHaveAttribute('aria-expanded', 'true')
  })

  it('ana küme boş, diğer ürün teklifi var: "kalemlerle eşleşen teklif yok" + katlanmış liste (veri kaybolmaz)', async () => {
    mockServer((url) =>
      url.pathname === '/api/orders/123/process' ? ok({ ...SUREC, actual_quotes: [] }) : handler(url),
    )
    renderApp('/ozet?cekmece=siparis:123:teklifler')
    expect(await screen.findByText('Sipariş kalemleriyle eşleşen teklif yok')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Aynı talepteki diğer ürünler \(2\)/ })).toBeInTheDocument()
  })
})
