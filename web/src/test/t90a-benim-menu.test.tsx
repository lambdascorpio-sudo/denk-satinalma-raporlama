import { afterEach, describe, expect, it, vi } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ADMIN, happyHandler, mockServer, renderApp, type Handler } from './harness'

/**
 * Tur 90-A (karar: "kendini seçince kendiyle alakasız süzgeçler de geliyor"): süzgeç panelinin alan menüsü ve sayıları
 * DİĞER çiplerle (Benim verilerim dahil) ölçülür; Benim sayısı ve Gözüyle listesi de ekrandaki diğer çiplerle.
 * Çipsiz ekran eskisi gibi: menü süzgeçsiz listeden, ek istek yok.
 */
const BENIM = 'satinalmaci:EKAYA'
const HARIC = 'evrak_tipi~nin:PO001'
const ELIF = { ...ADMIN, username: 'elif', kisi_izni: true, satinalmaci_adlari: ['EKAYA'] }

const alan = (field: string, label: string, distinct: number, tur = 'liste') => ({
  field, label, group: 'taninan', level: 'siparis', unit: 'sipariş', filled: 10, total: 10, pct: 100, distinct_values: distinct, tur,
})
// süzgeçsiz: bütün satınalmacıların alanları · çipli: yalnız kapsamdaki alanlar (teklif no başkasının siparişlerinde)
const HEPSI = {
  fields: [alan('evrak_tipi', 'Sipariş tipi', 3), alan('tedarikci', 'Tedarikçi', 2615), alan('teklif_no', 'Teklif no', 412, 'metin')],
  hidden_empty: [],
}
const KAPSAM = { fields: [alan('evrak_tipi', 'Sipariş tipi', 2), alan('tedarikci', 'Tedarikçi', 108)], hidden_empty: [{ field: 'teklif_no', label: 'Teklif no' }] }

function handler(): Handler {
  return (url, init) => {
    switch (url.pathname) {
      case '/api/auth/me':
        return { status: 200, body: ELIF }
      case '/api/filters/fields':
        return { status: 200, body: url.searchParams.getAll('f').length ? KAPSAM : HEPSI }
      case '/api/filters/values':
        return { status: 200, body: { field: 'satinalmaci', label: 'Satınalmacı', level: 'siparis', unit: 'sipariş', total: 10, values: [{ value: 'EKAYA', label: 'EKAYA', count: 7, share: 0.7 }], empty: { count: 0, share: 0 }, distinct_values: 1, truncated: false, dominant: null } }
      case '/api/filters/count': {
        const f = url.searchParams.getAll('f')
        const n = f.join('&') === `${BENIM}&${HARIC}` ? 120 : f.join('&') === BENIM ? 318 : f.length ? 339 : 2241
        return { status: 200, body: { orders: n, base_orders: 2241, filters: [], without: [], kalem: 0, tutar_try: null, kur_yok: 0, tutar_bos: 0 } }
      }
      case '/api/views':
        return { status: 200, body: [] }
    }
    return happyHandler(url, init)
  }
}

afterEach(() => vi.unstubAllGlobals())

async function paneliAc() {
  const user = userEvent.setup()
  const [dugme] = await screen.findAllByRole('button', { name: /^Süzgeç/ })
  if (!dugme) throw new Error('Süzgeç düğmesi yok')
  await user.click(dugme)
  return { user, panel: await screen.findByRole('dialog', { name: /Süzgeç ekle/ }) }
}

describe('Tur 90-A — kendini seçince süzgeç menüsü yalnız kapsamdan', () => {
  it('Benim verilerim açıkken menü çipli listeden: başkasının alanı yok, sayı kapsamdan, boş alan dipnotta', async () => {
    const { calls } = mockServer(handler())
    renderApp(`/risk?f=${encodeURIComponent(BENIM)}`)
    const { panel } = await paneliAc()
    const ted = await within(panel).findByRole('button', { name: /Tedarikçi/ })
    expect(ted.textContent).toContain('108')
    expect(ted.textContent).not.toContain('2.615')
    expect(within(panel).queryByRole('button', { name: /Teklif no/ })).toBeNull()
    expect(within(panel).getByText(/Değeri olmayan alanlar listelenmez: Teklif no bu kapsamda boş/)).toBeInTheDocument()
    expect(calls.some((c) => c.path === '/api/filters/fields' && new URLSearchParams(c.search).getAll('f').includes(BENIM))).toBe(true)
  })

  it('çipi olan alan kendi kapsamında boşalsa da menüde kalır (çip düzenlenebilir)', async () => {
    mockServer(handler())
    renderApp(`/risk?f=${encodeURIComponent(BENIM)}&f=${encodeURIComponent('teklif_no:TK-1')}`)
    const { panel } = await paneliAc()
    await within(panel).findByRole('button', { name: /Tedarikçi/ })
    expect(within(panel).getByRole('button', { name: /Teklif no/ })).toBeInTheDocument()
    expect(within(panel).queryByText(/Değeri olmayan alanlar listelenmez/)).toBeNull()
  })

  it('çipsiz ekran eskisi gibi: menü süzgeçsiz listeden, f taşıyan alan isteği yok', async () => {
    const { calls } = mockServer(handler())
    renderApp('/risk')
    const { panel } = await paneliAc()
    const ted = await within(panel).findByRole('button', { name: /Tedarikçi/ })
    expect(ted.textContent).toContain('2.615')
    expect(within(panel).getByRole('button', { name: /Teklif no/ })).toBeInTheDocument()
    expect(calls.filter((c) => c.path === '/api/filters/fields').every((c) => new URLSearchParams(c.search).getAll('f').length === 0)).toBe(true)
  })

  it('Benim sayısı ekrandaki diğer çiplerle (açınca kalacak küme); Gözüyle listesi diğer çiplerle istenir', async () => {
    const user = userEvent.setup()
    const { calls } = mockServer(handler())
    renderApp(`/ozet?f=${encodeURIComponent(HARIC)}`)
    const serit = await screen.findByRole('group', { name: 'Genel filtre' })
    expect(await within(serit).findByRole('button', { name: 'Benim verilerim · 120 sipariş' })).toBeInTheDocument()
    await user.click(within(serit).getByRole('button', { name: 'Bir satınalmacının gözüyle' }))
    await waitFor(() =>
      expect(calls.some((c) => c.path === '/api/filters/values' && new URLSearchParams(c.search).get('field') === 'satinalmaci'
        && new URLSearchParams(c.search).getAll('f').includes(HARIC))).toBe(true),
    )
  })
})
