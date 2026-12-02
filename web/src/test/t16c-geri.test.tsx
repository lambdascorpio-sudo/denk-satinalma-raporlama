import { beforeEach, describe, expect, it } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ADMIN, COMPANIES, KPIS, mockServer, renderApp, type Handler } from './harness'
import { DRAWER_PARAM } from '../drawer/drawerState'
import { CEKMECE_PARAM, ayniSorgu, gecisIsle, geriGecmisiniSifirla, geriIpucu, kaydirmaOku, yonelme } from '../shell/geriGecmis'
import { todayIso } from '../ui'

/** Tur 16C — Geri düğmesi: tarayıcı geçmişiyle tek geçmiş, kaldığı yere (süzgeç · sekme · çekmece · kaydırma). */

const loc = () => screen.getByTestId('location').textContent ?? ''
const TODAY = todayIso()
const satir = (id: number, o: Record<string, unknown>) => ({
  id,
  order_no: `90${id}`,
  supplier_name: `Deneme Tedarikçi ${id}`,
  supplier_vkn: '999',
  company_code: '01',
  approval_date: TODAY,
  total_excl_tax: 100,
  currency: 'TL',
  item_count: 1,
  delivery_statuses: 'OK',
  invoice_statuses: 'OK',
  ...o,
})
const GEC = satir(1, { approval_date: '2020-01-01', delivery_statuses: 'Hiç', invoice_statuses: 'Hiç' })
const NORMAL = satir(2, {})
const SIPARIS_1 = {
  order: { id: 1, order_no: '901', supplier_id: 45, supplier_name: 'Deneme Tedarikçi 1', approval_date: '2020-01-01', currency: 'TL' },
  items: [],
}

const handler: Handler = (url) => {
  switch (url.pathname) {
    case '/api/auth/me':
      return { status: 200, body: ADMIN }
    case '/api/analytics/companies':
      return { status: 200, body: COMPANIES }
    case '/api/analytics/kpis':
      return { status: 200, body: KPIS }
    case '/api/orders/': {
      const data = url.searchParams.get('faturasiz') === 'true' ? [GEC] : [GEC, NORMAL]  // Tur 47-F: Gecikmiş sekmesi kalktı
      const ozet = url.searchParams.get('ozet') === 'true' ? { siparis: data.length, kalem: data.length, aylik: [] } : undefined
      return { status: 200, body: { total: data.length, page: 1, page_size: 500, data, basis: { suzgecler: {} }, ozet } }
    }
    case '/api/orders/1':
      return { status: 200, body: SIPARIS_1 }
    case '/api/analytics/supplier-scorecard':
      return { status: 200, body: [] }
  }
  return undefined
}

const geri = () => screen.getByTestId('geri')

beforeEach(() => geriGecmisiniSifirla())

