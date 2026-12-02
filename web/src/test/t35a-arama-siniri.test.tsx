/**
 * Tur 35-A — liste arama kutuları sınırı (Siparişler / Tedarikçiler / Ürünler / Teklifler). Sunucu kuralı aynen
 * (app/services/arama.py: en çok 500 karakter, en çok 20 virgüllü terim → 422). Arayüz: kutu 500 karakterde durur,
 * 20 terimi aşan yazım sunucuya gitmez ve tek satır uyarı verir; 422 gelirse genel hata yerine anlaşılır mesaj.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor } from '@testing-library/react'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler } from './harness'
import { aramaSiniriMetni, aramaTerimSayisi } from '../components/ErrorBox'

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

const terimler = (n: number) => Array.from({ length: n }, (_, i) => `t${i}`).join(', ')
const SAYFALAR = [
  { yol: '/siparisler', kutu: 'Siparişlerde ara' },
  { yol: '/tedarikciler', kutu: 'Tedarikçilerde ara' },
  { yol: '/urunler', kutu: 'Ürünlerde ara' },
  { yol: '/teklifler', kutu: 'Teklif ara' },
] as const

/** Sunucunun sınır kuralı: `search` 20 terimi ya da 500 karakteri aşarsa 422 (gerçek sunucu metniyle). */
const sinirli: Handler = (url) => {
  const s = url.searchParams.get('search')
  if (s !== null) {
    if (s.length > 500) return { status: 422, body: { detail: 'Arama en çok 500 karakter olabilir.' } }
    const n = s.split(/[,;]/).filter((p) => p.trim()).length
    if (n > 20) return { status: 422, body: { detail: `En çok 20 arama terimi yazılabilir (${n} yazıldı).` } }
  }
  switch (url.pathname) {
    case '/api/auth/me':
      return { status: 200, body: ADMIN }
    case '/api/analytics/companies':
      return { status: 200, body: COMPANIES }
  }
  return undefined
}

describe('sayaç (sunucuyla aynı ayrıştırma)', () => {
  it('virgül ve noktalı virgül ayırır, boş parça terim sayılmaz', () => {
    expect(aramaTerimSayisi('')).toBe(0)
    expect(aramaTerimSayisi('a, b;c,, ;')).toBe(3)
    expect(aramaSiniriMetni(terimler(20))).toBeNull()
    expect(aramaSiniriMetni(terimler(21))).toBe('En fazla 20 terim — 21 yazıldı; liste son geçerli aramayla kalır.')
  })
})

describe.each(SAYFALAR)('$yol arama kutusu', ({ yol, kutu }) => {
  it('kutu 500 karakterde durur (maxLength)', async () => {
    mockServer(sinirli)
    renderApp(yol)
    const k = await screen.findByLabelText(kutu)
    expect(k).toHaveAttribute('maxLength', '500')
  })

  it('21 terim: tek satır uyarı, 21 terimli istek sunucuya GİTMEZ', async () => {
    const { calls } = mockServer(sinirli)
    renderApp(yol)
    const k = await screen.findByLabelText(kutu)
    fireEvent.change(k, { target: { value: terimler(21) } })
    expect(await screen.findByText('En fazla 20 terim — 21 yazıldı; liste son geçerli aramayla kalır.')).toBeInTheDocument()
    await new Promise((r) => setTimeout(r, 450))
    expect(calls.filter((c) => (new URLSearchParams(c.search).get('search') ?? '').split(',').length > 20)).toEqual([])
    // 20'ye inince uyarı kalkar, arama uygulanır
    fireEvent.change(k, { target: { value: terimler(20) } })
    await waitFor(() => expect(screen.queryByText(/En fazla 20 terim/)).toBeNull())
    await waitFor(() => expect(calls.some((c) => new URLSearchParams(c.search).get('search') === terimler(20))).toBe(true))
  })

  it('422 (adresten gelen 21 terim) → genel hata değil, anlaşılır sınır mesajı; "Tekrar dene" yok', async () => {
    mockServer(sinirli)
    renderApp(`${yol}?ara=${encodeURIComponent(terimler(21))}`)
    expect(await screen.findByText('Arama sınırı aşıldı')).toBeInTheDocument()
    expect(screen.getAllByText(/En çok 20 arama terimi yazılabilir \(21 yazıldı\)\. Aramayı kısaltın/).length).toBeGreaterThan(0)
    expect(screen.queryByText(/^(Siparişler|Tedarikçiler|Ürünler|Teklif grupları) alınamadı/)).toBeNull() // liste kartı; sahte sunucuda olmayan yan uçlar (karne, özet) kendi kartını gösterir
    // Mesaj 40 (Tur 52 P1): yan uçların ErrorState'i (sahte sunucuda olmayan teklif özeti) kendi "Tekrar dene"sini taşır;
    // arama sınırı kartında ve liste kartında Tekrar dene YOK
    expect(screen.queryAllByRole('button', { name: 'Tekrar dene' }).filter((b) => !b.closest('[data-testid="teklif-ozet-hata"]'))).toEqual([])
  })
})

// ── Denetim 35-A: telefon Ürünler arama kutusu da aynı sınır ve 422 kartı ────────────────────────────────────────
function telefon() {
  const eslesen = ['(max-width: 767px)', '(max-width: 1023px)', '(max-width: 1279px)']
  vi.stubGlobal('matchMedia', (q: string) => ({ matches: eslesen.includes(q), media: q, addEventListener: () => {}, removeEventListener: () => {} }))
}

describe('telefon /urunler arama kutusu', () => {
  it('kutu 500 karakterde durur; 21 terim: uyarı, istek gitmez; 20 terim uygulanır', async () => {
    telefon()
    const { calls } = mockServer(sinirli)
    renderApp('/urunler')
    const k = await screen.findByTestId('urun-ara-telefon')
    expect(k).toHaveAttribute('maxLength', '500')
    fireEvent.change(k, { target: { value: terimler(21) } })
    expect(await screen.findByText('En fazla 20 terim — 21 yazıldı; liste son geçerli aramayla kalır.')).toBeInTheDocument()
    await new Promise((r) => setTimeout(r, 450))
    expect(calls.filter((c) => (new URLSearchParams(c.search).get('search') ?? '').split(',').length > 20)).toEqual([])
    fireEvent.change(k, { target: { value: terimler(20) } })
    await waitFor(() => expect(screen.queryByText(/En fazla 20 terim/)).toBeNull())
    await waitFor(() => expect(calls.some((c) => new URLSearchParams(c.search).get('search') === terimler(20))).toBe(true))
  })

  it('422 → "Arama sınırı aşıldı" kartı, "Ürünler alınamadı" ve "Tekrar dene" yok', async () => {
    telefon()
    mockServer(sinirli)
    renderApp(`/urunler?ara=${encodeURIComponent(terimler(21))}`)
    expect(await screen.findByText('Arama sınırı aşıldı')).toBeInTheDocument()
    expect(screen.getAllByText(/En çok 20 arama terimi yazılabilir \(21 yazıldı\)\. Aramayı kısaltın/).length).toBeGreaterThan(0)
    expect(screen.queryByText('Ürünler alınamadı')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Tekrar dene' })).toBeNull()
  })
})
