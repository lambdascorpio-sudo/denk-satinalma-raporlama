/**
 * Tur 19A2 — Harcama (Analiz), Fiyat, Tedarikçi portföyü, Keşfet ekranlarına Excel dışa aktarma (19A1 ile aynı kural:
 * "her ekranda görünen tablo, ekrandaki sütunlarla iner"). Uydurma veri; ağ sahte.
 * - Düğme (DisaAktarDugmesi) ekranda var; adres ekranın süzgecini (yıl) ve ekrandaki görünüm seçimini taşır
 *   (Harcama: ABC eşiği · Fiyat: açık anomali listesi · Keşfet: boyut/ölçü/ikinci boyut). `e` aynı adresi indirir.
 * - Keşfet: serbest kırılım kilitliyken tablo yok → düğme ve `e` yok.
 * - Tur 48-H (KAPI karar 4): Harcama/Fiyat/Keşfet'te düğme sayfa başlığında değil ana tablonun çatısında → çatı çizilsin
 *   diye ana tablonun ucu en az bir satırla yanıt verir (satırsız Pareto/Kardeş/kırılım tablo değil bilgi kartı çizer).
 *   Portföy'de çatılı tablo yok: düğme başlıkta kalır.
 */
import { act, fireEvent, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { indirmeBildiriminiKapat } from '../components/indirme'
import { ADMIN, COMPANIES, menudenAl, mockServer, renderApp, type Handler } from './harness'

const asciiJson = (v: unknown) => JSON.stringify(v).replace(/[^\x20-\x7e]/g, (c) => '\\u' + c.charCodeAt(0).toString(16).padStart(4, '0'))
const PARETO_BASIS = { spend_total: 100, product_groups: 1, returned: 1, truncated_groups: 0, unknown_product_items: 0 }
const KARDES = { anahtar: 1, satirlar: [{ product_id: 1, product_name: 'Uyd Ürün', currency: 'TL', pahali_firma: 'Uyd İki', ucuz_firma: 'Uyd Bir', fark_pct: 10 }] }

const handler: Handler = (url) => {
  if (url.pathname === '/api/auth/me') return { status: 200, body: ADMIN }
  if (url.pathname === '/api/analytics/companies') return { status: 200, body: COMPANIES }
  if (url.pathname.startsWith('/api/export/')) return { status: 200, body: {} }
  if (url.pathname === '/api/analytics/pareto')
    return { status: 200, body: [{ product_id: 1, product_name: 'Uyd Ürün', total_spend: 100, supplier_count: 2 }], headers: { 'x-basis': asciiJson(PARETO_BASIS) } }
  if (url.pathname === '/api/analiz/fiyat') return { status: 200, body: { kardes: KARDES } }
  if (url.pathname === '/api/analytics/breakdown') return { status: 200, body: { rows: [{ key: 1, kind: 'deger', label: 'Uyd A.Ş.', value: 1, n: 1 }], basis: {} } }
  return undefined
}

const exportCagrilari = (calls: { path: string; search: string }[]) => calls.filter((c) => c.path.startsWith('/api/export/'))
const adres = (testId: string) => menudenAl(testId).getAttribute('data-url')

beforeEach(() => {
  Object.assign(URL, { createObjectURL: () => 'blob:sahte', revokeObjectURL: () => undefined })
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)
})
afterEach(() => {
  act(() => indirmeBildiriminiKapat())
  vi.restoreAllMocks()
})

describe('Pano ekranları: düğme + `e`', () => {
  it.each([
    ['/analizler/harcama?yil=2025', 'harcama-excel', '/api/export/harcama.xlsx?year=2025&esik=80%2F95'],
    ['/analizler/fiyat?yil=2025', 'fiyat-excel', '/api/export/fiyat.xlsx?year=2025'],
    ['/analizler/tedarikci-portfoyu?yil=2025', 'portfoy-excel', '/api/export/portfoy.xlsx?year=2025'],
    ['/analizler/kesfet?yil=2025&boyut=tedarikci&olcu=siparis_sayisi', 'kesfet-excel', '/api/export/kesfet.xlsx?year=2025&dim=tedarikci&measure=siparis_sayisi'],
  ])('%s: düğme var, adres ekranın süzgecini taşır, `e` indirir', async (yol, testId, beklenen) => {
    const { calls } = mockServer(handler)
    renderApp(yol)
    const btn = await waitFor(() => menudenAl(testId))
    // Mesaj 40 (Tur 52b): pano Excel'i eylem çubuğunda, adı hep "Excel"
    expect(btn).toHaveAccessibleName('Excel indir')
    expect(btn.getAttribute('data-url')).toBe(beklenen)
    fireEvent.keyDown(document.body, { key: 'e' })
    await waitFor(() => expect(exportCagrilari(calls)).toHaveLength(1))
    const c = exportCagrilari(calls)[0]
    expect(`${c?.path}${c?.search}`).toBe(beklenen)
  })
})

