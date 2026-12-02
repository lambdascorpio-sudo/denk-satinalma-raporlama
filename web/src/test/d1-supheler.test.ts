/**
 * D1 (denetim şüpheleri, istemci):
 * - Risk › Dövizli: boş para birimi ekranda '—', Excel satır anahtarı sunucuyla aynı ('' — `satir_anahtari(None)`).
 * - Ekran filtresiyle Excel en çok 5000 satır (sunucu `SATIR_SUZ_EN_COK`): aşımda istek gitmez, "filtreyi daralt" bildirimi.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { parseRiskTurleri } from '../pages/satinalma/yapisal'
import { riskSatirAnahtari } from '../pages/RiskPage'
import { EKRAN_SATIR_SINIRI, disaAktarCalistir, ekranSatirAsimi, indirmeBildirimi, indirmeBildiriminiKapat } from '../components/indirme'

describe('Risk › Dövizli satır anahtarı sunucuyla aynı (D1 şüphe)', () => {
  it("boş para birimi ekranda '—', anahtar '' ; dolu para birimi kendisi", () => {
    const r = parseRiskTurleri({ turler: { dovizli_taahhut: { para_birimleri: [{ currency: null, tutar: 5 }, { currency: 'USD', tutar: 7 }] } } })!
    expect(r.doviz.map((x) => x.currency)).toEqual(['—', 'USD'])
    expect(r.doviz.map((x) => riskSatirAnahtari('dovizli_taahhut', x))).toEqual(['', 'USD'])
  })
})

describe('Ekran filtresiyle Excel: 5000 satır sınırı istemcide (D1 şüphe)', () => {
  afterEach(() => vi.unstubAllGlobals())
  const adres = (n: number, onek = '') => `/api/export/kesfet.xlsx?satir_suz=dahil&${Array.from({ length: n }, (_, i) => `${onek}satir=${i}`).join('&')}`

  it('sınırda geçer, aşımda (önekli anahtar dahil) aşım', () => {
    expect(EKRAN_SATIR_SINIRI).toBe(5000)
    expect(ekranSatirAsimi(adres(5000))).toBe(false)
    expect(ekranSatirAsimi(adres(5001))).toBe(true)
    expect(ekranSatirAsimi(adres(5001, 'liste_'))).toBe(true)
    expect(ekranSatirAsimi(null)).toBe(false)
  })

  it('aşımda istek gitmez, bildirim "filtreyi daraltın" der', () => {
    const fetch = vi.fn()
    vi.stubGlobal('fetch', fetch)
    indirmeBildiriminiKapat()
    disaAktarCalistir({ secimSayisi: 0, secimUrl: null, listeUrl: adres(5001) })
    expect(fetch).not.toHaveBeenCalled()
    const b = indirmeBildirimi()
    expect(b?.tur).toBe('hata')
    expect(b?.metin).toMatch(/5\.000 satır — tablo filtresini daraltın/)
  })
})
