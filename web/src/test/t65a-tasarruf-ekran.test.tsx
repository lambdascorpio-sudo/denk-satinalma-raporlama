import { describe, expect, it } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler } from './harness'

/**
 * Tur 65-A (1) — Teklifler › Tasarruf sekmesinde ortak tablo araması: kutu (TabloArama) görünür, URL `ara` liste ucuna
 * `search` olarak gider (Excel adresi aynı `tasQuery`den kurulur); tutar sütunu 2 hane. Veriler UYDURMA.
 */
const s = (anahtar: string, o: Partial<Record<string, unknown>> = {}) => ({
  anahtar, ad: anahtar.toUpperCase(), grup: 'malzeme', tur: 'metin', varsayilan_gorunur: true, filtrelenir: true,
  siralanir: false, veri_yok: false, suzgec_anahtari: null, ...o,
})
const OZET = (satir: number, toplam: number) => ({ satir, toplam_satir: toplam, toplam_try: null, kural: 'k', n: 0 })
const h: Handler = (url) => {
  const p = url.pathname
  if (p === '/api/auth/me') return { status: 200, body: ADMIN }
  if (p === '/api/analytics/companies') return { status: 200, body: COMPANIES }
  if (p === '/api/tablolar/tasarruf/sutunlar')
    return { status: 200, body: { tablo: 'tasarruf', gruplar: [{ anahtar: 'malzeme', ad: 'Malzeme' }], sutunlar: [s('product_code'), s('product_name'), s('actual_amount', { grup: 'tutar', tur: 'sayi', siralanir: true }), s('saving', { grup: 'tutar', tur: 'sayi', siralanir: true })] } }
  if (p === '/api/quotes/savings')
    return { status: 200, body: { total: 1, data: [{ product_id: 1, product_code: 'U-1', product_name: 'Uyd Tasarruf Ürün', currency: 'EUR', actual_amount: 277.5, saving: 20, items: 1 }], totals_by_currency: {}, basis: {}, tablo_ozet: OZET(1, 2) } }
  if (p === '/api/views') return { status: 200, body: [] }
  return { status: 200, body: {} }
}

describe('Tasarruf sekmesi araması', () => {
  it('kutu görünür; ?ara= savings ucuna search olarak gider; tutar 2 hane', async () => {
    const { calls } = mockServer(h)
    renderApp('/teklifler?sekme=tasarruf&ara=uyd&sutunlar=product_name,actual_amount')
    const kutu = (await screen.findByTestId('tasarruf-ara')) as HTMLInputElement
    expect(kutu.value).toBe('uyd')
    await waitFor(() => {
      const l = calls.filter((c) => c.path === '/api/quotes/savings' && new URLSearchParams(c.search).get('limit') !== '1')
      expect(l.length).toBeGreaterThan(0)
      expect(new URLSearchParams(l.at(-1)!.search).get('search')).toBe('uyd')
    })
    const grid = await screen.findByRole('grid', { name: 'Tasarruf bulunan ürünler' })
    expect(grid).toHaveTextContent('277,50')
  })

  it('Tur 81: rakipsiz kalem: tasarruf hücresi "veri yok", dayanak cümlesi sayıyı yazar, 0 gösterilmez', async () => {
    const rakipsiz: Handler = (url, init) => url.pathname === '/api/quotes/savings'
      ? { status: 200, body: { total: 1, data: [{ product_id: 1, product_code: 'U-1', product_name: 'Uyd Tasarruf Ürün', currency: 'EUR', actual_amount: 277.5, saving: null, items: 2 }], totals_by_currency: { EUR: { products: 1, items: 2, saving: null, items_with_saving: 0 } }, basis: { rakipsiz_kalem: 2 }, tablo_ozet: OZET(1, 1) } }
      : h(url, init)
    mockServer(rakipsiz)
    renderApp('/teklifler?sekme=tasarruf&sutunlar=product_name,saving')
    const grid = await screen.findByRole('grid', { name: 'Tasarruf bulunan ürünler' })
    await waitFor(() => expect(grid).toHaveTextContent('veri yok'))
    await waitFor(() => expect(document.body.textContent).toContain('2 kalemde rakip teklifi yok, fırsat hesaplanmadı.'))
    expect(document.body.textContent).not.toContain('EUR 0')
  })
})
