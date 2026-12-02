import { describe, expect, it } from 'vitest'
import { parseFirmaGostergeleri, sureHucresi } from '../pages/satinalma/firmaGostergeleri'
import { parseOrderDetail } from '../pages/satinalma/veri'

// T24A: firma göstergeleri ucundaki talep → sipariş / sipariş → onay alanları (uydurma veri)
const yanit = (siparisTarihi: boolean, ts: unknown, so: unknown) => ({
  veri_yok: false,
  siparis_tarihi: siparisTarihi,
  kurallar: { siparis_onay: 'medyan · onay tarihi − sipariş tarihi' },
  satirlar: [{ company_id: 1, company_code: '01', company_name: 'Uyd Firma', kalem: 3, performans: { talep_siparis: ts, siparis_onay: so }, nakit: {} }],
})

describe('T24A sipariş süreleri', () => {
  it('değer ve dayanak sunucudan aynen okunur', () => {
    const d = parseFirmaGostergeleri(yanit(true, { deger: 2, n: 3, neden: null }, { deger: 2.5, n: 2, neden: null }))!
    expect(d.siparisTarihi).toBe(true)
    const f = d.satirlar[0]!
    expect(f.talepSiparis).toEqual({ deger: 2, n: 3, neden: null })
    expect(f.siparisOnay).toEqual({ deger: 2.5, n: 2, neden: null })
    expect(sureHucresi(f.siparisOnay).alt).toBe('medyan · 2 sipariş')
  })

  it('sipariş tarihi yoksa değer 0 değil, veri yok + neden', () => {
    const neden = 'sipariş tarihi yok — Sipariş Tarihi sütunu yüklenince açılır'
    const d = parseFirmaGostergeleri(yanit(false, { deger: null, n: null, neden, kilitli: true }, { deger: null, n: null, neden, kilitli: true }))!
    expect(d.siparisTarihi).toBe(false)
    const h = sureHucresi(d.satirlar[0]!.talepSiparis)
    expect(h.alt).toBe(neden)
  })
})

// T24A devam: sipariş çekmecesi — başlık/yaş/son alım dönem tarihinden (onay, yoksa sipariş); "Onay tarihi" satırı onaydan
describe('T24A dönem tarihi (sipariş çekmecesi)', () => {
  const detay = (o: Record<string, unknown>) =>
    parseOrderDetail({ order: { id: 7, order_no: 'D2', ...o }, items: [], basis: {} })!
  it('onay boş + sipariş tarihi dolu: dönem = sipariş tarihi, onay boş kalır', () => {
    const d = detay({ approval_date: null, order_date: '2025-12-20', donem_tarihi: '2025-12-20' })
    expect(d.donemDate).toBe('2025-12-20')
    expect(d.date).toBeNull()
    expect(d.orderDate).toBe('2025-12-20')
  })
  it('eski sunucu yanıtı (donem_tarihi yok): dönem = onay tarihi', () => {
    expect(detay({ approval_date: '2026-03-10' }).donemDate).toBe('2026-03-10')
  })
})
