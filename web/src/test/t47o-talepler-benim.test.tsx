/**
 * Tur 47-O — (1) Talepler kendi ekran anahtarıyla (`talepler`; KAPI kararı, karar 2026-10-12 "tüm sayfalar kullanıcı
 * bazlı" Mesaj 30 karar 12'yi ezer): kapalı profilde menüde yok, adres kapalı ekran der; Siparişler ↔ Talepler bağımsız.
 * (2) "Benim verilerim" süzgeç çubuğu ve kapsam satırında kişi iznine bağlı değil (47-L kuralı: kendi adı tanımlıysa
 * izin gerekmez) — izinsiz kullanıcıda Özet kısayolu çizilir, "Benim" çipi tanınır. Fixture UYDURMA.
 */
import { describe, expect, it } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import { ADMIN, happyHandler, mockServer, renderApp, type Handler } from './harness'
import { YOL_EKRAN, yolAcik } from '../auth/yetki'
import type { Me } from '../auth/session'

function me(ekranlar: string[]) {
  return {
    id: 7, username: 'izleyici', role: 'viewer', must_change_password: false,
    profil: { id: 9, ad: 'Uyd izleyici', tur: 'normal', yonetici: false },
    ekranlar, ozel_anahtarlar: ['export.excel'], kapsam_kisitli: false, kapsam_surumu: 'o47', onizleme: null,
  }
}

function ekranSunucu(body: unknown): Handler {
  return (url, init) => {
    if (url.pathname === '/api/auth/me') return { status: 200, body }
    if (url.pathname === '/api/talepler/') return { status: 200, body: { total: 0, page: 1, page_size: 200, data: [], basis: {} } }
    return happyHandler(url, init)
  }
}

const linkAdlari = () => screen.queryAllByRole('link').map((a) => a.textContent?.trim() ?? '')

describe('Talepler ekran anahtarı (Tur 47-O)', () => {
  it('yol tablosu: /talepler → talepler (Siparişler anahtarı değil)', () => {
    expect(YOL_EKRAN.talepler).toBe('talepler')
    const m = { ...me(['siparisler']), ekranlar: ['siparisler'] } as unknown as Me
    expect(yolAcik(m, '/talepler')).toBe(false)
    expect(yolAcik(m, '/siparisler')).toBe(true)
  })

  it('kapalı profil: menüde Talepler yok (Siparişler var), adres "Bu ekran profilinize açık değil"', async () => {
    mockServer(ekranSunucu(me(['ozet', 'siparisler'])))
    renderApp('/talepler')
    expect(await screen.findByTestId('ekran-kapali')).toHaveTextContent('Bu ekran profilinize açık değil')
    await screen.findByRole('navigation', { name: 'Ana gezinme' })
    expect(linkAdlari().some((a) => a.startsWith('Siparişler'))).toBe(true)
    expect(linkAdlari().some((a) => a.startsWith('Talepler'))).toBe(false)
  })

  it('bağımsız: yalnız Talepler açık → menüde Talepler var, Siparişler yok; sayfa açılır', async () => {
    mockServer(ekranSunucu(me(['talepler'])))
    renderApp('/talepler')
    await screen.findByRole('navigation', { name: 'Ana gezinme' })
    expect(linkAdlari().some((a) => a.startsWith('Talepler'))).toBe(true)
    expect(linkAdlari().some((a) => a.startsWith('Siparişler'))).toBe(false)
    expect(screen.queryByTestId('ekran-kapali')).toBeNull()
  })
})

// ── Benim verilerim: kişi izni yok + kendi adı var ──────────────────────────────────────────────────────────────
const BENIM = 'satinalmaci:EKAYA|E.KAYA'
const IZINSIZ = { ...ADMIN, username: 'seda', kisi_izni: false, satinalmaci_adlari: ['EKAYA', 'E.KAYA'] }
const ALANLAR = {
  fields: [
    { field: 'evrak_tipi', label: 'Sipariş tipi', group: 'taninan', level: 'siparis', unit: 'sipariş', filled: 2241, total: 2241, pct: 100, distinct_values: 3, tur: 'liste' },
  ],
  hidden_empty: [],
}

function benimSunucu(kisi: Record<string, unknown>): Handler {
  return (url, init) => {
    switch (url.pathname) {
      case '/api/auth/me':
        return { status: 200, body: kisi }
      case '/api/filters/fields':
        return { status: 200, body: ALANLAR }
      case '/api/filters/count': {
        const f = url.searchParams.getAll('f')
        const n = f.join('&') === BENIM ? 318 : 2241
        return {
          status: 200,
          body: {
            orders: n, base_orders: 2241, without: [],
            filters: f.map((x) => ({ field: 'satinalmaci', label: 'Satınalmacı', values: [], value_labels: [], empty: false, text: x, level: 'siparis' })),
          },
        }
      }
      case '/api/analytics/monthly-trend':
        return { status: 200, body: [] }
      case '/api/views':
        return { status: 200, body: [] }
    }
    return happyHandler(url, init)
  }
}

describe('Benim verilerim kişi iznisiz (Tur 47-O, 47-L kuralı)', () => {
  it('izinsiz + kendi adı: Özet süzgeç şeridinde kısayol var, gözüyle yok', async () => {
    mockServer(benimSunucu(IZINSIZ))
    renderApp('/ozet')
    await screen.findByTestId('kpi-list')
    // Tur 48-K: ayrı kapsam satırı yok — kısayol süzgeç şeridinde (süzgeçsiz de)
    expect(screen.queryByTestId('kapsam-satiri')).toBeNull()
    const serit = await screen.findByRole('group', { name: 'Genel filtre' })
    expect(await within(serit).findByRole('button', { name: /^Benim verilerim/ })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Bir satınalmacının gözüyle/ })).toBeNull()
  })

  it('izinsiz + kendi adı: kendi adlarıyla süzgeç "Benim verilerim" çipi ve kısayolda "açık" olarak tanınır', async () => {
    mockServer(benimSunucu(IZINSIZ))
    renderApp(`/ozet?f=${encodeURIComponent(BENIM)}`)
    await screen.findByTestId('kpi-list')
    const bar = screen.getByRole('group', { name: 'Genel filtre' })
    expect(await within(bar).findByRole('button', { name: 'Benim verilerim: EKAYA +1' })).toBeInTheDocument()
    // Özet kısayolu seçimi kendi adları olarak tanır (izinsizde önceden adlar [] sayılıyordu → kısayol yoktu): açıkken
    // kısayol düğmesi çizilmez (Tur 48-K: çip ve kişi bandı söylüyor)
    expect(await screen.findByTestId('kisi-bandi')).toBeInTheDocument()
    await waitFor(() => expect(within(bar).queryByRole('button', { name: /^Benim verilerim ·/ })).toBeNull())
    expect(within(bar).queryByRole('button', { name: /^Benim verilerim$/ })).toBeNull()
  })

  it('izinsiz + ad tanımsız: kısayol yok (eski kural)', async () => {
    mockServer(benimSunucu({ ...IZINSIZ, satinalmaci_adlari: [] }))
    renderApp('/ozet')
    await screen.findByTestId('kpi-list')
    expect(screen.queryByTestId('kapsam-satiri')).toBeNull()
    // süzgeç ve kısayol yoksa şerit de açılmaz (boş şerit yok)
    expect(screen.queryByRole('group', { name: 'Genel filtre' })).toBeNull()
    expect(screen.queryByRole('button', { name: /^Benim verilerim/ })).toBeNull()
  })
})
