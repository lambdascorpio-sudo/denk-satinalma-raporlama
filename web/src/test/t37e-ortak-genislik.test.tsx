import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ADMIN, COMPANIES, KPIS, mockServer, renderApp, type Handler } from './harness'
import {
  CEKMECE_EN_COK,
  CEKMECE_EN_DAR,
  CEKMECE_VARSAYILAN,
  ESKI_GENISLIK_ANAHTARI,
  GENISLIK_ANAHTARI,
  SAYFA_EN_AZ,
  genisletHedefi,
  genisMi,
  yanYerlesim,
  yonetici,
} from '../drawer/cekmeceYoneticisi'

/**
 * Tur 37-E — TEK ORTAK çekmece genişliği (karar 2026-10-03: "biri geniş biri dar açılıyor; ikisi de aynı genişlikte
 * açılsın, ne çok dar ne çok geniş"). Tüm türler (karşılaştırma dahil) aynı değerde; yeni çekmece eskileri SIKIŞTIRMAZ,
 * sığmıyorsa en eski dock'a iner. Fixture UYDURMA.
 */

const ted = (id: number, name: string) => ({
  supplier: { id, name },
  company_breakdown: [{ company_id: 3, company_name: 'Üç A.Ş.', order_count: 2, total_try: 100 }],
  top_products: [],
  monthly_trend: [],
})
const urun = (id: number, name: string) => ({ product: { id, name }, supplier_comparison: [], orders: [] })

const handler: Handler = (url) => {
  switch (url.pathname) {
    case '/api/auth/me':
      return { status: 200, body: ADMIN }
    case '/api/analytics/kpis':
      return { status: 200, body: KPIS }
    case '/api/analytics/companies':
      return { status: 200, body: COMPANIES }
    case '/api/suppliers/45':
      return { status: 200, body: ted(45, 'Uyd Ambalaj Ted') }
    case '/api/analytics/product/11':
      return { status: 200, body: urun(11, 'Uyd Kağıt Bobini') }
    case '/api/analytics/supplier-scorecard':
      return { status: 200, body: [] }
  }
  return undefined
}

function pencere(px: number) {
  Object.defineProperty(window, 'innerWidth', { configurable: true, writable: true, value: px })
  window.dispatchEvent(new Event('resize'))
}
const katmanlar = () => Array.from(document.querySelectorAll<HTMLElement>('.dui-drawer'))
const px = (el: HTMLElement) => Number.parseFloat(el.style.getPropertyValue('--dui-drawer-w'))
const dock = () => screen.queryByRole('region', { name: 'Küçültülen çekmeceler' })

beforeEach(() => {
  localStorage.removeItem(GENISLIK_ANAHTARI)
  localStorage.removeItem(ESKI_GENISLIK_ANAHTARI)
  yonetici.temizle()
  pencere(1920)
})
afterEach(() => {
  localStorage.removeItem(GENISLIK_ANAHTARI)
  localStorage.removeItem(ESKI_GENISLIK_ANAHTARI)
  yonetici.temizle()
  pencere(1024)
})

describe('Tur 37-E: yerleşim — tek ortak genişlik, sıkıştırma yok', () => {
  it('ikinci çekmece açılınca birincinin genişliği AYNI kalır (1920: 560 → 560 + 560)', () => {
    const bir = yanYerlesim(1920, 1, 560)
    const iki = yanYerlesim(1920, 2, 560)
    expect(bir.genislik[0]).toBe(560)
    expect(iki.genislik).toEqual({ 0: 560, 1: 560 })
  })
  // Tur 37-N (karar "yana açılmıyor"): 1440'ta ikinci artık dock'a İNMEZ — ikisi yan yana 560 + 560 (sayfa payı
  // 320); üçüncü açılınca en eski dock'a iner. Eskiler yine SIKIŞMAZ: iki çekmece hep eşit.
  it('1440: ikinci yan yana 560 + 560 (37-N); üçüncü açılınca en eski dock’a, kalanlar sıkışmaz', () => {
    expect(yanYerlesim(1440, 2, 560)).toMatchObject({ kip: 'yan', gorunen: [0, 1], gizli: [], genislikler: [560, 560] })
    expect(yanYerlesim(1440, 3, 560)).toMatchObject({ gorunen: [1, 2], gizli: [0], genislikler: [560, 560] })
  })
  // [pencere] → görünen adet (ortak 560): adet = min(açık, 4, ⌊(pencere − 480) / 560⌋), en az 1; 37-N: 2+ açıkken en az 2
  const ADET: Record<number, number> = { 1280: 2, 1440: 2, 1920: 2, 2000: 2, 2560: 3 }
  for (const [p, adet] of Object.entries(ADET))
    for (let n = 1; n <= 5; n++)
      it(`${p} px × ${n} açık → ${Math.min(n, adet)} görünür, hepsi 560, örtme yok`, () => {
        const y = yanYerlesim(Number(p), n, 560)
        const k = Math.min(n, adet)
        expect(y.gorunen).toHaveLength(k)
        expect(y.genislikler).toEqual(Array.from({ length: k }, () => 560))
        // tek çekmece / ortak değerde sığan: sayfaya 480; 37-N ikilisi: yalnız pencereye sığar
        expect(y.toplam).toBeLessThanOrEqual(Number(p) - (k * 560 > Number(p) - SAYFA_EN_AZ ? 0 : SAYFA_EN_AZ))
        expect(y.gizli).toEqual(Array.from({ length: n - k }, (_, i) => i))
      })
  it('her pencere × açık × ortak değer: görünenlerin HEPSİ aynı genişlikte; toplam ≤ pencere − 480 (37-N ikilisi: ≤ pencere); ≥ 420', () => {
    const hatalar: string[] = []
    for (let p = 900; p <= 3840; p += 8)
      for (let n = 1; n <= 6; n++)
        for (let w = CEKMECE_EN_DAR; w <= 960; w += 20) {
          const y = yanYerlesim(p, n, w)
          const ws = y.gorunen.map((i) => y.genislik[i]!)
          const ad = `${p}/${n}/${w}`
          if (new Set(ws).size !== 1) hatalar.push(`${ad}: farklı genişlik ${ws.join(',')}`)
          const iki37n = n >= 2 && 2 * w > p - SAYFA_EN_AZ
          if (iki37n && (y.gorunen.length !== 2 || ws[0] !== Math.min(w, Math.floor(p / 2)))) hatalar.push(`${ad}: 37-N iki eşit değil ${ws.join(',')}`)
          if (y.toplam > (iki37n ? p : p - SAYFA_EN_AZ)) hatalar.push(`${ad}: sığmıyor`)
          if (ws.some((x) => x < CEKMECE_EN_DAR)) hatalar.push(`${ad}: 420 altı`)
          if (y.gorunen.length > CEKMECE_EN_COK) hatalar.push(`${ad}: 4 üstü`)
          // dock yalnız gerektiğinde: bir fazlası ortak genişlikte sığmıyordu
          if (y.gizli.length > 0 && y.gorunen.length < CEKMECE_EN_COK && (y.gorunen.length + 1) * w <= p - SAYFA_EN_AZ) hatalar.push(`${ad}: sığıyordu ama dock`)
          if (hatalar.length > 10) break
        }
    expect(hatalar).toEqual([])
  })
  it('Genişlet / Daralt ortak değeri değiştirir: 560 ↔ 860 (karşılaştırma için ayrı kural yok)', () => {
    expect(genisMi(560)).toBe(false)
    expect(genisletHedefi(560)).toBe(860)
    expect(genisMi(860)).toBe(true)
    expect(genisletHedefi(860)).toBe(560)
  })
})

