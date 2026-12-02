/** Tur 35-B — negatif onay → stok süresi "tutarsız tarih N" olarak ekranda sayılır (veriler uydurma). */
import { describe, expect, it } from 'vitest'
import { screen } from '@testing-library/react'
import { ADMIN, COMPANIES, KPIS, mockServer, renderApp, type Handler } from './harness'
import { parseKpis } from '../pages/ozet/veri'

type Res = { status: number; body?: unknown; headers?: Record<string, string> }
const asciiJson = (v: unknown) => JSON.stringify(v).replace(/[^\x20-\x7e]/g, (c) => '\\u' + c.charCodeAt(0).toString(16).padStart(4, '0'))
const ok = (body: unknown, basis?: unknown): Res => ({ status: 200, body, headers: basis ? { 'x-basis': asciiJson(basis) } : undefined })

const KARNE = (id: number, name: string) => ({
  supplier_id: id, supplier_name: name, total_items: 40, order_count: 3, otif_pct: 80, invoice_pct: 90,
  price_stability: 70, speed_score: 70, trend_score: 60, total_score: 72, total_score_dims: 5, null_reasons: {},
  otif_6m: [], avg_delivery_days: 10, delivery_n: 39, delivery_tutarsiz_tarih: 1,
})

function handler(): Handler {
  return (url) => {
    switch (url.pathname) {
      case '/api/auth/me': return ok(ADMIN)
      case '/api/analytics/companies': return ok(COMPANIES)
      case '/api/analytics/kpis': return ok(KPIS)
      case '/api/analytics/supplier-scorecard':
        return ok([KARNE(1, 'Uydurma Ltd'), KARNE(2, 'Hayali AŞ')], {
          excluded_under_2_orders: 0, total_score_null_eligible: 0, min_dims_for_total: 3,
          tutarsiz_tarih: 7, lead_excluded_negative: 7,
        })
      case '/api/analytics/breakdown': return ok({ rows: [], basis: {} })
      case '/api/analytics/lead-time': return ok({ stats: {}, histogram: {}, basis: {} })
    }
    return undefined
  }
}

describe('Tur 35-B · tutarsız tarih', () => {
  it('kpis dayanağı: avg_lead_time.excluded_negative → lead.tutarsizTarih', () => {
    const k = parseKpis({ basis: { avg_lead_time: { n: 10, missing_stock_date: 2, excluded_negative: 3 } } })
    expect(k.basis?.lead).toEqual({ n: 10, missingStockDate: 2, tutarsizTarih: 3, onayYok: null, terminOnce: null, baslangicYok: null })
  })

  it('kpis dayanağında alan yoksa veri yok (null), 0 değil', () => {
    const k = parseKpis({ basis: { avg_lead_time: { n: 10 } } })
    expect(k.basis?.lead.tutarsizTarih).toBeNull()
  })

  it('Performans karne dayanağı tutarsız tarih sayısını gösterir', async () => {
    mockServer(handler())
    renderApp('/performans')
    const d = await screen.findByTestId('karne-dayanak')
    expect(d.textContent).toContain('tutarsız tarih 7 kalem')
  })
})
