import { afterEach, describe, expect, it, vi } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler } from './harness'
import { benzerMi } from '../pages/ayarlar/SatinalmaciAdlari'

/**
 * Tur 46-A (Mesaj 34 karar 11) — Ayarlar › Kullanıcılar "Satınalmacı adları" alanı + profil menüsünde salt okunur
 * "Satınalmacı adım". Asıl kural sunucuda (bir ad = bir kullanıcı → 409; kişi izni). Fixture UYDURMA.
 */
afterEach(() => vi.unstubAllGlobals())

const TUM_EKRAN = ['ozet', 'bulgular', 'siparisler', 'tedarikciler', 'urunler', 'teklifler', 'ekip', 'raporlar', 'ayarlar']
const ACIK_KAPSAM = { tum_firmalar: true, firmalar: [], tum_siparis_tipleri: true, siparis_tipleri: [], ek_kurallar: [] }

function me(o: Record<string, unknown> = {}) {
  return {
    ...ADMIN,
    firmalar: COMPANIES,
    tum_firmalar: true,
    profil: { id: 1, ad: 'Yönetici', tur: 'yerlesik', yonetici: true },
    ekranlar: TUM_EKRAN,
    ozel_anahtarlar: ['ekip.kisi'],
    kapsam: ACIK_KAPSAM,
    kapsam_kisitli: false,
    kapsam_surumu: 'y1',
    yonetici_adlari: ['admin', 'Deneme Yonetici'],
    onizleme: null,
    kisi_izni: true,
    satinalmaci_adlari: [],
    ...o,
  }
}

const USERS = [
  { id: 1, username: 'admin', role: 'admin', is_active: 1, created_at: '2026-01-01 00:00:00', all_companies: true, firmalar: [],
    profil: { id: 1, ad: 'Yönetici', tur: 'yerlesik', yonetici: true }, satinalmaci_adlari: ['MDENEME', 'M.DENEME'], kisi_izni: true },
  { id: 2, username: 'elif', display_name: 'Elif Kaya', role: 'viewer', is_active: 1, created_at: '2026-01-02 00:00:00', all_companies: true,
    firmalar: [], profil: { id: 4, ad: 'Satınalma', tur: 'normal', yonetici: false }, satinalmaci_adlari: [], kisi_izni: true },
  { id: 3, username: 'seda', role: 'viewer', is_active: 1, created_at: '2026-01-03 00:00:00', all_companies: true, firmalar: [],
    profil: { id: 5, ad: 'Müşteri', tur: 'normal', yonetici: false }, satinalmaci_adlari: [], kisi_izni: false },
]
const AD_LISTESI = {
  adlar: [
    { ad: 'HCAKIR', siparis: 201, bagli: { id: 9, ad: 'Hakan Çakır' } },
    { ad: 'EKAYA', siparis: 118, bagli: null },
    { ad: 'SOZISIK', siparis: 244, bagli: null },
    { ad: 'MDENEME', siparis: 287, bagli: { id: 1, ad: 'admin' } },
  ],
}

function sunucu(meBody: unknown, ek?: Handler) {
  return mockServer((url, init) => {
    const r = ek?.(url, init)
    if (r) return r
    const p = url.pathname
    if (p === '/api/auth/me') return { status: 200, body: meBody }
    if (p === '/api/analytics/companies') return { status: 200, body: COMPANIES }
    if (p === '/api/auth/users' && init.method === 'GET') return { status: 200, body: USERS }
    if (p === '/api/users/satinalmaci-adlari') return { status: 200, body: AD_LISTESI }
    return undefined
  })
}

