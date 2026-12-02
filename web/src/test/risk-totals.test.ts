/** Tur 4 M1 sonrası risk ucu: sayılar `totals` içinde; sayfalı liste uzunluğu sayı yerine GEÇMEZ. */
import { describe, expect, it } from 'vitest'
import { parseRiskData } from '../pages/satinalma/veri'
import { parseRisk } from '../pages/ozet/veri'
import { riskSayfalari } from '../pages/RiskPage'

const yanit = {
  single_source_products: [{ product_name: 'A', total_spend: 10 }],
  late_invoice_suppliers: [{ supplier_name: 'X', count: 1, total_amount: 5 }],
  old_pending_orders: [],
  totals: {
    single_source_products: { count: 181, amount: 117 },
    late_invoice_suppliers: { count: 42, amount: 9, item_count: 60 },
    old_pending_orders: { count: 0, amount: null },
  },
  basis: {
    single_source_products: { count: 181, returned: 1 },
    late_invoice_suppliers: { item_count: 60, returned: 1 },
    old_pending_orders: { order_count: 0, item_count: 0, returned: 0, filter_applied: true },
  },
}

describe('risk toplamları', () => {
  it('Risk ekranı sayıları totals alanından okur', () => {
    const r = parseRiskData(yanit)
    expect(r?.singleGroups).toBe(181)
    expect(r?.lateSuppliers).toBe(42)
  })
  it('Özet sayıları totals alanından okur', () => {
    const r = parseRisk(yanit)
    expect(r.basis.ss?.groups).toBe(181)
    expect(r.basis.li?.supplierGroups).toBe(42)
  })
  it('tanım ve tam tutar API dayanağından gelir; tutar sayfalı listeden toplanmaz', () => {
    const y = {
      ...yanit,
      basis: {
        ...yanit.basis,
        single_source_products: { ...yanit.basis.single_source_products, tanim: 'son 12 ay içinde ≥2 sipariş' },
        old_pending_orders: { ...yanit.basis.old_pending_orders, tanim: 'X', reference_date: '2026-07-23' },
      },
    }
    const r = parseRiskData(y)
    expect(r?.singleTanim).toBe('son 12 ay içinde ≥2 sipariş')
    expect(r?.oldRefDate).toBe('2026-07-23')
    expect(r?.singleAmount).toBe(117)                // listede yalnız 10 var; toplam 117
    expect(parseRisk(y).totals.ss).toBe(117)
    expect(parseRiskData(yanit)?.singleTanim).toBeNull()   // tanım gelmezse uydurulmaz
  })
  it('totals yoksa eski dayanak alanı kullanılır, o da yoksa veri yok (null)', () => {
    const eski = { ...yanit, totals: undefined, basis: { single_source_products: { single_source_groups: 7 } } }
    expect(parseRiskData(eski)?.singleGroups).toBe(7)
    expect(parseRiskData({ ...eski, basis: {} })?.singleGroups).toBeNull()
  })
})

describe('Risk listesi 500 tavanı yok (Mesaj 40 · Tur 52 P1-B)', () => {
  // uç `limit` ≤500 verir ama `offset` alır: 500'ü aşan liste 500'lük sayfalarla birleşir, satır sessiz kesilmez
  const satir = (i: number) => ({ product_id: i, product_name: `U${i}`, total_spend: 1 })
  const getir = (toplam: number) => {
    const istekler: Record<string, unknown>[] = []
    const f = async (q: Record<string, unknown>) => {
      istekler.push(q)
      const off = Number(q.offset ?? 0)
      const n = Math.max(0, Math.min(Number(q.limit), toplam - off))
      return { ...yanit, single_source_products: Array.from({ length: n }, (_, i) => satir(off + i)) }
    }
    return { istekler, f }
  }
  it('≤500: tek istek, offset yok (üst çubuk sayacıyla aynı sorgu biçimi)', async () => {
    const { istekler, f } = getir(1000)
    const r = await riskSayfalari({ year: 2026 }, 70, f)
    expect(istekler).toEqual([{ year: 2026, limit: 70 }])
    expect(r?.single).toHaveLength(70)
  })
  it('>500: 500 + offset=500 sayfası birleşir; toplamlar ilk sayfadan', async () => {
    const { istekler, f } = getir(1000)
    const r = await riskSayfalari({}, 550, f)
    expect(istekler).toEqual([{ limit: 500 }, { limit: 50, offset: 500 }])
    expect(r?.single).toHaveLength(550)
    expect(r?.single[549]?.productId).toBe(549)
    expect(r?.singleGroups).toBe(181)
  })
  it('liste bitince durur (sayfa dolmadıysa sonraki istenmez)', async () => {
    const { istekler, f } = getir(520)
    const r = await riskSayfalari({}, 1500, f)
    expect(r?.single).toHaveLength(520)
    expect(istekler.length).toBe(2)
  })
})
