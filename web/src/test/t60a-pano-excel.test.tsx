/**
 * Tur 60-A — eksik pano Excel'leri: Nakliye · Veri kapsamı · Yönetici Göstergeleri eylem çubuğunda "Excel" (her kart ayrı
 * sayfa; adres ekranın süzgecini taşır, `e` indirir); telefonda Özet ve Harcama (Paranın yolu) ekranlarında da Excel.
 * Yönetici Göstergeleri düğmesi t37j-yonetici.test.tsx'te (o ekranın sahte sunucusuyla). Uydurma veri; ağ sahte. Yetki sunucuda (ESLEME: ekran + export.excel) — burada düğme ve adres sınanır.
 */
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { indirmeBildiriminiKapat } from '../components/indirme'
import { ADMIN, COMPANIES, menudenAl, mockServer, renderApp, type Handler } from './harness'

const handler: Handler = (url) => {
  if (url.pathname === '/api/auth/me') return { status: 200, body: ADMIN }
  if (url.pathname === '/api/analytics/companies') return { status: 200, body: COMPANIES }
  if (url.pathname.startsWith('/api/export/')) return { status: 200, body: {} }
  if (url.pathname === '/api/capabilities') return { status: 200, body: { analyses: [], summary: {}, fields: [], breakdown_dims: [], basis: {} } }
  return undefined
}

/** "⋯" menüsünden al — menü açma DOM'u değiştirir; `waitFor` içinde çağrılırsa gözlemci döngüsüne girer. Önce sayfa
 *  çerçevesinin "⋯" tetiği çizilsin (değiştirmeyen bekleyiş), sonra bir kez al. */
async function menudenBekle(testId: string): Promise<HTMLElement> {
  await waitFor(() => expect(document.querySelector('.dui-vmenu__trigger')).not.toBeNull())
  return menudenAl(testId)
}

const exportCagrilari = (calls: { path: string; search: string }[]) => calls.filter((c) => c.path.startsWith('/api/export/'))

/** Telefon (≤767 px) genişliği — m3-mobil ile aynı taklit. */
function telefon() {
  const eslesen = ['(max-width: 767px)', '(max-width: 1023px)', '(max-width: 1279px)']
  vi.stubGlobal('matchMedia', (q: string) => ({ matches: eslesen.includes(q), media: q, addEventListener: () => {}, removeEventListener: () => {} }))
}

beforeEach(() => {
  Object.assign(URL, { createObjectURL: () => 'blob:sahte', revokeObjectURL: () => undefined })
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)
})
afterEach(() => {
  act(() => indirmeBildiriminiKapat())
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('Tur 60-A — pano Excel eylem çubuğunda', () => {
  it.each([
    ['/analizler/nakliye?yil=2025', 'nakliye-excel', '/api/export/nakliye.xlsx?year=2025'],
    ['/analizler/veri-kapsami?yil=2025', 'kapsam-excel', '/api/export/veri-kapsami.xlsx?year=2025'],
  ])('%s: "Excel" var, adres süzgeci taşır, `e` indirir', async (yol, testId, beklenen) => {
    const { calls } = mockServer(handler)
    renderApp(yol)
    const btn = await menudenBekle(testId)
    expect(btn).toHaveAccessibleName('Excel indir')
    expect(btn.getAttribute('data-url')).toBe(beklenen)
    fireEvent.keyDown(document.body, { key: 'e' })
    await waitFor(() => expect(exportCagrilari(calls)).toHaveLength(1))
    const c = exportCagrilari(calls)[0]
    expect(`${c?.path}${c?.search}`).toBe(beklenen)
  })

  it('Veri kapsamı: izleyicide de Excel var (İçeri aktar yalnız yönetici)', async () => {
    const izleyici = { ...ADMIN, role: 'viewer' }
    mockServer((url, init) => (url.pathname === '/api/auth/me' ? { status: 200, body: izleyici } : handler(url, init)))
    renderApp('/analizler/veri-kapsami')
    const btn = await menudenBekle('kapsam-excel')
    expect(btn.getAttribute('data-url')).toBe('/api/export/veri-kapsami.xlsx')
    expect(document.querySelector('[data-testid="kapsam-iceri-aktar"]')).toBeNull()
  })
})

describe('Tur 60-A — telefonda Özet ve Harcama Excel', () => {
  it.each([
    ['/ozet?yil=2025', 'mobil-ozet-excel', '/api/export/ozet.xlsx?year=2025'],
    // Tur 94-E Z: telefonda Paranın yolu yalnız harita işaretiyle (işaretsiz adres Harcama analizini açar)
    ['/analizler/harcama?yil=2025&harita=1', 'mobil-harcama-excel', '/api/export/harcama.xlsx?year=2025'],
  ])('%s (telefon): "Excel" eylemi var ve adres süzgeci taşır', async (yol, testId, beklenen) => {
    telefon()
    mockServer(handler)
    renderApp(yol)
    // telefonda Excel "⋯" menüsünde değil: tek "Eylemler" düğmesi → alt sayfa (ActionBar EylemSayfasi)
    fireEvent.click(await screen.findByRole('button', { name: 'Eylemler' }))
    const btn = within(screen.getByRole('dialog', { name: 'Eylemler' })).getByTestId(testId)
    expect(btn.getAttribute('data-url')).toBe(beklenen)
  })
})
