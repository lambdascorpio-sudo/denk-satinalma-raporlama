/** Tur 37-F — karne dayanağı: tabloya girmeyen tutarsız tarihli kalemler sunucunun dürüst etiketiyle (veriler uydurma). */
import { describe, expect, it } from 'vitest'
import { screen } from '@testing-library/react'
import { ADMIN, COMPANIES, KPIS, mockServer, renderApp, type Handler } from './harness'

type Res = { status: number; body?: unknown; headers?: Record<string, string> }
const asciiJson = (v: unknown) => JSON.stringify(v).replace(/[^\x20-\x7e]/g, (c) => '\\u' + c.charCodeAt(0).toString(16).padStart(4, '0'))
const ok = (body: unknown, basis?: unknown): Res => ({ status: 200, body, headers: basis ? { 'x-basis': asciiJson(basis) } : undefined })

const KARNE = (id: number, name: string) => ({
  supplier_id: id, supplier_name: name, total_items: 40, order_count: 3, otif_pct: 80, invoice_pct: 90,
  price_stability: 70, speed_score: 70, trend_score: 60, total_score: 72, total_score_dims: 5, null_reasons: {},
  otif_6m: [], avg_delivery_days: 10, delivery_n: 39, delivery_tutarsiz_tarih: 1,
})

const ETIKET = "3 tedarikçi 2'den az sipariş, tabloda yok (5 tutarsız kalem) · 1 tutarsız kalemin tedarikçisi boş, tabloda yok"

function handler(tabloDisi: unknown): Handler {
  return (url) => {
    switch (url.pathname) {
      case '/api/auth/me': return ok(ADMIN)
      case '/api/analytics/companies': return ok(COMPANIES)
      case '/api/analytics/kpis': return ok(KPIS)
      case '/api/analytics/supplier-scorecard':
        return ok([KARNE(1, 'Uydurma Ltd'), KARNE(2, 'Hayali AŞ')], {
          excluded_under_2_orders: 3, total_score_null_eligible: 0, min_dims_for_total: 3,
          tutarsiz_tarih: 2, lead_excluded_negative: 8, tutarsiz_tarih_tablo_disi: tabloDisi,
        })
      case '/api/analytics/breakdown': return ok({ rows: [], basis: {} })
      case '/api/analytics/lead-time': return ok({ stats: {}, histogram: {}, basis: {} })
    }
    return undefined
  }
}

describe('Tur 37-F · karne tablo dışı tutarsız tarih', () => {
  it('sunucunun etiketi dayanakta aynen görünür (arayüz sayı türetmez)', async () => {
    mockServer(handler({ az_siparis_tedarikci: 3, az_siparis_kalem: 5, tedarikcisiz_kalem: 1, kalem_toplam: 8, etiket: ETIKET }))
    renderApp('/performans')
    const d = await screen.findByTestId('karne-dayanak')
    expect(d.textContent).toContain('tutarsız tarih 2 kalem')
    expect(d.textContent).toContain(`tablo dışı: ${ETIKET}`)
  })

  it('etiket yoksa (null) tablo dışı metni yok', async () => {
    mockServer(handler({ az_siparis_tedarikci: 0, az_siparis_kalem: 0, tedarikcisiz_kalem: 0, kalem_toplam: 2, etiket: null }))
    renderApp('/performans')
    const d = await screen.findByTestId('karne-dayanak')
    expect(d.textContent).toContain('tutarsız tarih 2 kalem')
    expect(d.textContent).not.toContain('tablo dışı')
  })
})
