/**
 * Tur 19A1 — Risk, Süreç ve uyum, Performans, Mali İşler ekranlarına Excel dışa aktarma (karar: "her ekranda görünen
 * tablo, ekrandaki sütunlarla iner"). Uydurma veri; ağ sahte.
 * - Düğme (DisaAktarDugmesi) ekranda var, adresi ekranın süzgecini (yıl) ve Risk'te AÇIK sekmeyi taşır.
 * - `e` kısayolu aynı adresi indirir (useDisaAktar); Risk › Kilitli sekmesinde tablo yok → düğme ve `e` yok.
 * - Performans: karne kapsamı (≥N kalem / Tümü) Excel adresine geçer.
 * - Tur 48-H (KAPI karar 4): düğme sayfa başlığında değil tablonun çatısında → çatı çizilsin diye ana tabloların ucu
 *   en az boş gövdeyle yanıt verir (Mali İşler'de Döviz payı satırı şart: satırsızken tablo değil "harcama yok" kartı).
 */
import { act, fireEvent, screen, waitFor } from '@testing-library/react'
import { focusManager } from '@tanstack/react-query'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { indirmeBildiriminiKapat } from '../components/indirme'
import { ADMIN, COMPANIES, menudenAl, mockServer, renderApp, type Handler } from './harness'

const handler: Handler = (url) => {
  if (url.pathname === '/api/auth/me') return { status: 200, body: ADMIN }
  if (url.pathname === '/api/analytics/companies') return { status: 200, body: COMPANIES }
  if (url.pathname.startsWith('/api/export/')) return { status: 200, body: {} }
  if (url.pathname === '/api/analytics/risk' || url.pathname === '/api/analytics/uyum') return { status: 200, body: {} }
  if (url.pathname === '/api/analytics/supplier-scorecard') return { status: 200, body: [] }
  if (url.pathname === '/api/analiz/nakit') return { status: 200, body: { doviz: { satirlar: [{ currency: 'TL', tutar: 1, tutar_try: 1, pay_pct: 100, kur_yok: 0 }] } } }
  return undefined
}

// Risk listesi DOLU (gecikmiş + tek kaynak birer satır): boş sekmede Excel ve `e` kilitli (Tur 61-E3) — indirme vakaları dolu veriyle
const RISK_DOLU = {
  old_pending_orders: [{ order_id: 1, order_no: 'UYD-S-1', supplier_id: 1, supplier_name: 'Uydurma Ted', approval_date: '2025-01-10', age_days: 90, total_spend: 100 }],
  single_source_products: [{ product_id: 1, product_name: 'Uydurma Ürün', supplier_id: 1, supplier_name: 'Uydurma Ted', total_spend: 100 }],
}
const doluHandler: Handler = (url) => (url.pathname === '/api/analytics/risk' ? { status: 200, body: RISK_DOLU } : handler(url, {}))

const exportCagrilari = (calls: { path: string; search: string }[]) => calls.filter((c) => c.path.startsWith('/api/export/'))

beforeEach(() => {
  Object.assign(URL, { createObjectURL: () => 'blob:sahte', revokeObjectURL: () => undefined })
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)
})
afterEach(() => {
  act(() => indirmeBildiriminiKapat())
  vi.restoreAllMocks()
})

async function dugme(testId: string) {
  return waitFor(() => menudenAl(testId))
}

