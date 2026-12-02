import { describe, expect, it } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import { ADMIN, happyHandler, mockServer, renderApp, type Handler } from './harness'

/**
 * Tur 74 (kullanıcı S1=A): gecikme veri tarihine göre kalır; veri eşikten eskiyse Özet ve Açık siparişler üstünde şerit.
 * Yönetici "Yeni rapor yükle" bağlantısını görür, izleyici "yöneticiye haber verin" der; veri tazeyse şerit yok.
 */
const tazelik = (eski: boolean) => ({ veri_tarihi: '2026-10-03', bugun: '2026-10-22', gun: 19, esik_gun: 7, eski })
const ile = (eski: boolean, me: object = ADMIN): Handler => (url, init) => {
  if (url.pathname === '/api/analytics/veri-tazeligi') return { status: 200, body: tazelik(eski) }
  if (url.pathname === '/api/auth/me') return { status: 200, body: me }
  return happyHandler(url, init)
}

describe('Tur 74 veri eski şeridi', () => {
  it('Özet: veri eskiyse tarih + gün; yönetici yükleme bağlantısı görür', async () => {
    mockServer(ile(true))
    renderApp('/ozet')
    const serit = await screen.findByTestId('veri-eski')
    expect(serit).toHaveTextContent('03.10.2026')
    expect(serit).toHaveTextContent('19 gün eski')
    expect(within(serit).getByRole('link', { name: 'Yeni rapor yükle' })).toHaveAttribute('href', '/iceri-aktar')
  })

  it('Açık siparişler: izleyici bağlantı görmez, yöneticiye haber verin der', async () => {
    mockServer(ile(true, { ...ADMIN, id: 2, username: 'izleyici', role: 'viewer' }))
    renderApp('/acik-siparisler')
    const serit = await screen.findByTestId('veri-eski')
    expect(serit).toHaveTextContent('yöneticiye haber verin')
    expect(within(serit).queryByRole('link')).toBeNull()
  })

  it('veri tazeyse şerit çizilmez', async () => {
    const { calls } = mockServer(ile(false))
    renderApp('/ozet')
    await waitFor(() => expect(calls.some((c) => c.path === '/api/analytics/veri-tazeligi')).toBe(true))
    await new Promise((r) => setTimeout(r, 50))
    expect(screen.queryByTestId('veri-eski')).toBeNull()
  })
})
