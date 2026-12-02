import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { act, screen, waitFor, within } from '@testing-library/react'
import { ADMIN, COMPANIES, KPIS, mockServer, renderApp, type Handler } from './harness'
import { CEKMECE_EN_DAR, ESKI_GENISLIK_ANAHTARI, GENISLIK_ANAHTARI, yanYerlesim, yonetici } from '../drawer/cekmeceYoneticisi'

/**
 * Tur 37-N — orta genişlikli ekranda da iki çekmece YAN YANA (karar 2026-10-03: "bu cihazda çekmeceler üst üste
 * açılıyor, yana açılmıyor"; cihaz ≈1333 CSS px). 37-E ile birlikte: iki çekmece hep EŞİT genişlikte. Ortak değer
 * sığıyorsa o; sığmıyorsa önce sayfa payı küçülür (0'a kadar), o da yetmezse ikisi birlikte eşit daralır (≥ 420).
 * 2 × 420 bile sığmıyorsa tek çekmece (eski davranış). 3. çekmece en eski dock'a. Fixture UYDURMA.
 */

const ORTA = [1280, 1333, 1366, 1440, 1536, 1920]

describe('Tur 37-N: yerleşim — iki çekmece yan yana, eşit', () => {
  for (const p of ORTA) {
    it(`${p}: 2 açık → ikisi yan yana, 560 + 560, pencereye sığar (örtüşme 0)`, () => {
      const y = yanYerlesim(p, 2, 560)
      expect(y).toMatchObject({ kip: 'yan', adet: 2, gorunen: [0, 1], gizli: [], genislik: { 0: 560, 1: 560 }, toplam: 1120 })
      expect(y.toplam).toBeLessThanOrEqual(p)
    })
    it(`${p}: 3. açılınca en eski dock'a; görünen iki çekmece yine 560 + 560`, () => {
      expect(yanYerlesim(p, 3, 560)).toMatchObject({ kip: 'yan', gorunen: [1, 2], gizli: [0], genislikler: [560, 560] })
    })
  }
  it('800: 2 × 420 sığmaz → tek çekmece (eski davranış)', () => {
    expect(yanYerlesim(800, 2, 560)).toMatchObject({ adet: 1, gorunen: [1], gizli: [0] })
    expect(yanYerlesim(839, 2, 560)).toMatchObject({ adet: 1, gorunen: [1], gizli: [0] })
  })
  it('sayfa payı da yetmezse ikisi BİRLİKTE eşit daralır, alt sınır 420', () => {
    expect(yanYerlesim(1100, 2, 560)).toMatchObject({ kip: 'yan', genislikler: [550, 550], toplam: 1100 })
    expect(yanYerlesim(1000, 2, 560)).toMatchObject({ kip: 'yan', genislikler: [500, 500] })
    expect(yanYerlesim(840, 2, 560)).toMatchObject({ kip: 'yan', genislikler: [420, 420], toplam: 840 })
    expect(yanYerlesim(1001, 2, 560).genislikler).toEqual([500, 500]) // tek sayı: eşitlik bozulmaz, taşma yok
  })
  it('kullanıcının ortak değeri (Genişlet 860) de aynı kuralla: 1440 → 720 + 720, 1920 → 860 + 860', () => {
    expect(yanYerlesim(1440, 2, 860)).toMatchObject({ gorunen: [0, 1], genislikler: [720, 720] })
    expect(yanYerlesim(1920, 2, 860)).toMatchObject({ gorunen: [0, 1], genislikler: [860, 860], toplam: 1720 })
    expect(yanYerlesim(1333, 2, 480)).toMatchObject({ genislikler: [480, 480] })
  })
  it('pencere büyüyünce ortak değere geri döner (genişlik yalnız pencere + ortak değerin işlevi)', () => {
    expect(yanYerlesim(1000, 2, 560).genislikler).toEqual([500, 500])
    expect(yanYerlesim(1333, 2, 560).genislikler).toEqual([560, 560])
  })
  it('her pencere × ortak değer: 2 açıkken görünenler hep eşit, toplam ≤ pencere, her biri ≥ 420', () => {
    for (let p = 840; p <= 2600; p += 7)
      for (const w of [420, 480, 560, 700, 860, 960]) {
        const y = yanYerlesim(p, 2, w)
        expect(y.adet, `${p}/${w}`).toBe(2)
        expect(new Set(y.genislikler).size, `${p}/${w}`).toBe(1)
        expect(y.toplam, `${p}/${w}`).toBeLessThanOrEqual(p)
        expect(y.genislikler[0]!, `${p}/${w}`).toBeGreaterThanOrEqual(CEKMECE_EN_DAR)
        expect(y.genislikler[0]!, `${p}/${w}`).toBeLessThanOrEqual(w)
      }
  })
  it('tek çekmece değişmez (37-E): 1333 → 560, sayfaya 480+ kalır', () => {
    expect(yanYerlesim(1333, 1, 560)).toMatchObject({ kip: 'yan', gorunen: [0], genislikler: [560] })
  })
})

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
    case '/api/analytics/product/12':
      return { status: 200, body: urun(12, 'Uyd Folyo') }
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
  pencere(1333)
})
afterEach(() => {
  localStorage.removeItem(GENISLIK_ANAHTARI)
  localStorage.removeItem(ESKI_GENISLIK_ANAHTARI)
  yonetici.temizle()
  pencere(1024)
})

describe('Tur 37-N ekranda (1333)', () => {
  it('ürün + tedarikçi yan yana, ikisi 560; pencere 1000 → ikisi 500; geri 1333 → 560; 800 → tek', async () => {
    mockServer(handler)
    renderApp('/tedarikciler?cekmece=urun:11&cekmece=tedarikci:45')
    await waitFor(() => expect(katmanlar()).toHaveLength(2))
    expect(katmanlar().map(px)).toEqual([560, 560])
    expect(dock()).toBeNull()
    act(() => pencere(1000))
    await waitFor(() => expect(katmanlar().map(px)).toEqual([500, 500]))
    act(() => pencere(1333))
    await waitFor(() => expect(katmanlar().map(px)).toEqual([560, 560]))
    act(() => pencere(800))
    await waitFor(() => expect(katmanlar()).toHaveLength(1))
    expect(within(dock()!).getByRole('button', { name: /^(Uyd Kağıt Bobini|Ürün #11)$/ })).toBeInTheDocument()
  })
  // Tur 37-P: üçüncü giriş dock'a İNMEZ — kök (ürün 11) + ikinci yuva (son giriş, ürün 12); tedarikçi yuvanın geçmişi
  it('üç girişli adres: kök + ikinci yuva 560 + 560, geçmiş dock’a inmez', async () => {
    mockServer(handler)
    renderApp('/tedarikciler?cekmece=urun:11&cekmece=tedarikci:45&cekmece=urun:12')
    await waitFor(() => expect(katmanlar()).toHaveLength(2))
    expect(katmanlar().map(px)).toEqual([560, 560])
    await waitFor(() => expect(katmanlar()[0]).toHaveTextContent('Uyd Kağıt Bobini'))
    expect(katmanlar()[1]).toHaveTextContent('Uyd Folyo')
    expect(dock()).toBeNull()
  })
})