describe('Görünüm seçimi Excel adresine geçer', () => {
  it('Harcama: ABC eşiği 70/90 seçilince Excel de 70/90 ister', async () => {
    mockServer(handler)
    renderApp('/analizler/harcama')
    await waitFor(() => expect(adres('harcama-excel')).toBe('/api/export/harcama.xlsx?esik=80%2F95'))
    fireEvent.click(await waitFor(() => screen.getByRole('radio', { name: /70 \/ 90/ })))
    await waitFor(() => expect(adres('harcama-excel')).toBe('/api/export/harcama.xlsx?esik=70%2F90'))
  })

  it('Fiyat: Anomaliler kartında açılan liste Excel adresine yazılır, kapanınca düşer', async () => {
    const fiyat = { kardes: KARDES, suphe: { kalem: 1, tutar_try: 10, liste: [{ item_id: 1, order_id: 1, product_name: 'Uyd Parça', company: 'Uyd Firma', unit_price: 50, currency: 'TL', medyan: 4, oran: 12.5 }] } }
    mockServer((url) => (url.pathname === '/api/analiz/fiyat' ? { status: 200, body: fiyat } : handler(url, {})))
    renderApp('/analizler/fiyat')
    await waitFor(() => expect(adres('fiyat-excel')).toBe('/api/export/fiyat.xlsx'))
    fireEvent.click(await waitFor(() => screen.getByRole('button', { name: '1 kalemi listele' })))
    await waitFor(() => expect(adres('fiyat-excel')).toBe('/api/export/fiyat.xlsx?liste=suphe'))
    fireEvent.click(screen.getByRole('button', { name: '1 kalemi listele' }))
    await waitFor(() => expect(adres('fiyat-excel')).toBe('/api/export/fiyat.xlsx'))
  })

  it('Keşfet: ikinci boyut adrese dim2 olarak geçer', async () => {
    mockServer(handler)
    renderApp('/analizler/kesfet?boyut=firma&olcu=otif&boyut2=tedarikci')
    await waitFor(() => expect(adres('kesfet-excel')).toBe('/api/export/kesfet.xlsx?dim=firma&measure=otif&dim2=tedarikci'))
  })

  it('Keşfet: serbest kırılım kilitliyken düğme KİLİTLİ + neden (Mesaj 40: gizlenmez), `e` hiçbir şey indirmez', async () => {
    const caps = { analyses: [{ key: 'serbest_kirilim', status: 'kapali', requires: [{ field: 'x', label: 'Uydurma', status: 'kapali' }] }], summary: {}, fields: [], breakdown_dims: [], basis: {} }
    const { calls } = mockServer((url) => (url.pathname === '/api/capabilities' ? { status: 200, body: caps } : handler(url, {})))
    renderApp('/analizler/kesfet')
    await waitFor(() => expect(screen.getByText(/Serbest kırılım yapılamaz/)).toBeInTheDocument())
    const btn = await waitFor(() => menudenAl('kesfet-excel'))
    expect(btn).toHaveAttribute('data-kilitli', 'true')
    expect(btn.getAttribute('title')).toBe('Excel indir kilitli: Serbest kırılım yapılamaz — gereken alan yok')
    fireEvent.click(btn)
    fireEvent.keyDown(document.body, { key: 'e' })
    await new Promise((r) => setTimeout(r, 30))
    expect(exportCagrilari(calls)).toHaveLength(0)
  })
})