describe('Tur 37-E: yönetici — ortak değer, tür başına hatırlama YOK', () => {
  it('varsayılan 560; ayarlanan değer tek sayı olarak saklanır; eski tür anahtarı yok sayılır', () => {
    expect(yonetici.durum().genislik).toBe(CEKMECE_VARSAYILAN)
    yonetici.genislikAyarla(700)
    expect(yonetici.durum().genislik).toBe(700)
    expect(JSON.parse(localStorage.getItem(GENISLIK_ANAHTARI)!)).toBe(700)
    yonetici.genislikAyarla(5000)
    expect(yonetici.durum().genislik).toBe(960)
    localStorage.removeItem(GENISLIK_ANAHTARI)
    localStorage.setItem(ESKI_GENISLIK_ANAHTARI, JSON.stringify({ urun: 860, karsilastir: 960 }))
    yonetici.temizle()
    expect(yonetici.durum().genislik).toBe(560)
    localStorage.setItem(GENISLIK_ANAHTARI, '{bozuk')
    yonetici.temizle()
    expect(yonetici.durum().genislik).toBe(560)
  })
})

describe('Tur 37-E ekranda: tüm türler aynı genişlikte', () => {
  it('1920: ürün + tedarikçi ikisi 560; ortak değer değişince ikisi birlikte değişir', async () => {
    mockServer(handler)
    renderApp('/tedarikciler?cekmece=urun:11&cekmece=tedarikci:45')
    await waitFor(() => expect(katmanlar()).toHaveLength(2))
    expect(katmanlar().map(px)).toEqual([560, 560])
    act(() => yonetici.genislikAyarla(480))
    await waitFor(() => expect(katmanlar().map(px)).toEqual([480, 480]))
  })
  it('1920: karşılaştırma çekmecesi de 560 (eskiden 960; yanındaki 480’e sıkışıyordu), geniş sınıfı yok', async () => {
    mockServer(handler)
    renderApp('/tedarikciler?cekmece=urun:11&cekmece=karsilastir:urun:11,12')
    await waitFor(() => expect(katmanlar()).toHaveLength(2))
    expect(katmanlar().map(px)).toEqual([560, 560])
    expect(document.querySelector('.dui-drawer--wide')).toBeNull()
  })
  // Tur 37-N: 1440'ta ikinci artık dock'a inmez — ikisi yan yana, birincisi daralmaz (560 + 560)
  it('1440: ikinci açılınca birincisi daralmaz — ikisi yan yana 560; Genişlet ortak değeri 860 yapar, ikisi eşit', async () => {
    const user = userEvent.setup()
    pencere(1440)
    mockServer(handler)
    renderApp('/tedarikciler?cekmece=urun:11&cekmece=tedarikci:45')
    await waitFor(() => expect(katmanlar()).toHaveLength(2))
    expect(katmanlar().map(px)).toEqual([560, 560])
    expect(dock()).toBeNull()
    await user.click(within(katmanlar().at(-1)!).getByRole('button', { name: 'Genişlet' }))
    expect(yonetici.durum().genislik).toBe(860)
    // 1440: 2 × 860 sığmaz → ikisi birlikte eşit daralır (720 + 720)
    await waitFor(() => expect(katmanlar().map(px)).toEqual([720, 720]))
    act(() => pencere(1920))
    // 1920: 2 × 860 = 1720 sığar → ikisi 860
    await waitFor(() => expect(katmanlar().map(px)).toEqual([860, 860]))
  })
})
