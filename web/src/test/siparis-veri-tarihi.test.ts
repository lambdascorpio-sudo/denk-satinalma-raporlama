/** Sipariş çekmecesi: yaş/gecikme "bugün"e değil API veri tarihine göre (kırmızı çizgi 1: döküm eskidikçe yaşlanmaz). */
import { describe, expect, it } from 'vitest'
import { orderState, parseOrderDetail, parseOrderRow } from '../pages/satinalma/veri'

const yanit = (basis?: Record<string, unknown>) => ({
  order: { id: 3, order_no: 'P3', approval_date: '2025-02-01' },
  items: [{ id: 1, delivery_status: 'Hiç', invoice_status: 'Hiç' }],
  ...(basis ? { basis } : {}),
})

describe('sipariş detayı veri tarihi', () => {
  it('veri tarihi ve eşik API dayanağından okunur', () => {
    const o = parseOrderDetail(yanit({ reference_date: '2025-06-30', threshold_days: 90 }))!
    expect(o.refDate).toBe('2025-06-30')
    expect(o.thresholdDays).toBe(90)
    const st = orderState({ delivery: ['Hiç'], invoice: ['Hiç'], date: o.date }, o.refDate!, o.thresholdDays!)
    expect(st).toEqual({ kind: 'gecikmis', days: 149 })      // bugüne göre değil: 2025-02-01 → 2025-06-30
  })
  it('veri tarihi yoksa yaş hesaplanmaz, gecikmiş denmez', () => {
    const o = parseOrderDetail(yanit())!
    expect(o.refDate).toBeNull()
    const st = orderState({ delivery: ['Hiç'], invoice: ['Hiç'], date: o.refDate ? o.date : null })
    expect(st.kind).toBe('teslim-bekliyor')
  })
})

// Tur 47 I: sipariş durumu sunucu açık kalem sayısına (acik_items = metrikler.ACIK_KALEM) bağlı — sunucu "gecikmiş"
// süzgeciyle aynı küme (tests/test_t47i_acik_fatura.py fikstürü: 'OK' + stok boş → açık; 'Hiç' + stok dolu → teslim)
describe('Tur 47 I orderState · açık kalem sayısı', () => {
  const REF = '2025-12-31'
  it("'OK' ama açık kalem var (stok girişi boş) → gecikmiş", () => {
    expect(orderState({ delivery: ['OK'], invoice: ['Hiç'], date: '2025-01-01', openItems: 1 }, REF, 90)).toEqual({ kind: 'gecikmis', days: 364 })
  })
  it("'Hiç' ama açık kalem yok (stok girişi dolu) → teslim edilmiş, gecikmiş değil", () => {
    expect(orderState({ delivery: ['Hiç'], invoice: ['OK'], date: '2025-01-01', openItems: 0 }, REF, 90).kind).toBe('normal')
  })
  it('teslim durumu boş ama açık kalem var → veri yok değil, bekliyor', () => {
    expect(orderState({ delivery: [], invoice: [], date: '2025-12-01', openItems: 1 }, REF, 90)).toEqual({ kind: 'teslim-bekliyor', days: 30 })
  })
  it('eşik aynı: 90 gün gecikmiş değil, 91 gün gecikmiş', () => {
    expect(orderState({ delivery: ['OK'], invoice: [], date: '2025-10-02', openItems: 2 }, REF, 90).kind).toBe('teslim-bekliyor')
    expect(orderState({ delivery: ['OK'], invoice: [], date: '2025-10-01', openItems: 2 }, REF, 90).kind).toBe('gecikmis')
  })
  it('sayı yoksa (eski yanıt) eski kural', () => {
    expect(orderState({ delivery: ['Hiç'], invoice: ['Hiç'], date: '2025-01-01', openItems: null }, REF, 90).kind).toBe('gecikmis')
    expect(orderState({ delivery: [], invoice: [], date: '2025-01-01' }, REF, 90).kind).toBe('veri-yok')
  })
  it('parseOrderRow acik_items okur', () => {
    expect(parseOrderRow({ id: 5, acik_items: 3 })?.openItems).toBe(3)
    expect(parseOrderRow({ id: 5 })?.openItems).toBeNull()
  })
})
