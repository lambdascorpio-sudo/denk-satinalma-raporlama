/** Tesis çekmecesi: adres, başlık, ölçüler, karışık adresi, kapı kapalı, yetkisiz, veri yok. Yanıtlar UYDURMA; tutarın kalem düzeyi
 *  sunucuda sınanır (tests/test_tesis_cekmece.py). */
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { parseDrawerRef } from '../drawer/drawerState'
import { karisikAdresi, tesisSuzgeci } from '../drawer/TesisBaglantisi'
import { kayitHedefi } from '../pages/raporlar/hazir'
import { TesisKirilimHucresi } from '../pages/satinalma/tabloFiltreBag'
import { ADMIN, mockServer, renderApp, type Handler } from './harness'

const SATIR = {
  tesis_id: 1,
  company_id: 1,
  company_code: 'A01',
  company_name: 'Örnek A',
  tesis: 'A01 / 01 - Merkez',
  item_count: 10,
  order_count: 5,
  total_spend: 1000,
  kur_yok: 1,
  missing_amount: 1,
  karisik_order_count: 2,
  son_veri: '2026-01-15',
}

function sunucu({ satirlar = [SATIR] as Record<string, unknown>[], acik = true, gecikmis = { durum: 'hesaplandi', sayi: 3, terminli_acik: 9, satirlar: [] } as unknown } = {}) {
  const h: Handler = (url) => {
    switch (url.pathname) {
      case '/api/auth/me':
        return { status: 200, body: ADMIN }
      case '/api/analytics/companies':
        return { status: 200, body: [{ id: 1, code: 'A01', name: 'Örnek A', total_spend: 1500, order_count: 9 }] }
      case '/api/analytics/tesisler':
        return { status: 200, body: { tesisler: satirlar, basis: { boyut_acik: acik } } }
      case '/api/analytics/kpis':
        return { status: 200, body: { avg_lead_time: 12.4, basis: { avg_lead_time: { n: 7 } } } }
      case '/api/suppliers/':
        return { status: 200, body: { total: 2, data: [{ id: 45, name: 'Çamkıya Ltd', total_spend: 600 }, { id: 46, name: 'Boğaz AŞ', total_spend: 400 }] } }
      case '/api/products/':
        return { status: 200, body: { total: 1, data: [{ product_id: 7, name: 'Vida', total_spend: 1000, item_count: 8 }] } }
      case '/api/analiz/gecikmis-kalem':
        return { status: 200, body: gecikmis }
    }
    return undefined
  }
  return mockServer(h)
}

const cekmece = () => screen.findByRole('dialog', { name: /Tesis|A01/ })
const suzgecliIstek = (calls: { path: string; search: string }[]) => calls.filter((c) => /f=tesis/.test(c.search) || /tesis_id=/.test(c.search))

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('Tesis çekmecesi', () => {
  it('adres ve rapor kaydı çekmeceye çözülür', () => {
    expect(parseDrawerRef('tesis:12')).toEqual({ kind: 'tesis', id: 12 })
    expect(parseDrawerRef('tesis:12:urunler')).toEqual({ kind: 'tesis', id: 12, tab: 'urunler' })
    expect(kayitHedefi({ tur: 'tesis', id: 3, rol: null })).toEqual({ cekmece: { kind: 'tesis', id: 3 } })
  })

  it('başlık, ölçüler, karışık adresi, karşılaştırma ve atanmamış pay', async () => {
    const { calls } = sunucu()
    renderApp('/siparisler?cekmece=tesis:1')
    const d = within(await cekmece())
    expect((await d.findAllByText('A01 / 01 - Merkez')).length).toBeGreaterThan(0)
    expect(await d.findByText('8 tutarlı kalem')).toBeTruthy()
    const k = await d.findByTestId('tesis-karisik')
    expect(k.textContent).toBe('2 karışık dahil')
    expect(k.getAttribute('href')).toContain(karisikAdresi([1], null, null))
    expect(d.getByTestId('tesis-karsilastir').getAttribute('href')).toContain('/analizler/tesis-karsilastirma?tesis=1')
    expect(d.getByTestId('tesis-siparislerde').getAttribute('href')).toContain(encodeURIComponent(tesisSuzgeci(1)))
    expect(await d.findByText('Tesis atanmamış')).toBeTruthy()
    expect(await d.findByText('1. Çamkıya Ltd')).toBeTruthy()
    expect(await d.findByText('1. Vida')).toBeTruthy()
    expect(await d.findByText('3 kalem')).toBeTruthy()
    expect(calls.some((c) => c.path === '/api/suppliers/' && c.search.includes(encodeURIComponent(tesisSuzgeci(1))))).toBe(true)
  })

  it('tutarlı kalem yoksa harcama 0 değil veri yok; kilitli gecikme sayı yazmaz', async () => {
    sunucu({ satirlar: [{ ...SATIR, kur_yok: 10, missing_amount: 0, total_spend: 0 }], gecikmis: { durum: 'kilitli' } })
    renderApp('/siparisler?cekmece=tesis:1')
    const d = within(await cekmece())
    expect(await d.findByText('0 tutarlı kalem')).toBeTruthy()
    expect(await d.findByText('Termin sütunu gerekli')).toBeTruthy()
    expect(d.queryByText(/^0 TL/)).toBeNull()
    expect(d.queryByText('0 kalem')).toBeNull()
  })

  it('kapı kapalı: kapalı der, süzgeçli istek gitmez', async () => {
    const { calls } = sunucu({ satirlar: [], acik: false })
    renderApp('/siparisler?cekmece=tesis:1')
    const d = within(await cekmece())
    expect(await d.findByText('Tesis boyutu kapalı')).toBeTruthy()
    expect(suzgecliIstek(calls)).toEqual([])
  })

  it('yetkisiz tesis: satır yok, süzgeçli istek gitmez, başka tesis gösterilmez', async () => {
    const { calls } = sunucu({ satirlar: [{ ...SATIR, tesis_id: 2, tesis: 'A01 / 02' }] })
    renderApp('/siparisler?cekmece=tesis:1')
    const d = within(await cekmece())
    expect(await d.findByText('Tesis bulunamadı ya da görme yetkiniz yok')).toBeTruthy()
    expect(d.queryByText('A01 / 02')).toBeNull()
    await waitFor(() => expect(suzgecliIstek(calls)).toEqual([]))
  })

  it('kırılım satırı: kimlikli tesis bağlantı, atanmamış düz metin', () => {
    render(
      <MemoryRouter>
        <TesisKirilimHucresi satirlar={[{ tesis: 'A01 / 01', tesis_id: 1 }, { tesis: null, tesis_id: null }]} deger={() => '1'} />
      </MemoryRouter>,
    )
    fireEvent.click(screen.getByRole('button', { name: /2 tesis: kırılım/ }))
    expect(screen.getByRole('button', { name: 'A01 / 01' })).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Tesis atanmamış' })).toBeNull()
    expect(screen.getByText('Tesis atanmamış')).toBeTruthy()
  })
})
