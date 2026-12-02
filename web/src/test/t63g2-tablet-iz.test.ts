import { describe, expect, it } from 'vitest'
import { basligaGoreIz } from '../ui/DataTable'
import { idealGenislik } from '../ui/sutunTurleri'

// Tur 63-G2 — tablet (768–1279) izi başlığı kesmez: sayfanın verdiği iz yalnız ALT sınırdır.
describe('basligaGoreIz (tablet izi)', () => {
  const bas = (header: string, huni: boolean, ok: boolean) => idealGenislik({ baslik: header, tur: 'metin', degerler: [], huni, ok })

  it('dar px izi başlık genişliğine çıkar (Tedarikçiler "Son sipariş" 70 px)', () => {
    const c = { header: 'Son sipariş', width: '70px', sortValue: () => 0 }
    const r = basligaGoreIz(c, true)
    const beklenen = bas('Son sipariş', true, true)
    expect(beklenen).toBeGreaterThan(70)
    expect(r).toEqual({ iz: `${beklenen}px`, taban: beklenen })
  })

  it('geniş px izi olduğu gibi kalır', () => {
    expect(basligaGoreIz({ header: 'Pay', width: '104px' }, false)).toEqual({ iz: '104px', taban: 104 })
  })

  it('minmax alt sınırı başlığa çıkar, üst sınır korunur', () => {
    const c = { header: 'Harcama (TRY, kur çevrimli)', width: 'minmax(104px, 1fr)' }
    const t = bas(c.header, false, false)
    expect(basligaGoreIz(c, false)).toEqual({ iz: `minmax(${t}px, 1fr)`, taban: t })
  })

  it('izsiz sütun en az 120 px, uzun başlıkta başlık kadar; (i) payı eklenir', () => {
    expect(basligaGoreIz({ header: 'Ad' }, false).iz).toBe('minmax(120px, 1fr)')
    const uzun = 'Teslim süresi ortalaması (gün)'
    const t = bas(uzun, true, false) + 18
    expect(basligaGoreIz({ header: uzun, info: 'x' }, true)).toEqual({ iz: `minmax(${t}px, 1fr)`, taban: t })
  })
})
