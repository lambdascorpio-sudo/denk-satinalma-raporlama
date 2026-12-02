import { describe, expect, it } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ADMIN, happyHandler, mockServer, renderApp } from './harness'
import { baskiOneki, parseKurulum } from '../auth/session'

const KURULUMSUZ = { tamam: false, yerel: true, ag_adresleri: ['http://192.168.1.50:9000'] }
const kutu = (sel: string) => document.querySelector<HTMLInputElement>(sel) as HTMLInputElement

describe('Tur 94-C ilk açılış — AuthGate', () => {
  it('kurulum yapılmamış + yerel → ilk açılış formu (alanlar, seçim, ofis adresi)', async () => {
    mockServer((url) => {
      if (url.pathname === '/api/auth/me') return { status: 401, body: { detail: 'Giriş yapılmamış' } }
      if (url.pathname === '/api/auth/kurulum') return { status: 200, body: KURULUMSUZ }
      return undefined
    })
    renderApp('/ozet')
    const form = await screen.findByRole('form', { name: 'İlk kurulum' })
    expect(within(form).getByRole('textbox', { name: 'Şirket adı' })).toBeInTheDocument()
    expect(within(form).getByRole('textbox', { name: 'Yönetici kullanıcı adı' })).toBeInTheDocument()
    expect(kutu('#sifre')).toBeInTheDocument()
    expect(kutu('#sifre2')).toBeInTheDocument()
    expect(within(form).getByRole('radio', { name: /Örnek veriyle dene/ })).toBeChecked()
    expect(within(form).getByRole('radio', { name: /Kendi Excel/ })).not.toBeChecked()
    expect(screen.getByTestId('ofis-adresi')).toHaveTextContent('http://192.168.1.50:9000')
    expect(screen.queryByRole('heading', { name: 'Giriş' })).not.toBeInTheDocument()
  })

  it('kurulum tamam → giriş ekranı', async () => {
    mockServer((url) => {
      if (url.pathname === '/api/auth/me') return { status: 401, body: { detail: 'Giriş yapılmamış' } }
      if (url.pathname === '/api/auth/kurulum') return { status: 200, body: { tamam: true, yerel: false, ag_adresleri: [] } }
      return undefined
    })
    renderApp('/ozet')
    expect(await screen.findByRole('heading', { name: 'Giriş' })).toBeInTheDocument()
    expect(screen.queryByRole('form', { name: 'İlk kurulum' })).not.toBeInTheDocument()
  })

  it('kurulum yapılmamış ama yerel değil → giriş ekranı (ağdan kurulum yok)', async () => {
    mockServer((url) => {
      if (url.pathname === '/api/auth/me') return { status: 401, body: { detail: 'Giriş yapılmamış' } }
      if (url.pathname === '/api/auth/kurulum') return { status: 200, body: { ...KURULUMSUZ, yerel: false } }
      return undefined
    })
    renderApp('/ozet')
    expect(await screen.findByRole('heading', { name: 'Giriş' })).toBeInTheDocument()
  })

  it('parseKurulum şüphede tamam sayar', () => {
    expect(parseKurulum(null).tamam).toBe(true)
    expect(parseKurulum({}).tamam).toBe(true)
    expect(parseKurulum({ tamam: 'hayır' }).tamam).toBe(true)
    expect(parseKurulum({ tamam: false, yerel: true }).tamam).toBe(false)
  })
})

