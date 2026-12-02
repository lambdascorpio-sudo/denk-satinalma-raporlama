import { describe, expect, it } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ADMIN, happyHandler, mockServer, renderApp } from './harness'

const dataCalls = (calls: { path: string }[]) => calls.filter((c) => !c.path.startsWith('/api/auth/'))

describe('oturum akışı', () => {
  it('401 → giriş ekranı; hiçbir veri ucu çağrılmaz', async () => {
    const { calls } = mockServer((url) =>
      url.pathname === '/api/auth/me' ? { status: 401, body: { detail: 'Giriş yapılmamış' } } : undefined,
    )
    renderApp('/ozet?firma=3')
    expect(await screen.findByRole('heading', { name: 'Giriş' })).toBeInTheDocument()
    expect(dataCalls(calls)).toEqual([])
  })

  it('must_change_password → şifre kapısı; veri çekilmez', async () => {
    const { calls } = mockServer((url) =>
      url.pathname === '/api/auth/me'
        ? { status: 200, body: { ...ADMIN, must_change_password: true } }
        : undefined,
    )
    renderApp('/ozet')
    expect(await screen.findByRole('heading', { name: 'Şifrenizi değiştirin' })).toBeInTheDocument()
    expect(screen.queryByRole('navigation', { name: 'Ana gezinme' })).not.toBeInTheDocument()
    expect(dataCalls(calls)).toEqual([])
  })

  it('/me alanı eksik/bozuksa kapı kapalı kalır (şüphede şifre kapısı)', async () => {
    const { calls } = mockServer((url) =>
      url.pathname === '/api/auth/me' ? { status: 200, body: { id: 1, username: 'x', role: 'admin' } } : undefined,
    )
    renderApp('/ozet')
    expect(await screen.findByRole('heading', { name: 'Şifrenizi değiştirin' })).toBeInTheDocument()
    expect(dataCalls(calls)).toEqual([])
  })

  it('başarılı oturum → kabuk + Özet KPI; /me veri uçlarından önce', async () => {
    const { calls } = mockServer(happyHandler)
    renderApp('/ozet')
    expect(await screen.findByRole('navigation', { name: 'Ana gezinme' })).toBeInTheDocument()
    // Tur 3-A1: Özet Denk UI ile giydirildi — ham anahtar (order_count) yerine gösterge kutuları.
    await screen.findByTestId('kpi-list')
    await waitFor(() => expect(screen.getByRole('article', { name: 'Sipariş' })).toHaveTextContent('12'))
    expect(screen.getByRole('article', { name: 'Tam teslim' })).toHaveTextContent('veri yok') // otif_pct null → 0 DEĞİL
    expect(calls[0]?.path).toBe('/api/auth/me')
    expect(screen.getByRole('heading', { name: 'Veri dayanağı' })).toBeInTheDocument()
  })

  it('tam yol: giriş → şifre kapısı → kabuk', async () => {
    const user = userEvent.setup()
    let state: 'anon' | 'must' | 'ok' = 'anon'
    const { calls } = mockServer((url, init) => {
      if (url.pathname === '/api/auth/me') {
        if (state === 'anon') return { status: 401, body: { detail: 'Giriş yapılmamış' } }
        return { status: 200, body: { ...ADMIN, must_change_password: state === 'must' } }
      }
      if (url.pathname === '/api/auth/login' && init.method === 'POST') {
        state = 'must'
        return { status: 200, body: { ok: true } }
      }
      if (url.pathname === '/api/auth/change-password' && init.method === 'POST') {
        state = 'ok'
        return { status: 200, body: { ok: true } }
      }
      if (state !== 'ok') return { status: 403, body: { detail: 'Devam etmek için şifrenizi değiştirin' } }
      return happyHandler(url, init)
    })
    renderApp('/ozet')
    await user.type(await screen.findByLabelText('Kullanıcı adı'), 'admin')
    await user.type(screen.getByLabelText('Şifre'), 'admin123')
    await user.click(screen.getByRole('button', { name: 'Giriş yap' }))

    await screen.findByRole('heading', { name: 'Şifrenizi değiştirin' })
    await user.type(screen.getByLabelText('Mevcut şifre'), 'admin123')
    await user.type(screen.getByLabelText('Yeni şifre'), 'kisa')
    await user.type(screen.getByLabelText('Yeni şifre (tekrar)'), 'kisa')
    await user.click(screen.getByRole('button', { name: 'Şifreyi değiştir' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('en az 8 karakter')

    await user.clear(screen.getByLabelText('Yeni şifre'))
    await user.clear(screen.getByLabelText('Yeni şifre (tekrar)'))
    await user.type(screen.getByLabelText('Yeni şifre'), 'Yeni-Sifre-2026')
    await user.type(screen.getByLabelText('Yeni şifre (tekrar)'), 'Yeni-Sifre-2026')
    await user.click(screen.getByRole('button', { name: 'Şifreyi değiştir' }))

    expect(await screen.findByTestId('kpi-list')).toBeInTheDocument()
    // Kapı geçilmeden hiçbir veri ucu çağrılmadı
    const firstData = calls.findIndex((c) => !c.path.startsWith('/api/auth/'))
    const changeIdx = calls.findIndex((c) => c.path === '/api/auth/change-password')
    expect(firstData).toBeGreaterThan(changeIdx)
    expect(calls.find((c) => c.path === '/api/auth/login')?.body).toEqual({
      username: 'admin',
      password: 'admin123',
    })
  })

  it('yanlış şifre → düz metin hata (HTML olarak basılmaz)', async () => {
    const user = userEvent.setup()
    mockServer((url) => {
      if (url.pathname === '/api/auth/me') return { status: 401, body: { detail: 'x' } }
      if (url.pathname === '/api/auth/login') return { status: 401, body: { detail: '<img src=x> hatalı' } }
      return undefined
    })
    const { container } = renderApp('/ozet')
    await user.type(await screen.findByLabelText('Kullanıcı adı'), 'a')
    await user.type(screen.getByLabelText('Şifre'), 'b')
    await user.click(screen.getByRole('button', { name: 'Giriş yap' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('<img src=x> hatalı')
    expect(container.querySelector('img')).toBeNull()
  })

  it('oturumdayken veri ucu 401 → giriş ekranına düşer', async () => {
    let loggedIn = true
    mockServer((url, init) => {
      if (url.pathname === '/api/auth/me')
        return loggedIn ? { status: 200, body: ADMIN } : { status: 401, body: { detail: 'Süre doldu' } }
      if (url.pathname === '/api/analytics/kpis') {
        loggedIn = false
        return { status: 401, body: { detail: 'Oturum süresi dolmuş' } }
      }
      return happyHandler(url, init)
    })
    renderApp('/ozet')
    expect(await screen.findByRole('heading', { name: 'Giriş' })).toBeInTheDocument()
  })

  it('oturumdayken veri ucu 403 (şifre sıfırlandı) → şifre kapısı', async () => {
    let must = false
    mockServer((url, init) => {
      if (url.pathname === '/api/auth/me') return { status: 200, body: { ...ADMIN, must_change_password: must } }
      if (url.pathname === '/api/analytics/kpis') {
        must = true
        return { status: 403, body: { detail: 'Devam etmek için şifrenizi değiştirin' } }
      }
      return happyHandler(url, init)
    })
    renderApp('/ozet')
    expect(await screen.findByRole('heading', { name: 'Şifrenizi değiştirin' })).toBeInTheDocument()
  })

  it('izleyici: yönetici menüsü yok, /ayarlar veri çekmez', async () => {
    const { calls } = mockServer((url, init) =>
      url.pathname === '/api/auth/me'
        ? { status: 200, body: { ...ADMIN, role: 'viewer' } }
        : happyHandler(url, init),
    )
    renderApp('/ayarlar')
    expect(await screen.findByText('Bu sayfa için yönetici yetkisi gerekli.')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Ayarlar' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'İçeri Aktar' })).not.toBeInTheDocument()
    expect(calls.some((c) => c.path.startsWith('/api/settings') || c.path === '/api/auth/users')).toBe(false)
  })

  it('çıkış → önbellek temizlenir: sonraki kullanıcı öncekinin verisini GÖRMEZ', async () => {
    // Taze-göz bulgusu: eski test önbelleği ölçmüyordu (temizleme silinse de yeşildi).
    // Burada ikinci kullanıcı girerken KPI ucu hata verir; önbellek temizlenmediyse
    // ilk kullanıcının KPI listesi (staleTime 30 sn) ekranda kalırdı.
    const user = userEvent.setup()
    let who: 'admin' | 'anon' | 'veli' = 'admin'
    const { calls } = mockServer((url, init) => {
      if (url.pathname === '/api/auth/logout') { who = 'anon'; return { status: 200, body: { ok: true } } }
      if (url.pathname === '/api/auth/me') {
        if (who === 'anon') return { status: 401, body: { detail: 'Giriş yapılmamış' } }
        return { status: 200, body: who === 'admin' ? ADMIN : { ...ADMIN, id: 2, username: 'veli', role: 'viewer' } }
      }
      if (url.pathname === '/api/auth/login' && init.method === 'POST') { who = 'veli'; return { status: 200, body: { ok: true } } }
      if (who === 'veli' && url.pathname === '/api/analytics/kpis') return { status: 500, body: { detail: 'sunucu hatası' } }
      return happyHandler(url, init)
    })
    renderApp('/ozet')
    await screen.findByTestId('kpi-list')
    await user.click(screen.getByRole('button', { name: /Kullanıcı menüsü/ })) // Tur 6: Çıkış kullanıcı menüsünde
    await user.click(screen.getByRole('button', { name: 'Çıkış' }))
    expect(await screen.findByRole('heading', { name: 'Giriş' })).toBeInTheDocument()
    await waitFor(() => expect(calls.some((c) => c.path === '/api/auth/logout')).toBe(true))

    await user.type(screen.getByLabelText('Kullanıcı adı'), 'veli')
    await user.type(screen.getByLabelText('Şifre'), 'Veli-Sifre-2026')
    await user.click(screen.getByRole('button', { name: 'Giriş yap' }))
    await screen.findByRole('navigation', { name: 'Ana gezinme' })
    // Yeni kullanıcı için KPI yeniden İSTENMELİ ve eski veri görünmemeli
    await waitFor(() => expect(calls.filter((c) => c.path === '/api/analytics/kpis').length).toBe(2))
    await waitFor(() => expect(screen.queryByTestId('kpi-list')).not.toBeInTheDocument())
  })
})