describe('Geri düğmesi (Tur 16C)', () => {
  it('liste → çekmece → başka sayfa → Geri ×2: aynı süzgeç + sekme + çekmece, kaydırma geri gelir', async () => {
    const user = userEvent.setup()
    mockServer(handler)
    renderApp('/siparisler?firma=3&sekme=faturasiz')
    const grid = await screen.findByRole('grid', { name: 'Sipariş listesi' })
    await within(grid).findByText('901')
    // ilk açılış: uygulama içi geçmiş yok → kapalı, nedeni ipucunda
    expect(geri()).toBeDisabled()
    expect(geri()).toHaveAttribute('aria-label', 'Geri')
    expect(geri().getAttribute('title')).toMatch(/Geri gidilecek ekran yok/)

    // listeyi kaydır → kayıt giriş anahtarıyla yazılır
    grid.scrollTop = 240
    fireEvent.scroll(grid)
    await waitFor(() => expect(sessionStorage.getItem('denk-geri-kaydirma') ?? '').toContain('240'))

    // satırı aç: çekmece yığını adreste
    grid.focus()
    await user.keyboard('{Enter}')
    expect(await screen.findByRole('dialog', { name: '901' })).toBeInTheDocument()
    const cekmeceli = loc()
    expect(cekmeceli).toContain('cekmece=siparis%3A1')
    expect(geri()).toBeEnabled()
    expect(geri().getAttribute('title')).toBe('Çekmeceyi kapat (Alt ←)')

    // başka sayfa (gezinme bağlantısı çekmeceyi taşımaz)
    await user.click(await screen.findByRole('link', { name: 'Tedarikçiler' }))
    await waitFor(() => expect(loc()).toBe('/tedarikciler?firma=3'))
    expect(geri().getAttribute('title')).toBe("Siparişler'e dön (Alt ←)")

    // Geri 1: çekmeceli liste, kaydırma yerinde
    await user.click(geri())
    await waitFor(() => expect(loc()).toBe(cekmeceli))
    expect(await screen.findByRole('dialog', { name: '901' })).toBeInTheDocument()
    await waitFor(() => expect(screen.getByRole('grid', { name: 'Sipariş listesi' }).scrollTop).toBe(240))

    // Geri 2: çekmece kapanır, liste aynı süzgeç + sekme + kaydırma
    await user.click(geri())
    await waitFor(() => expect(loc()).toBe('/siparisler?firma=3&sekme=faturasiz'))
    await waitFor(() => expect(screen.queryByRole('dialog', { name: '901' })).toBeNull())
    const g2 = await screen.findByRole('grid', { name: 'Sipariş listesi' })
    await waitFor(() => expect(g2.scrollTop).toBe(240))
    expect(screen.getByTestId('kpi-faturasiz')).toHaveAttribute('aria-pressed', 'true')
    // başa dönüldü: yine geçmiş yok
    await waitFor(() => expect(geri()).toBeDisabled())
  })

  it('çekmeceyi Esc ile kapatmak yeni geçmiş girişi açmaz: Geri kapanan çekmeceyi yeniden açmaz', async () => {
    const user = userEvent.setup()
    mockServer(handler)
    renderApp('/siparisler?firma=3')
    const grid = await screen.findByRole('grid', { name: 'Sipariş listesi' })
    await within(grid).findByText('901')
    grid.focus()
    await user.keyboard('{Enter}')
    await screen.findByRole('dialog', { name: '901' })
    await user.keyboard('{Escape}')
    await waitFor(() => expect(loc()).toBe('/siparisler?firma=3'))
    // Esc = geri: ilk girişe dönüldü, ileride çekmece durur; Geri kapalı (çekmeceye geri dönmez)
    await waitFor(() => expect(geri()).toBeDisabled())
    expect(screen.queryByRole('dialog', { name: '901' })).toBeNull()
  })

  it('doğrudan bağlantı (çekmeceli adres): Geri kapalı; çekmece kapatınca normal yoldan kapanır', async () => {
    const user = userEvent.setup()
    mockServer(handler)
    renderApp('/siparisler?cekmece=siparis:1')
    await screen.findByRole('dialog', { name: '901' })
    expect(geri()).toBeDisabled()
    await user.keyboard('{Escape}')
    await waitFor(() => expect(loc()).toBe('/siparisler'))
    // kapatma ileri girişi oldu → şimdi Geri çekmeceye döner
    expect(geri()).toBeEnabled()
    expect(geri().getAttribute('title')).toBe('Çekmeceye dön (Alt ←)')
  })

  it('ipucu, ek ve iz kuralları', () => {
    expect(CEKMECE_PARAM).toBe(DRAWER_PARAM)
    expect(yonelme('Siparişler')).toBe("Siparişler'e")
    expect(yonelme('Raporlar')).toBe("Raporlar'a")
    expect(yonelme('Ara')).toBe("Ara'ya")
    expect(yonelme('Özet')).toBe("Özet'e")
    expect(yonelme('Risk')).toBe("Risk'e")
    // Tur 37-M: tamlama (iyelik ekiyle biten çok sözcüklü ad) kaynaştırma "n" alır; tek sözcükte ünlüden sonra "y"
    expect(yonelme('Yönetici Göstergeleri')).toBe("Yönetici Göstergeleri'ne")
    expect(yonelme('Fiyat Geçmişi')).toBe("Fiyat Geçmişi'ne")
    expect(yonelme('Satın Alma Ölçümü')).toBe("Satın Alma Ölçümü'ne")
    expect(yonelme('Tedarik Akışı')).toBe("Tedarik Akışı'na")
    expect(yonelme('Kişi')).toBe("Kişi'ye")
    expect(yonelme('Satın Alma')).toBe("Satın Alma'ya")
    expect(yonelme('İçeri Aktar')).toBe("İçeri Aktar'a")
    expect(yonelme('Toplu analiz')).toBe("Toplu analiz'e")
    expect(yonelme('Ayarlar')).toBe("Ayarlar'a")
    expect(geriIpucu({ key: 'a', pathname: '/ozet', search: '' }, { pathname: '/siparisler', search: '' })).toBe("Özet'e dön")
    expect(geriIpucu({ key: 'a', pathname: '/bilinmez', search: '' }, { pathname: '/siparisler', search: '' })).toBe('Önceki ekrana dön')
    expect(geriIpucu({ key: 'a', pathname: '/siparisler', search: '?sekme=x' }, { pathname: '/siparisler', search: '' })).toBe('Önceki görünüme dön')
    expect(ayniSorgu('?a=1&cekmece=siparis:1', 'cekmece=siparis%3A1&a=1')).toBe(true)
    // iz: PUSH ileriyi keser, POP bilinen girişe gider, bilinmeyen giriş izi baştan başlatır
    const g = (k: string) => ({ key: k, pathname: `/${k}`, search: '' })
    let iz = gecisIsle({ girisler: [], konum: -1 }, g('a'), 'POP')
    iz = gecisIsle(iz, g('b'), 'PUSH')
    iz = gecisIsle(iz, g('c'), 'PUSH')
    iz = gecisIsle(iz, g('a'), 'POP')
    expect(iz.konum).toBe(0)
    iz = gecisIsle(iz, g('d'), 'PUSH')
    expect(iz.girisler.map((x) => x.key)).toEqual(['a', 'd'])
    iz = gecisIsle(iz, g('e'), 'REPLACE')
    expect(iz.girisler.map((x) => x.key)).toEqual(['a', 'e'])
    expect(gecisIsle(iz, g('z'), 'POP')).toEqual({ girisler: [g('z')], konum: 0 })
    expect(kaydirmaOku('yok')).toBeNull()
  })
})