describe('Ayarlar › Kullanıcılar · Satınalmacı adları', () => {
  it('liste: çoklu ad "MDENEME +1", tanımsız turuncu rozet; kişi verisi var/yok', async () => {
    sunucu(me())
    renderApp('/ayarlar/erisim/kullanicilar')
    const t = await screen.findByRole('grid', { name: 'Kullanıcılar' })
    await waitFor(() => expect(within(t).getAllByTestId('satinalmaci-hucre')).toHaveLength(3))
    const h = within(t).getAllByTestId('satinalmaci-hucre')
    expect(h[0]).toHaveTextContent('MDENEME +1')
    expect(h[1]).toHaveTextContent('tanımsız')
    expect(within(t).getByRole('columnheader', { name: /Kişi verisi/ })).toBeInTheDocument()
  })

  it('düzenleyici: sayılı döküm adları, başkasına bağlı ad seçilemez ve neden yazar, benzer ad önerilir, kayıt gövdesi', async () => {
    const user = userEvent.setup()
    const { calls } = sunucu(me(), (url, init) =>
      url.pathname === '/api/auth/users/2' && init.method === 'PUT' ? { status: 200, body: { ok: true } } : undefined,
    )
    renderApp('/ayarlar/erisim/kullanicilar')
    const t = await screen.findByRole('grid', { name: 'Kullanıcılar' })
    await user.click(await within(t).findByRole('button', { name: 'elif' }))
    const alan = await screen.findByTestId('satinalmaci-adlari')
    const hakan = await within(alan).findByTestId('satinalmaci-secenek-HCAKIR')
    expect(hakan).toBeDisabled()
    expect(hakan.closest('label')).toHaveTextContent('bağlı: Hakan Çakır')
    expect(hakan.closest('label')).toHaveTextContent('201 sipariş')
    const ekaya = within(alan).getByTestId('satinalmaci-secenek-EKAYA')
    expect(ekaya).toBeEnabled()
    expect(ekaya.closest('label')).toHaveTextContent('önerilen · “Elif Kaya” ile benzer')
    // önerilen ad listede ilk
    const ilk = within(alan).getAllByRole('checkbox')[0]
    expect(ilk).toBe(ekaya)
    expect(within(alan).getByText('tanımsız')).toBeInTheDocument()
    expect(within(alan).getByRole('button', { name: 'Adları kaydet' })).toBeDisabled()
    // arama süzer
    await user.type(within(alan).getByRole('textbox', { name: 'Satınalmacı adı ara' }), 'soz')
    expect(within(alan).queryByTestId('satinalmaci-secenek-EKAYA')).toBeNull()
    await user.clear(within(alan).getByRole('textbox', { name: 'Satınalmacı adı ara' }))
    await user.click(within(alan).getByTestId('satinalmaci-secenek-EKAYA'))
    await user.click(within(alan).getByTestId('satinalmaci-secenek-SOZISIK'))
    await user.click(within(alan).getByRole('button', { name: 'Adları kaydet' }))
    await waitFor(() =>
      expect(calls.find((c) => c.path === '/api/auth/users/2' && c.method === 'PUT')?.body).toEqual({ satinalmaci_adlari: ['EKAYA', 'SOZISIK'] }),
    )
  })

  it('409: sunucunun nedeni (bağlı kullanıcı) ekranda yazar', async () => {
    const user = userEvent.setup()
    sunucu(me(), (url, init) =>
      url.pathname === '/api/auth/users/2' && init.method === 'PUT'
        ? { status: 409, body: { detail: '“EKAYA” adı Hakan Çakır kullanıcısına bağlı — bir satınalmacı adı yalnız bir kullanıcıya bağlanır' } }
        : undefined,
    )
    renderApp('/ayarlar/erisim/kullanicilar')
    const t = await screen.findByRole('grid', { name: 'Kullanıcılar' })
    await user.click(await within(t).findByRole('button', { name: 'elif' }))
    const alan = await screen.findByTestId('satinalmaci-adlari')
    await user.click(await within(alan).findByTestId('satinalmaci-secenek-EKAYA'))
    await user.click(within(alan).getByRole('button', { name: 'Adları kaydet' }))
    expect(await screen.findByText(/Hakan Çakır kullanıcısına bağlı/)).toBeInTheDocument()
  })

  // Tur 47-L (KAPI kararı): kendi adıyla süzme kişi izni istemez — ad atanınca tek satır bilgi (izinsizde de)
  it('ad atanan kullanıcıda not: Benim verilerim ile kendi siparişlerini süzebilir (kişi izni olmasa da)', async () => {
    const user = userEvent.setup()
    sunucu(me())
    renderApp('/ayarlar/erisim/kullanicilar')
    const t = await screen.findByRole('grid', { name: 'Kullanıcılar' })
    await user.click(await within(t).findByRole('button', { name: 'seda' }))
    const alan = await screen.findByTestId('satinalmaci-adlari')
    expect(within(alan).queryByTestId('satinalmaci-benim-notu')).toBeNull()        // ad yok → not yok
    await user.click(await within(alan).findByTestId('satinalmaci-secenek-EKAYA'))
    const not = await within(alan).findByTestId('satinalmaci-benim-notu')
    expect(not).toHaveTextContent('Bu kullanıcı Benim verilerim ile kendi siparişlerini süzebilir')
    expect(not).toHaveTextContent('başka satınalmacıların verisi profilinde kapalı')
    expect(screen.queryByText(/ad tanımlansa da/)).toBeNull()
  })

  it('benzer ad kuralı: kişinin adındaki ≥3 harfli parça (aksansız, büyük/küçük harf duyarsız)', () => {
    expect(benzerMi(['elif', 'Elif Kaya'], 'EKAYA')).toBe(true)
    expect(benzerMi(['hakan', 'Hakan Çakır'], 'H.CAKIR')).toBe(true)
    expect(benzerMi(['elif', 'Elif Kaya'], 'HCAKIR')).toBe(false)
    expect(benzerMi(['al'], 'ALI')).toBe(false)
  })
})