// Mesaj 40 (Tur 52b, KAPI kararı — Tur 48-H "çatıda" kararını ezer): pano Excel'i eylem çubuğunda, tablo çatısında
// DEĞİL; tek dosyada çok tablo veren sayfada ipucu. Tablo çizilse de çizilmese de yeri aynı.
const catidaMi = (btn: HTMLElement) => btn.closest('[role="group"][aria-label="Tablo araçları"]') !== null
// KAPI Tur 56: Excel sayfanın TEK "⋯" menüsünün ilk öğesi (pano: kabuğun üst çubuk menüsü)
const cubukta = (btn: HTMLElement) => {
  const m = btn.closest('[role="menu"]')
  return !!m && m.querySelector('[role="menuitem"]') === btn
}
const yerlesti = () => new Promise((r) => setTimeout(r, 60))
describe('Mesaj 40 — pano Excel eylem çubuğunda, tablo çatısında değil', () => {
  it.each(([
    ['/analizler/harcama?yil=2025', 'harcama-excel', 'Tüm tablolar tek dosyada'],
    ['/analizler/fiyat?yil=2025', 'fiyat-excel', 'Tüm tablolar tek dosyada'],
    ['/analizler/tedarikci-portfoyu?yil=2025', 'portfoy-excel', 'Tüm tablolar tek dosyada'],
  ] as const))('%s: eylem çubuğunda, çatıda değil', async (yol, testId, ipucu) => {
    mockServer(handler)
    renderApp(yol)
    const btn = await waitFor(() => menudenAl(testId))
    await yerlesti()
    expect(screen.getAllByTestId(testId)).toHaveLength(1)
    expect(cubukta(menudenAl(testId))).toBe(true)
    expect(catidaMi(menudenAl(testId))).toBe(false)
    expect(btn.getAttribute('title')).toBe(ipucu)
  })
})

// Tur 48-H KAPI kararı (Mesaj 40 ile): ana tablo çizilmezse Excel kaybolmaz; "tüm tablolar tek dosyada" sayfada ana tablo
// boş diye kilitlenmez; kilit yalnız tek tablolu dışa aktarımda (Keşfet)
describe('Tur 48-H — Excel kaybolmaz, yanlış pasif olmaz', () => {
  it('Harcama: Pareto boşken (tablo çizilmez) Excel eylem çubuğunda, açık', async () => {
    mockServer((url) => (url.pathname === '/api/analytics/pareto' ? { status: 200, body: [] } : handler(url, {})))
    renderApp('/analizler/harcama?yil=2025')
    await screen.findByText('Bu seçimde ürün harcaması yok')
    const btn = await waitFor(() => menudenAl('harcama-excel'))
    expect(screen.getAllByTestId('harcama-excel')).toHaveLength(1)
    expect(cubukta(btn)).toBe(true)
    expect(btn).not.toHaveAttribute('data-kilitli')
  })

  it('Fiyat: kardeş tablo yok → Excel eylem çubuğunda; anomali listesi açılınca adres listeyi taşır, yer değişmez', async () => {
    const fiyat = { suphe: { kalem: 1, tutar_try: 10, liste: [{ item_id: 1, order_id: 1, product_name: 'Uyd Parça', company: 'Uyd Firma', unit_price: 50, currency: 'TL', medyan: 4, oran: 12.5 }] } }
    mockServer((url) => (url.pathname === '/api/analiz/fiyat' ? { status: 200, body: fiyat } : handler(url, {})))
    renderApp('/analizler/fiyat')
    await screen.findByText('Karşılaştırılacak kardeş alım yok')
    expect(cubukta(menudenAl('fiyat-excel'))).toBe(true)
    fireEvent.click(await waitFor(() => screen.getByRole('button', { name: '1 kalemi listele' })))
    await waitFor(() => expect(adres('fiyat-excel')).toBe('/api/export/fiyat.xlsx?liste=suphe'))
    expect(cubukta(menudenAl('fiyat-excel'))).toBe(true)
    expect(screen.getAllByTestId('fiyat-excel')).toHaveLength(1)
  })

  it('Keşfet tek tablo: kırılım boşken Excel eylem çubuğunda KİLİTLİ + neden', async () => {
    mockServer((url) => (url.pathname === '/api/analytics/breakdown' ? { status: 200, body: { rows: [], basis: {} } } : handler(url, {})))
    renderApp('/analizler/kesfet?yil=2025&boyut=tedarikci&olcu=siparis_sayisi')
    const btn = await waitFor(() => {
      const b = menudenAl('kesfet-excel')
      expect(b).toHaveAttribute('data-kilitli', 'true')
      return b
    })
    expect(cubukta(btn)).toBe(true)
    expect(btn.getAttribute('title')).toBe('Excel indir kilitli: İndirilecek satır yok')
  })
})
