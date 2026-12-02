import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ADMIN, COMPANIES, KPIS, mockServer, renderApp, type Handler } from './harness'
import { kapsamParametresi, kapsamSorgusu, kapsamli, tumDonemParcalari, yonetici } from '../drawer/cekmeceYoneticisi'

/**
 * Tur 22-D — çekmece sayıları açıldığı kapsama (yıl + firma) göre: "pano yalan söylemez". Çip "2024 · Üç A.Ş." yazarken
 * istekler tüm dönem gidiyordu (RAPOR-22B). Fixture UYDURMA.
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

function genislik(px: number) {
  Object.defineProperty(window, 'innerWidth', { configurable: true, writable: true, value: px })
  window.dispatchEvent(new Event('resize'))
}

beforeEach(() => {
  yonetici.temizle()
  genislik(1440)
})
afterEach(() => {
  genislik(1024)
})

describe('kapsam → sorgu parametresi (sayfalarla aynı ad: year, company_id)', () => {
  it('boş kapsam parametre eklemez (geri uyum: anahtar kapsamsız sorguyla aynı)', () => {
    expect(kapsamSorgusu({ yil: null, firma: null })).toBeUndefined()
    expect(kapsamSorgusu(null)).toBeUndefined()
    expect(kapsamParametresi({ yil: null, firma: null })).toBeUndefined()
    const p = { path: { supplier_id: 4 } }
    expect(kapsamli(p, { yil: null, firma: null })).toBe(p)
  })
  it('yıl ve firma ayrı ayrı ve birlikte; mevcut sorgu parametreleri korunur', () => {
    expect(kapsamSorgusu({ yil: 2024, firma: null })).toEqual({ year: 2024 })
    expect(kapsamSorgusu({ yil: null, firma: 3 })).toEqual({ company_id: 3 })
    expect(kapsamli({ path: { supplier_id: 4 }, query: { page_size: 50 } }, { yil: 2024, firma: 3 })).toEqual({
      path: { supplier_id: 4 },
      query: { page_size: 50, year: 2024, company_id: 3 },
    })
    expect(kapsamParametresi({ yil: 2024, firma: 3 })).toEqual({ query: { year: 2024, company_id: 3 } })
  })
  it('kapsamın uygulanmadığı parçalar listelenir; kapsam boşsa not yok', () => {
    expect(tumDonemParcalari('tedarikci', { yil: null, firma: null })).toEqual([])
    expect(tumDonemParcalari('tedarikci', { yil: 2024, firma: 3 })).toEqual(['cari bakiye'])  // Tur 23-A: içgörüler kapsamlı
    expect(tumDonemParcalari('tedarikci', { yil: null, firma: 3 })).toEqual([])
    expect(tumDonemParcalari('urun', { yil: 2024, firma: null })).toEqual(['fiyat geçmişi', 'teklif bandı', 'tek kaynak'])
    expect(tumDonemParcalari('karsilastir', { yil: 2024, firma: 3 })).toEqual([])
  })
})

const ara = (calls: { path: string; search: string }[], yol: string) => calls.filter((c) => c.path === yol).map((c) => new URLSearchParams(c.search))

describe('ekranda: çekmece sorguları çekmecenin KENDİ kapsamıyla', () => {
  it('tedarikçi çekmecesi: detay, karne, KPI istekleri açıldığı kapsamla (sayfa kapsamı farklı olsa da)', async () => {
    const { calls } = mockServer(handler)
    yonetici.ac('tedarikci:45', { yil: 2023, firma: 3 }, null, ['tedarikci:45'])
    renderApp('/tedarikciler?yil=2024&cekmece=tedarikci:45')
    const dlg = await screen.findByRole('dialog', { name: 'Uyd Ambalaj Ted' })
    await waitFor(() => expect(ara(calls, '/api/analytics/kpis').some((q) => q.get('year') === '2023')).toBe(true))
    const detay = ara(calls, '/api/suppliers/45')
    expect(detay.length).toBeGreaterThan(0)
    expect(detay.every((q) => q.get('year') === '2023' && q.get('company_id') === '3')).toBe(true)
    expect(ara(calls, '/api/analytics/supplier-scorecard').some((q) => q.get('year') === '2023' && q.get('company_id') === '3')).toBe(true)
    // dürüst etiket: kapsamın uygulanmadığı parçalar çipte "Tüm dönem"
    expect(within(dlg).getByTestId('cekmece-kapsam-tum-donem')).toHaveTextContent('Tüm dönem: cari bakiye')
  })

  it('"Sayfaya uy" sonrası istekler sayfanın kapsamıyla yenilenir', async () => {
    const user = userEvent.setup()
    const { calls } = mockServer(handler)
    yonetici.ac('urun:11', { yil: 2023, firma: null }, null, ['urun:11'])
    renderApp('/urunler?yil=2024&firma=3&cekmece=urun:11')
    const dlg = await screen.findByRole('dialog', { name: 'Uyd Kağıt Bobini' })
    expect(ara(calls, '/api/analytics/product/11').every((q) => q.get('year') === '2023' && !q.has('company_id'))).toBe(true)
    await user.click(within(await within(dlg).findByTestId('cekmece-kapsam-farkli')).getByRole('button', { name: 'Sayfaya uy' }))
    await waitFor(() => expect(ara(calls, '/api/analytics/product/11').some((q) => q.get('year') === '2024' && q.get('company_id') === '3')).toBe(true))
  })

  it('kapsamsız çekmece parametre göndermez ve "Tüm dönem" notu yazmaz', async () => {
    const { calls } = mockServer(handler)
    renderApp('/tedarikciler?cekmece=tedarikci:45')
    const dlg = await screen.findByRole('dialog', { name: 'Uyd Ambalaj Ted' })
    expect(ara(calls, '/api/suppliers/45').every((q) => !q.has('year') && !q.has('company_id'))).toBe(true)
    expect(within(dlg).queryByTestId('cekmece-kapsam-tum-donem')).toBeNull()
  })
})

describe('Esc (a11y): odak sayfadayken de en yeni çekmeceyi kapatır', () => {
  it('perdeye tıkla → odak sayfada, çekmece açık; Esc → çekmece kapanır', async () => {
    const user = userEvent.setup()
    mockServer(handler)
    renderApp('/tedarikciler?cekmece=tedarikci:45')
    await screen.findByRole('dialog', { name: 'Uyd Ambalaj Ted' })
    await user.click(document.querySelector('.dui-drawer-backdrop') as HTMLElement)
    expect(screen.getByRole('dialog', { name: 'Uyd Ambalaj Ted' })).toBeInTheDocument()
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Uyd Ambalaj Ted' })).toBeNull())
  })

  it('odak çekmecedeyken Esc yalnız BİR çekmece kapatır (çift kapanma yok)', async () => {
    const user = userEvent.setup()
    mockServer(handler)
    renderApp('/tedarikciler?cekmece=tedarikci:45&cekmece=urun:11')
    await screen.findByRole('dialog', { name: 'Uyd Kağıt Bobini' })
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Uyd Kağıt Bobini' })).toBeNull())
    expect(screen.getByRole('dialog', { name: 'Uyd Ambalaj Ted' })).toBeInTheDocument()
  })
})
