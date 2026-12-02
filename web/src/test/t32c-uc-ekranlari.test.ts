import { describe, expect, it } from 'vitest'
import { UC_EKRANLARI, ucAcik } from '../auth/yetki'
import type { Me } from '../auth/session'

/**
 * Tur 32-C (DENETIM-32A bulgu 2): kabuk süzgeci ve tedarikçi çekmecesi KPI / trend / karne listesini yalnız profilde ilgili
 * ekran açıkken ister (kapalıyken istek atılmaz → 403 üretilmez). Tablo sunucu eşlemesiyle aynı (pytest
 * test_t32c_uc_ekran_matrisi::test_arayuz_uc_ekranlari_tablosu_sunucuyla_ayni). Fixture uydurma.
 */
const me = (ekranlar: string[] | null) => ({ ekranlar }) as unknown as Me

describe('ucAcik — ekrana bağlı ortak uçlar', () => {
  it('yalnız Ekip: KPI, trend, karne listesi kapalı', () => {
    for (const u of Object.keys(UC_EKRANLARI) as (keyof typeof UC_EKRANLARI)[]) expect(ucAcik(me(['ekip']), u)).toBe(false)
  })
  it('yalnız Siparişler: hepsi kapalı; yalnız Tedarikçiler: yalnız karne listesi açık', () => {
    expect(ucAcik(me(['siparisler']), '/api/analytics/kpis')).toBe(false)
    expect(ucAcik(me(['tedarikciler']), '/api/analytics/supplier-scorecard')).toBe(true)
    expect(ucAcik(me(['tedarikciler']), '/api/analytics/kpis')).toBe(false)
  })
  it('Özet ya da Analizler açık: KPI ve trend açık', () => {
    expect(ucAcik(me(['ozet']), '/api/analytics/kpis')).toBe(true)
    expect(ucAcik(me(['analizler']), '/api/analytics/monthly-trend')).toBe(true)
    expect(ucAcik(me(['analizler']), '/api/analytics/supplier-scorecard')).toBe(true)
  })
  it('eski yanıt (ekran listesi yok) ya da oturumsuz: açık sayılır — karar sunucuda', () => {
    expect(ucAcik(me(null), '/api/analytics/kpis')).toBe(true)
    expect(ucAcik(null, '/api/analytics/kpis')).toBe(true)
  })
})