describe('Tur 94-C ilk açılış — form', () => {
  it('şifre tekrar uyuşmazsa istek gitmez; düzeltilip Excel seçilince Başla → kurulum → İçeri aktar', async () => {
    const user = userEvent.setup()
    let kuruldu = false
    const { calls } = mockServer((url, init) => {
      if (url.pathname === '/api/auth/me') return kuruldu ? { status: 200, body: ADMIN } : { status: 401, body: { detail: 'Giriş yapılmamış' } }
      if (url.pathname === '/api/auth/kurulum' && init.method === 'POST') {
        kuruldu = true
        return { status: 200, body: { ok: true } }
      }
      if (url.pathname === '/api/auth/kurulum') return { status: 200, body: KURULUMSUZ }
      return happyHandler(url, init)
    })
    renderApp('/ozet')
    const form = await screen.findByRole('form', { name: 'İlk kurulum' })
    await user.type(within(form).getByRole('textbox', { name: 'Şirket adı' }), 'Acme Gıda')
    const kullanici = within(form).getByRole('textbox', { name: 'Yönetici kullanıcı adı' })
    await user.clear(kullanici)
    await user.type(kullanici, 'sercan')
    await user.type(kutu('#sifre'), 'Guclu-Sifre-94')
    await user.type(kutu('#sifre2'), 'Baska-Sifre-94')
    await user.click(screen.getByRole('button', { name: /Başla/ }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Şifreler aynı değil')
    expect(calls.some((c) => c.method === 'POST' && c.path === '/api/auth/kurulum')).toBe(false)

    await user.clear(kutu('#sifre2'))
    await user.type(kutu('#sifre2'), 'Guclu-Sifre-94')
    await user.click(within(form).getByRole('radio', { name: /Kendi Excel/ }))
    await user.click(screen.getByRole('button', { name: /Başla/ }))
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/iceri-aktar'))
    const post = calls.find((c) => c.method === 'POST' && c.path === '/api/auth/kurulum')
    expect(post?.body).toEqual({ sirket_adi: 'Acme Gıda', kullanici_adi: 'sercan', sifre: 'Guclu-Sifre-94', sifre_tekrar: 'Guclu-Sifre-94', baslangic: 'excel' })
  })
})

describe('Tur 94-C örnek veri şeridi', () => {
  const meIle = (me: object, ornek: object | null) => (url: URL, init: RequestInit) =>
    url.pathname === '/api/auth/me' ? { status: 200, body: { ...me, ...(ornek ? { ornek_veri: ornek } : {}) } } : happyHandler(url, init)

  it('örnek veri yoksa şerit yok', async () => {
    mockServer(meIle(ADMIN, { var: false, kendi_verisi: false }))
    renderApp('/ozet')
    await screen.findByRole('navigation', { name: 'Ana gezinme' })
    expect(screen.queryByTestId('ornek-veri-seridi')).not.toBeInTheDocument()
  })

  it('örnek veri + yönetici: yükle ve sil düğmeleri', async () => {
    mockServer(meIle(ADMIN, { var: true, kendi_verisi: false }))
    renderApp('/ozet')
    const serit = await screen.findByTestId('ornek-veri-seridi')
    expect(serit).toHaveTextContent('Örnek veri gösteriliyor')
    expect(within(serit).getByRole('button', { name: 'Kendi verimi yükle' })).toBeInTheDocument()
    expect(within(serit).getByRole('button', { name: 'Örnek veriyi sil' })).toBeInTheDocument()
  })

  it('kendi verisi varken yalnız "Örnek veriyi sil"', async () => {
    mockServer(meIle(ADMIN, { var: true, kendi_verisi: true }))
    renderApp('/ozet')
    const serit = await screen.findByTestId('ornek-veri-seridi')
    expect(within(serit).queryByRole('button', { name: 'Kendi verimi yükle' })).not.toBeInTheDocument()
    expect(within(serit).getByRole('button', { name: 'Örnek veriyi sil' })).toBeInTheDocument()
  })

  it('yönetici değilse sil düğmesi yok', async () => {
    mockServer(meIle({ ...ADMIN, role: 'viewer' }, { var: true, kendi_verisi: false }))
    renderApp('/ozet')
    const serit = await screen.findByTestId('ornek-veri-seridi')
    expect(within(serit).queryByRole('button', { name: 'Örnek veriyi sil' })).not.toBeInTheDocument()
    expect(within(serit).getByRole('button', { name: 'Kendi verimi yükle' })).toBeInTheDocument()
  })

  it('sil → onay → DELETE → şerit kaybolur; Vazgeç istek göndermez', async () => {
    const user = userEvent.setup()
    let silindi = false
    const { calls } = mockServer((url, init) => {
      if (url.pathname === '/api/auth/ornek-veri' && init.method === 'DELETE') {
        silindi = true
        return { status: 200, body: { ok: true } }
      }
      return meIle(ADMIN, { var: !silindi, kendi_verisi: false })(url, init)
    })
    renderApp('/ozet')
    const serit = await screen.findByTestId('ornek-veri-seridi')
    await user.click(within(serit).getByRole('button', { name: 'Örnek veriyi sil' }))
    let onay = await screen.findByTestId('ornek-veri-sil-onay')
    await user.click(within(onay).getByRole('button', { name: 'Vazgeç' }))
    expect(screen.queryByTestId('ornek-veri-sil-onay')).not.toBeInTheDocument()
    expect(calls.some((c) => c.method === 'DELETE')).toBe(false)

    await user.click(within(serit).getByRole('button', { name: 'Örnek veriyi sil' }))
    onay = await screen.findByTestId('ornek-veri-sil-onay')
    await user.click(within(onay).getByRole('button', { name: 'Sil' }))
    await waitFor(() => expect(screen.queryByTestId('ornek-veri-seridi')).not.toBeInTheDocument())
    expect(calls.filter((c) => c.method === 'DELETE').map((c) => c.path)).toEqual(['/api/auth/ornek-veri'])
  })
})

describe('Tur 94-C baskı öneki', () => {
  it('şirket adı varsa "Denk · <ad>", yoksa "Denk"', () => {
    expect(baskiOneki({ sirketAdi: 'Acme Gıda' })).toBe('Denk · Acme Gıda')
    expect(baskiOneki({ sirketAdi: null })).toBe('Denk')
    expect(baskiOneki(null)).toBe('Denk')
  })
})
