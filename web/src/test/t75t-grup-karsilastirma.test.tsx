/** Tur 75-T (karar: "teklif çekmecesinde karşılaştırmayı ekleyebilir miyiz"): teklif grubu çekmecesinde "Karşılaştırmayı
 * göster" — grubun bağlı siparişinin karşılaştırma ucundan; siparişe bağlanmamış grupta kapalı ve neden yazılı.
 * Liste varsayılan görünümünde "Teklif verenler" sütunu. Uydurma veri. */
import { describe, expect, it } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import { ADMIN, mockServer, renderApp } from './harness'
import { GRUP_VARSAYILAN, parseGroup } from '../pages/TekliflerPage'

const grup = (bagli: { id: number; order_no: string }[], ek: Record<string, unknown> = {}) => ({
  group: { key: 'K1', product_code: 'UYD-1', product_name: 'Uyd Ürün', product_id: 5, currency: 'TRY', quote_count: 2, supplier_count: 2, min_price: 10, overpaid: 20, overpaid_status: 'computed', bagli_siparisler: bagli, winner: null, ...ek },
  quotes: [
    { id: 1, supplier_id: 3, supplier_name: 'Uyd Bir', price: 12, currency: 'TRY', is_winner: false, is_lowest: false, excluded_reason: null },
    { id: 2, supplier_id: 4, supplier_name: 'Uyd Iki', price: 10, currency: 'TRY', is_winner: false, is_lowest: true, excluded_reason: null },
  ],
  basis: {},
})

describe('Tur 75-T teklif grubu karşılaştırması', () => {
  it('bağlı siparişi olan grupta düğme açık (siparişin karşılaştırma ucu)', async () => {
    const { calls } = mockServer((url) => {
      if (url.pathname === '/api/auth/me') return { status: 200, body: ADMIN }
      if (url.pathname === '/api/quotes/comparisons/K1') return { status: 200, body: grup([{ id: 9, order_no: 'S9' }]) }
      if (url.pathname === '/api/orders/9/teklif-karsilastirma') return { status: 200, body: { sutunlar: [], satirlar: [], karsilastirilabilir: 2, teklif_sayisi: 2 } }
      return undefined
    })
    renderApp('/teklifler?grup=K1')
    const d = await screen.findByTestId('grup-karsilastirmayi-goster')
    await waitFor(() => expect(d).toBeEnabled())
    expect(d).toHaveTextContent('Karşılaştırmayı göster')
    expect(calls.some((c) => c.path === '/api/orders/9/teklif-karsilastirma')).toBe(true)
  })

  it('siparişe bağlanmamış grupta kapalı, nedeni yazılı', async () => {
    mockServer((url) => {
      if (url.pathname === '/api/auth/me') return { status: 200, body: ADMIN }
      if (url.pathname === '/api/quotes/comparisons/K1') return { status: 200, body: grup([]) }
      return undefined
    })
    renderApp('/teklifler?grup=K1')
    const d = await screen.findByTestId('grup-karsilastirmayi-goster')
    expect(d).toBeDisabled()
    expect(screen.getByTestId('grup-karsilastirma')).toHaveTextContent('siparişe bağlanmadı')
  })

  const rakipli = (rakip: number) => grup([], {
    min_price: 29.5, rakip_en_ucuz: rakip, overpaid: 0, overpaid_status: 'computed',
    winner: { supplier_id: 3, supplier_name: 'Uyd Bir', quote_price: 30.39, ordered_qty: 1000, order_ids: [], order_nos: [] },
  })

  it('Tur 81-B: kazananın kendi teklifi rakipten ucuzsa rakip fiyatı çekmecede söylenir', async () => {
    mockServer((url) => {
      if (url.pathname === '/api/auth/me') return { status: 200, body: ADMIN }
      if (url.pathname === '/api/quotes/comparisons/K1') return { status: 200, body: rakipli(32.3) }
      return undefined
    })
    renderApp('/teklifler?grup=K1')
    expect(await screen.findByTestId('grup-rakip-notu')).toHaveTextContent('rakiplerin en ucuzu 32,3')
  })

  it('Tur 81-B: en ucuz rakibin kendisiyse not çıkmaz', async () => {
    mockServer((url) => {
      if (url.pathname === '/api/auth/me') return { status: 200, body: ADMIN }
      if (url.pathname === '/api/quotes/comparisons/K1') return { status: 200, body: rakipli(28) }
      return undefined
    })
    renderApp('/teklifler?grup=K1')
    await screen.findByTestId('grup-karsilastirmayi-goster')
    expect(screen.queryByTestId('grup-rakip-notu')).toBeNull()
  })

  it('bağlı siparişler ayrıştırılır; varsayılan görünümde Teklif verenler', () => {
    expect(parseGroup({ key: 'k', bagli_siparisler: [{ id: 3, order_no: 'S3' }, { id: null }] })?.bagli).toEqual([{ id: 3, no: 'S3' }])
    expect(GRUP_VARSAYILAN).toContain('teklif_verenler')
  })
})
