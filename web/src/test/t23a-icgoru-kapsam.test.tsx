import { beforeEach, describe, expect, it } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ADMIN, COMPANIES, KPIS, mockServer, renderApp, type Handler } from './harness'
import { yonetici } from '../drawer/cekmeceYoneticisi'
import { parseIcgoru } from '../drawer/Icgoru'

/**
 * Tur 23-A — çekmece İçgörü listesi açıldığı kapsama (yıl + firma) göre: içgörü isteği çekmecenin kapsamıyla gider,
 * çipte toptan "Tüm dönem: içgörüler" yazmaz; kapsamın uygulanmadığı satır kendi notunu (i) taşır. Fixture UYDURMA.
 */

const satir = (key: string, ek: Record<string, unknown> = {}) => ({
  key,
  tone: 'bilgi',
  sentence: `cümle ${key}`,
  value: 10,
  unit: 'TL',
  impact_try: null,
  ratio: null,
  basis: { text: `dayanak ${key}`, records: 3 },
  coverage: null,
  status: 'hesaplandi',
  reason: null,
  column: null,
  action: null,
  ...ek,
})
const icgoruYanit = {
  items: [
    satir('harcama', { kapsam_uygulandi: true }),
    satir('cari_bakiye', { kapsam_uygulandi: false, kapsam_notu: 'Cari bakiye anlık durumdur (son dönem): firma kapsamı uygulanır, yıl uygulanmaz' }),
  ],
  basis: { donem: { metin: 'dönem (1 ay)' }, kapsam: { year: 2023, company_id: 3 }, kapsam_disi: [{ key: 'cari_bakiye', not: '…' }] },
}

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
    case '/api/icgoru/tedarikci/45':
    case '/api/icgoru/urun/11':
      return { status: 200, body: icgoruYanit }
  }
  return undefined
}

const ara = (calls: { path: string; search: string }[], yol: string) => calls.filter((c) => c.path === yol).map((c) => new URLSearchParams(c.search))

beforeEach(() => {
  yonetici.temizle()
})

describe('parseIcgoru: kapsam notu', () => {
  it('kapsamı uygulanmayan satırın notu dayanağa eklenir; uygulanan satır notsuz', () => {
    const d = parseIcgoru(icgoruYanit)
    expect(d.kapsamNotu.get('cari_bakiye')).toMatch(/yıl uygulanmaz/)
    expect(d.kapsamNotu.has('harcama')).toBe(false)
    expect(d.rows.find((r) => r.key === 'cari_bakiye')?.basis).toMatch(/^dayanak cari_bakiye · 3 kayıt · Cari bakiye anlık durumdur/)
    expect(d.rows.find((r) => r.key === 'harcama')?.basis).toBe('dayanak harcama · 3 kayıt')
  })
  it('kapsamsız yanıt (alan yok) → not yok, dayanak eskisi gibi', () => {
    const d = parseIcgoru({ items: [satir('harcama')], basis: {} })
    expect(d.kapsamNotu.size).toBe(0)
    expect(d.rows[0]?.basis).toBe('dayanak harcama · 3 kayıt')
  })
})

describe('ekranda: içgörü isteği çekmecenin kapsamıyla', () => {
  it('tedarikçi: içgörü istekleri (başlık rozeti + Özet) kapsamla; çipte toptan "içgörüler" yok', async () => {
    const { calls } = mockServer(handler)
    yonetici.ac('tedarikci:45', { yil: 2023, firma: 3 }, null, ['tedarikci:45'])
    renderApp('/tedarikciler?yil=2024&cekmece=tedarikci:45')
    const dlg = await screen.findByRole('dialog', { name: 'Uyd Ambalaj Ted' })
    await waitFor(() => expect(ara(calls, '/api/icgoru/tedarikci/45').length).toBeGreaterThan(0))
    expect(ara(calls, '/api/icgoru/tedarikci/45').every((q) => q.get('year') === '2023' && q.get('company_id') === '3')).toBe(true)
    const cip = within(dlg).getByTestId('cekmece-kapsam-tum-donem')
    expect(cip).toHaveTextContent('Tüm dönem: cari bakiye')
    expect(cip).not.toHaveTextContent('içgörü')
  })

  it('"Sayfaya uy" sonrası ürün içgörüsü sayfanın kapsamıyla yeniden alınır', async () => {
    const user = userEvent.setup()
    const { calls } = mockServer(handler)
    yonetici.ac('urun:11', { yil: 2023, firma: null }, null, ['urun:11'])
    renderApp('/urunler?yil=2024&firma=3&cekmece=urun:11')
    const dlg = await screen.findByRole('dialog', { name: 'Uyd Kağıt Bobini' })
    await waitFor(() => expect(ara(calls, '/api/icgoru/urun/11').some((q) => q.get('year') === '2023' && !q.has('company_id'))).toBe(true))
    await user.click(within(await within(dlg).findByTestId('cekmece-kapsam-farkli')).getByRole('button', { name: 'Sayfaya uy' }))
    await waitFor(() => expect(ara(calls, '/api/icgoru/urun/11').some((q) => q.get('year') === '2024' && q.get('company_id') === '3')).toBe(true))
  })

  it('ürün çipi: kapsamı uygulamayan içgörüler (teklif bandı, tek kaynak) çipte de "Tüm dönem" (DENETİM-23 #4)', async () => {
    mockServer(handler)
    yonetici.ac('urun:11', { yil: 2023, firma: 3 }, null, ['urun:11'])
    renderApp('/urunler?yil=2023&firma=3&cekmece=urun:11')
    const dlg = await screen.findByRole('dialog', { name: 'Uyd Kağıt Bobini' })
    expect(within(dlg).getByTestId('cekmece-kapsam-tum-donem')).toHaveTextContent('Tüm dönem: fiyat geçmişi, teklif bandı, tek kaynak')
  })

  it('kapsamsız çekmece içgörü isteğine parametre eklemez (geri uyum)', async () => {
    const { calls } = mockServer(handler)
    renderApp('/tedarikciler?cekmece=tedarikci:45')
    await screen.findByRole('dialog', { name: 'Uyd Ambalaj Ted' })
    await waitFor(() => expect(ara(calls, '/api/icgoru/tedarikci/45').length).toBeGreaterThan(0))
    expect(ara(calls, '/api/icgoru/tedarikci/45').every((q) => !q.has('year') && !q.has('company_id'))).toBe(true)
  })
})