describe('Risk', () => {
  it('düğme açık sekmenin tablosunu ekrandaki süzgeçle indirir; `e` aynı adresi', async () => {
    const { calls } = mockServer(doluHandler)
    renderApp('/risk?tur=gecikmis&yil=2025')
    const btn = await dugme('risk-excel')
    // Mesaj 40 (Tur 52 P1): Excel eylem çubuğunda, adı hep "Excel"
    expect(btn).toHaveAccessibleName('Excel indir')
    expect(btn.getAttribute('data-url')).toBe('/api/export/risk.xlsx?year=2025&sekme=gecikmis')
    fireEvent.keyDown(document.body, { key: 'e' })
    await waitFor(() => expect(exportCagrilari(calls)).toHaveLength(1))
    expect(exportCagrilari(calls)[0]).toMatchObject({ path: '/api/export/risk.xlsx', search: '?year=2025&sekme=gecikmis' })
  })

  it('varsayılan sekme "tek" adrese yazılır; Ctrl+e kısayol değildir', async () => {
    const { calls } = mockServer(handler)
    renderApp('/risk')
    expect((await dugme('risk-excel')).getAttribute('data-url')).toBe('/api/export/risk.xlsx?sekme=tek')
    fireEvent.keyDown(document.body, { key: 'e', ctrlKey: true })
    await new Promise((r) => setTimeout(r, 30))
    expect(exportCagrilari(calls)).toHaveLength(0)
  })

  it('Tur 61-E3: sekmenin tablosu boşken düğme "İndirilecek satır yok" kilitli ve `e` de aynı kilide uyar (boş dosya inmez)', async () => {
    const { calls } = mockServer(handler)
    renderApp('/risk?tur=gecikmis&yil=2025')
    const btn = await waitFor(() => {
      const b = menudenAl('risk-excel')
      expect(b).toHaveAttribute('data-kilitli', 'true')
      return b
    })
    expect(btn.getAttribute('title')).toBe('Excel indir kilitli: İndirilecek satır yok')
    fireEvent.keyDown(document.body, { key: 'e' })
    await new Promise((r) => setTimeout(r, 30))
    expect(exportCagrilari(calls)).toHaveLength(0)
  })

  it('Tur 61-H: yeniden çekme hata verince kilit eski (boş) veriden karar vermez — "İndirilecek satır yok" kalkar', async () => {
    let bozuk = false
    mockServer((url, init) => (bozuk && url.pathname === '/api/analytics/risk' ? { status: 500, body: { detail: 'sahte' } } : handler(url, init)))
    renderApp('/risk?tur=gecikmis&yil=2025')
    await waitFor(() => expect(menudenAl('risk-excel')).toHaveAttribute('data-kilitli', 'true')) // boş veri: kilitli
    // veri bayatladı (staleTime 30 sn) → pencere odağında yeniden çekilir; sunucu hata verir, eski (boş) veri önbellekte kalır
    const simdi = Date.now()
    vi.spyOn(Date, 'now').mockReturnValue(simdi + 60_000)
    bozuk = true
    act(() => {
      focusManager.setFocused(false)
      focusManager.setFocused(true)
    })
    await screen.findByText('Risk verisi alınamadı')
    act(() => focusManager.setFocused(undefined))
    expect(menudenAl('risk-excel')).not.toHaveAttribute('data-kilitli', 'true')
  })

  it('Kilitli sekmesinde tablo yok: düğme kilitli + neden (Mesaj 40: gizlenmez), `e` hiçbir şey indirmez', async () => {
    const { calls } = mockServer(handler)
    renderApp('/risk?tur=kilitli')
    await waitFor(() => expect(screen.getByRole('tab', { name: /Kilitli/ })).toHaveAttribute('aria-selected', 'true'))
    const btn = await dugme('risk-excel')
    expect(btn).toHaveAttribute('data-kilitli', 'true')
    expect(btn.getAttribute('title')).toBe('Excel indir kilitli: Kilitli türlerde tablo yok')
    fireEvent.click(btn)
    fireEvent.keyDown(document.body, { key: 'e' })
    await new Promise((r) => setTimeout(r, 30))
    expect(exportCagrilari(calls)).toHaveLength(0)
  })
})

describe('Pano ekranları (Süreç ve uyum · Mali İşler · Performans)', () => {
  it.each([
    ['/analizler/surec-uyum?yil=2025', 'uyum-excel', '/api/export/uyum.xlsx?year=2025'],
    ['/analizler/nakit-vade?yil=2025', 'mali-isler-excel', '/api/export/mali-isler.xlsx?year=2025'],
    ['/analizler/performans?yil=2025', 'performans-excel', '/api/export/performans.xlsx?year=2025&min_kalem=10'],
  ])('%s: düğme var, adres ekranın süzgecini taşır, `e` indirir', async (yol, testId, adres) => {
    const { calls } = mockServer(handler)
    renderApp(yol)
    const btn = await dugme(testId)
    // Mesaj 40 (Tur 52b): pano Excel'i eylem çubuğunda, adı hep "Excel"
    expect(btn).toHaveAccessibleName('Excel indir')
    expect(btn.getAttribute('data-url')).toBe(adres)
    fireEvent.keyDown(document.body, { key: 'e' })
    await waitFor(() => expect(exportCagrilari(calls)).toHaveLength(1))
    const c = exportCagrilari(calls)[0]
    expect(`${c?.path}${c?.search}`).toBe(adres)
  })

  it('Performans: karne kapsamı "Tümü" seçilince Excel de tümünü ister', async () => {
    mockServer((url) => {
      if (url.pathname === '/api/analytics/supplier-scorecard') return { status: 200, body: [] }
      if (url.pathname === '/api/capabilities') return { status: 200, body: { analyses: [{ key: 'otif', status: 'acik', requires: [] }], summary: {}, fields: [], breakdown_dims: [], basis: {} } }
      return handler(url, {})
    })
    renderApp('/analizler/performans')
    const btn = await dugme('performans-excel')
    expect(btn.getAttribute('data-url')).toBe('/api/export/performans.xlsx?min_kalem=10')
    fireEvent.click(await waitFor(() => screen.getByRole('radio', { name: /Tümü/ })))
    await waitFor(() => expect(menudenAl('performans-excel').getAttribute('data-url')).toBe('/api/export/performans.xlsx'))
  })
})