describe('Profil menüsü · Satınalmacı adım (salt okunur)', () => {
  it('kişi izni + ad: adlar kilitli, düzenleme denetimi yok', async () => {
    const user = userEvent.setup()
    sunucu(me({ satinalmaci_adlari: ['EKAYA', 'E.KAYA'] }))
    renderApp('/ozet')
    await user.click(await screen.findByRole('button', { name: /Kullanıcı menüsü/ }))
    const k = await screen.findByTestId('satinalmaci-adim')
    expect(k).toHaveTextContent('Satınalmacı adım')
    expect(k).toHaveTextContent('EKAYA')
    expect(k).toHaveTextContent('E.KAYA')
    expect(within(k).queryByRole('textbox')).toBeNull()
    expect(within(k).queryByRole('checkbox')).toBeNull()
  })

  it('kişi izni + ad tanımsız: neden ve kime iletileceği', async () => {
    const user = userEvent.setup()
    sunucu(me({ satinalmaci_adlari: [] }))
    renderApp('/ozet')
    await user.click(await screen.findByRole('button', { name: /Kullanıcı menüsü/ }))
    const k = await screen.findByTestId('satinalmaci-adim')
    expect(k).toHaveTextContent('tanımsız')
    expect(k).toHaveTextContent('Profilinizde satınalmacı adı tanımlı değil — yöneticinize iletin (Deneme Yonetici).')
  })

  it('kişi izni yok + ad yok: alan hiç yok', async () => {
    const user = userEvent.setup()
    sunucu(me({ kisi_izni: false, satinalmaci_adlari: [] }))
    renderApp('/ozet')
    await user.click(await screen.findByRole('button', { name: /Kullanıcı menüsü/ }))
    await screen.findByRole('button', { name: 'Şifremi değiştir' })
    expect(screen.queryByTestId('satinalmaci-adim')).toBeNull()
  })

  it('Tur 47-L: kişi izni yok + kendi adı var → kendi adını salt okunur görür', async () => {
    const user = userEvent.setup()
    sunucu(me({ kisi_izni: false, satinalmaci_adlari: ['EKAYA'] }))
    renderApp('/ozet')
    await user.click(await screen.findByRole('button', { name: /Kullanıcı menüsü/ }))
    expect(await screen.findByTestId('satinalmaci-adim')).toHaveTextContent('EKAYA')
  })
})
