/**
 * Küçük işler 1 · Ayarlar › Kullanıcılar: "Görünen ad" alanı (users.display_name). Yeni kullanıcı formu alanı gönderir
 * (boşsa göndermez); kullanıcı panelinde değiştirilen ad PUT /api/auth/users/{uid} ile `display_name` olarak gider.
 * Veriler uydurma.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { happyHandler, mockServer, renderApp } from './harness'

const KULLANICILAR = [
  { id: 1, username: 'admin', display_name: null, role: 'admin', is_active: 1, created_at: '2026-10-01 08:00:00', all_companies: true, firmalar: [], profil: { id: 1, ad: 'Yönetici', tur: 'yonetici', yonetici: true } },
  { id: 7, username: 'uyd_kul', display_name: 'Uydurma Kişi', role: 'viewer', is_active: 1, created_at: '2026-10-01 08:00:00', all_companies: true, firmalar: [], profil: { id: 2, ad: 'İzleyici', tur: 'izleyici', yonetici: false } },
]

function sunucu() {
  return mockServer((url, init) => {
    if (url.pathname === '/api/auth/users' && init.method === 'GET') return { status: 200, body: KULLANICILAR }
    if (url.pathname.startsWith('/api/auth/users') && init.method !== 'GET') return { status: 200, body: { ok: true } }
    return happyHandler(url, init)
  })
}

describe('Küçük işler 1 · Görünen ad', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('listede görünür; panelde değiştirilen ad display_name olarak gönderilir', async () => {
    const { calls } = sunucu()
    renderApp('/ayarlar?bolum=kullanicilar')
    const tablo = await screen.findByRole('grid', { name: 'Kullanıcılar' })
    expect(within(tablo).getByText(/Uydurma Kişi/)).toBeInTheDocument()
    fireEvent.click(within(tablo).getByRole('button', { name: 'uyd_kul' }))
    const alan = (await screen.findByTestId('gorunen-ad')) as HTMLInputElement
    expect(alan.value).toBe('Uydurma Kişi')
    const kaydet = screen.getByRole('button', { name: 'Görünen adı kaydet' })
    expect(kaydet).toBeDisabled()
    fireEvent.change(alan, { target: { value: '  Yeni Uydurma  ' } })
    fireEvent.click(kaydet)
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT' && c.path === '/api/auth/users/7')).toBe(true))
    expect(calls.find((c) => c.method === 'PUT' && c.path === '/api/auth/users/7')?.body).toEqual({ display_name: 'Yeni Uydurma' })
  })

  it('yeni kullanıcı formu görünen adı yalnız doluysa gönderir', async () => {
    const { calls } = sunucu()
    renderApp('/ayarlar?bolum=kullanicilar')
    await screen.findByRole('grid', { name: 'Kullanıcılar' })
    fireEvent.click(screen.getByRole('button', { name: /Yeni kullanıcı|Kullanıcı ekle/ }))
    const kart = (await screen.findByText('Yeni kullanıcı')).closest('section, .dui-card, div') as HTMLElement
    fireEvent.change(within(kart.parentElement ?? kart).getByLabelText('Kullanıcı adı'), { target: { value: 'uyd_yeni' } })
    fireEvent.change(within(kart.parentElement ?? kart).getByLabelText('Görünen ad'), { target: { value: 'Uydurma Yeni' } })
    fireEvent.click(screen.getByRole('button', { name: 'Kullanıcıyı ekle' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.path === '/api/auth/users')).toBe(true))
    const govde = calls.find((c) => c.method === 'POST' && c.path === '/api/auth/users')?.body as Record<string, unknown>
    expect(govde.username).toBe('uyd_yeni')
    expect(govde.display_name).toBe('Uydurma Yeni')
  })
})