// Mesaj 40 (Tur 52b, KAPI kararı — Tur 48-H "çatıda" kararını ezer): pano Excel'i eylem çubuğunda, tablo çatısında
// DEĞİL; tek dosyada çok tablo veren sayfada ipucu. Tablo çizilse de çizilmese de yeri aynı (yedek kuralı gereksiz).
const catidaMi = (btn: HTMLElement) => btn.closest('[role="group"][aria-label="Tablo araçları"]') !== null
// KAPI Tur 56: Excel sayfanın TEK "⋯" menüsünün ilk öğesi (pano: kabuğun üst çubuk menüsü)
const cubukta = (btn: HTMLElement) => {
  const m = btn.closest('[role="menu"]')
  return !!m && m.querySelector('[role="menuitem"]') === btn
}
const yerlesti = () => new Promise((r) => setTimeout(r, 60))
describe('Mesaj 40 — pano Excel eylem çubuğunda, tablo çatısında değil', () => {
  it.each(([
    ['/analizler/surec-uyum?yil=2025', 'uyum-excel', 'Tüm tablolar tek dosyada'],
    ['/analizler/nakit-vade?yil=2025', 'mali-isler-excel', 'Tüm tablolar tek dosyada'],
    ['/analizler/performans?yil=2025', 'performans-excel', 'Tüm tablolar tek dosyada'],
  ] as const))('%s: eylem çubuğunda, çatıda değil', async (yol, testId, ipucu) => {
    mockServer(handler)
    renderApp(yol)
    const btn = await dugme(testId)
    await yerlesti()
    expect(screen.getAllByTestId(testId)).toHaveLength(1)
    expect(cubukta(menudenAl(testId))).toBe(true)
    expect(catidaMi(menudenAl(testId))).toBe(false)
    expect(btn.getAttribute('title')).toBe(ipucu)
  })
})

// Tur 48-H KAPI kararı (Mesaj 40 ile): (1) ana tablo çizilmezse Excel kaybolmaz (eylem çubuğunda); (2) "tüm tablolar tek
// dosyada" olan sayfada ana tablo boş diye Excel kilitlenmez; kilit yalnız tek tablolu dışa aktarımda (Risk sekmesi)
describe('Tur 48-H — Excel kaybolmaz, yanlış pasif olmaz', () => {
  it('Mali İşler: döviz satırı yokken (tablo çizilmez) Excel eylem çubuğunda, açık', async () => {
    mockServer((url) => (url.pathname === '/api/analiz/nakit' ? { status: 200, body: { doviz: { satirlar: [] } } } : handler(url, {})))
    renderApp('/analizler/nakit-vade?yil=2025')
    await waitFor(() => expect(screen.getAllByText('Bu seçimde harcama yok').length).toBeGreaterThan(0))
    const btn = await dugme('mali-isler-excel')
    expect(screen.getAllByTestId('mali-isler-excel')).toHaveLength(1)
    expect(catidaMi(btn)).toBe(false)
    expect(cubukta(btn)).toBe(true)
    expect(btn).not.toHaveAttribute('data-kilitli')
    expect(btn.getAttribute('data-url')).toBe('/api/export/mali-isler.xlsx?year=2025')
  })

  it('Risk: liste alınamazsa (tablo yok) Excel sayfa eylemlerinde yedek', async () => {
    mockServer((url) => (url.pathname === '/api/analytics/risk' ? { status: 500, body: { detail: 'x' } } : handler(url, {})))
    renderApp('/risk?tur=gecikmis&yil=2025')
    await screen.findByText('Risk verisi alınamadı')
    const btn = await dugme('risk-excel')
    expect(screen.getAllByTestId('risk-excel')).toHaveLength(1)
    expect(catidaMi(btn)).toBe(false)
    expect(btn.getAttribute('data-url')).toBe('/api/export/risk.xlsx?year=2025&sekme=gecikmis')
  })

  it.each([
    ['/analizler/performans?yil=2025', 'performans-excel'],
    ['/analizler/surec-uyum?yil=2025', 'uyum-excel'],
  ])('%s: ana tablo boş ama dosya tüm tabloları verir → Excel eylem çubuğunda ve AÇIK', async (yol, testId) => {
    mockServer(handler)
    renderApp(yol)
    const btn = await dugme(testId)
    await yerlesti()
    expect(cubukta(btn)).toBe(true)
    expect(btn).not.toHaveAttribute('data-kilitli')
    expect(document.querySelector('[data-testid="cati-excel-pasif"]')).toBeNull()
  })

  it('Risk sekmesi tek tablo: tablo boşken Excel eylem çubuğunda KİLİTLİ + neden (Mesaj 40)', async () => {
    mockServer(handler)
    renderApp('/risk?tur=gecikmis&yil=2025')
    const btn = await waitFor(() => {
      const b = menudenAl('risk-excel')
      expect(b).toHaveAttribute('data-kilitli', 'true')
      return b
    })
    expect(catidaMi(btn)).toBe(false)
    expect(btn.closest('[role="menu"]'), 'Tur 56: Excel sayfanın "⋯" menüsünde').not.toBeNull()
    expect(btn.getAttribute('title')).toBe('Excel indir kilitli: İndirilecek satır yok')
  })
})
