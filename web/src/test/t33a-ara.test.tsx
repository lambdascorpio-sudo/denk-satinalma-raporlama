import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler } from './harness'
import { bitisik, sorguMetni } from '../pages/mobil/MobilAra'
import { createQueryClient } from '../api/query'
import { logout, yerelSahipDenetle } from '../auth/session'

/** Tur 33-A — kapsamlı Ara ekranı: etiket çipi, tamamlama, klavye, gruplu sonuç + vurgu, boş durum, son aramalar.
 *  Sunucu yanıtları UYDURMA; eşleşme mantığı sunucudadır (tests/test_t33a_arama.py), burada yalnız arayüz. */
const ETIKETLER = [
  { tur: 'tedarikci', ad: 'Tedarikçi', yazimlar: ['tedarikçi', 'ted', 'supplier', 'vendor'] },
  { tur: 'urun', ad: 'Ürün', yazimlar: ['ürün', 'malzeme', 'stok', 'product', 'item', 'kod'] },
  { tur: 'ekran', ad: 'Ekran', yazimlar: ['ekran', 'sayfa', 'analiz', 'rapor'] },
]
const bos = (q: string) => ({ q, terimler: [], gruplar: [], oneriler: [], etiketler: ETIKETLER })
const GRUPLAR = [
  {
    tur: 'tedarikci', ad: 'Tedarikçi', toplam: 12, suzgecli: false, tumu: { rota: '/tedarikciler', sorgu: { ara: 'çam' } },
    sonuclar: [{ kimlik: 45, baslik: 'Çamkıya Ltd', alt: 'Kod T-1 · 3 sipariş', parcalar: [{ metin: 'Çam', vurgu: true }, { metin: 'kıya Ltd', vurgu: false }], hedef: { cekmece: { kind: 'tedarikci', id: 45 } } }],
  },
  {
    tur: 'ekran', ad: 'Ekran', toplam: 1, suzgecli: false, tumu: null,
    sonuclar: [{ kimlik: 'fiyat', baslik: 'Fiyat', alt: 'Analizler', parcalar: [{ metin: 'Fiyat', vurgu: true }], hedef: { rota: '/analizler/fiyat', sorgu: {} } }],
  },
]

function sunucu(gruplar = GRUPLAR): { calls: { path: string; search: string }[] } {
  const h: Handler = (url) => {
    switch (url.pathname) {
      case '/api/auth/me':
        return { status: 200, body: ADMIN }
      case '/api/analytics/companies':
        return { status: 200, body: COMPANIES }
      case '/api/suppliers/45':
        return { status: 200, body: { supplier: { id: 45, name: 'Çamkıya Ltd' }, company_breakdown: [], top_products: [], monthly_trend: [] } }
      case '/api/ara': {
        const q = url.searchParams.get('q') ?? ''
        if (!q) return { status: 200, body: bos('') }
        if (/yok/.test(q)) return { status: 200, body: bos(q) }
        return { status: 200, body: { ...bos(q), gruplar } }
      }
    }
    return undefined
  }
  return mockServer(h)
}

afterEach(() => {
  vi.unstubAllGlobals()
  window.localStorage.clear()
})

describe('Ara yardımcıları', () => {
  it('katlama sunucunun kuralıyla aynı: Türkçe/ASCII/büyük-küçük/noktalama', () => {
    expect(bitisik('Çamkıya')).toBe('camkiya')
    expect(bitisik('ÇAMKIYA')).toBe('camkiya')
    expect(bitisik('camkıya')).toBe('camkiya')
    expect(bitisik('İSTANBUL')).toBe('istanbul')
    expect(bitisik('PO-0012')).toBe('po0012')
  })
  it('sorgu: çipler + etiketli yazılan, virgülle', () => {
    expect(sorguMetni([{ tur: 'tedarikci', deger: 'artuyd' }, { tur: null, deger: 'x1' }], 'urun', ' çam ')).toBe('tedarikci: artuyd, x1, urun: çam')
    expect(sorguMetni([], null, '  ')).toBe('')
  })
})

describe('Ara ekranı', () => {
  it('etiket yazınca çipe döner, virgül terimi çipe çevirir, × kaldırır; sorgu sunucuya etiketli gider', async () => {
    const { calls } = sunucu()
    renderApp('/ara')
    const kutu = await screen.findByTestId('ara-kutu')
    await waitFor(() => expect(calls.some((c) => c.path === '/api/ara')).toBe(true))      // etiket listesi
    fireEvent.change(kutu, { target: { value: 'tedarikçi: artuyd, ürün: çam' } })
    expect(await screen.findByTestId('ara-etiket')).toHaveTextContent('Ürün:')
    expect(kutu).toHaveValue('çam')
    const cipler = screen.getByTestId('ara-cipler')
    expect(cipler).toHaveTextContent('Tedarikçi')
    expect(cipler).toHaveTextContent('artuyd')
    await waitFor(() => expect(calls.some((c) => c.path === '/api/ara' && new URLSearchParams(c.search).get('q') === 'tedarikci: artuyd, urun: çam')).toBe(true))
    fireEvent.click(within(cipler).getByRole('button', { name: /kaldır/ }))
    expect(screen.queryByTestId('ara-cipler')).toBeNull()
    // Backspace boş kutuda etiket çipini kaldırır
    fireEvent.change(kutu, { target: { value: '' } })
    fireEvent.keyDown(kutu, { key: 'Backspace' })
    expect(screen.queryByTestId('ara-etiket')).toBeNull()
  })

  it('etiket otomatik tamamlama: "ted" → Tedarikçi önerisi, tıklanınca çip', async () => {
    sunucu()
    renderApp('/ara')
    const kutu = await screen.findByTestId('ara-kutu')
    await waitFor(() => expect(screen.getByTestId('ara-kutu')).toBeInTheDocument())
    fireEvent.change(kutu, { target: { value: 'ted' } })
    const oneri = await screen.findByTestId('ara-oneriler')
    fireEvent.click(within(oneri).getByRole('option', { name: /Tedarikçi/ }))
    expect(screen.getByTestId('ara-etiket')).toHaveTextContent('Tedarikçi:')
    expect(kutu).toHaveValue('')
  })

  it('gruplar: başlık + toplam + "tümünü gör"; vurgu; tıklama çekmece açar / ekrana gider; Enter ilk sonucu açar', async () => {
    sunucu()
    renderApp('/ara')
    const kutu = await screen.findByTestId('ara-kutu')
    fireEvent.change(kutu, { target: { value: 'çam' } })
    const ted = await screen.findByTestId('ara-tedarikci')
    expect(ted).toHaveTextContent('Tedarikçi · 12 · ilk 1')
    expect(within(ted).getByText('Çam', { selector: 'strong' })).toBeInTheDocument()
    fireEvent.click(within(ted).getByRole('button', { name: /Tümünü gör/ }))
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/tedarikciler?ara=%C3%A7am'))
  })

  it('Enter ilk sonucu açar (çekmece) ve son aramalara yazar; ekran sonucu rotaya gider', async () => {
    sunucu()
    renderApp('/ara')
    const kutu = await screen.findByTestId('ara-kutu')
    fireEvent.change(kutu, { target: { value: 'çam' } })
    await screen.findByTestId('ara-tedarikci')
    fireEvent.keyDown(kutu, { key: 'Enter' })
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('cekmece=tedarikci'))
    expect(JSON.parse(window.localStorage.getItem('denk.ara.son.admin') ?? '[]')).toEqual(['çam'])
    fireEvent.click(within(screen.getByTestId('ara-ekran')).getByRole('button', { name: /Fiyat/ }))
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/analizler/fiyat'))
  })

  it('klavye: ↓ sonuca geçer, ↑ kutuya döner; Esc kutuyu temizler', async () => {
    sunucu()
    renderApp('/ara')
    const kutu = await screen.findByTestId('ara-kutu')
    fireEvent.change(kutu, { target: { value: 'çam' } })
    const ted = await screen.findByTestId('ara-tedarikci')
    fireEvent.keyDown(kutu, { key: 'ArrowDown' })
    const ilk = within(ted).getAllByRole('button')[0]
    expect(document.activeElement).toBe(ilk)
    fireEvent.keyDown(ilk as Element, { key: 'ArrowUp' })
    expect(document.activeElement).toBe(kutu)
    fireEvent.keyDown(kutu, { key: 'Escape' })
    expect(kutu).toHaveValue('')
  })

  it('sonuçsuz: tek satır öneri + (i) içinde etiket listesi; son aramalar boş kutuda görünür', async () => {
    window.localStorage.setItem('denk.ara.son.admin', JSON.stringify(['ürün: kağıt']))
    sunucu()
    renderApp('/ara')
    expect(await screen.findByTestId('ara-sonlar')).toHaveTextContent('ürün: kağıt')
    fireEvent.change(await screen.findByTestId('ara-kutu'), { target: { value: 'yokyok' } })
    const b = await screen.findByTestId('ara-bos')
    expect(b).toHaveTextContent('Şunu deneyin')
    expect(within(b).getByRole('button', { name: 'Arama etiketleri' })).toBeInTheDocument()
  })
})

describe('Tur 33-B: son aramalar kullanıcıya özel (paylaşılan tarayıcı)', () => {
  it('cihazın sahibi değişince önceki kullanıcının son aramaları silinir; aynı kullanıcıda kalır', () => {
    yerelSahipDenetle(1)
    window.localStorage.setItem('denk.ara.son.admin', JSON.stringify(['gizli terim']))
    window.localStorage.setItem('denk.tema', 'koyu')
    yerelSahipDenetle(1)
    expect(window.localStorage.getItem('denk.ara.son.admin')).not.toBeNull()
    yerelSahipDenetle(2)
    expect(window.localStorage.getItem('denk.ara.son.admin')).toBeNull()
    expect(window.localStorage.getItem('denk.tema')).toBe('koyu')            // kullanıcıya özel olmayan kayıt kalır
  })

  it('kabuk açılınca sahip denetlenir: başka kullanıcının son aramaları ekrana gelmez', async () => {
    window.localStorage.setItem('denk.yerel.sahip', '99')
    window.localStorage.setItem('denk.ara.son.admin', JSON.stringify(['başkasının araması']))
    sunucu()
    renderApp('/ara')
    await screen.findByTestId('ara-kutu')
    await waitFor(() => expect(window.localStorage.getItem('denk.ara.son.admin')).toBeNull())
    expect(screen.queryByTestId('ara-sonlar')).not.toBeInTheDocument()
    expect(window.localStorage.getItem('denk.yerel.sahip')).toBe(String(ADMIN.id))
  })

  it('çıkışta (logout) son aramalar silinir — sunucu yanıtı hata olsa bile', async () => {
    window.localStorage.setItem('denk.ara.son.admin', JSON.stringify(['çam']))
    window.localStorage.setItem('denk.yerel.sahip', '1')
    mockServer(() => ({ status: 500, body: { detail: 'x' } }))
    await logout(createQueryClient()).catch(() => undefined)
    expect(window.localStorage.getItem('denk.ara.son.admin')).toBeNull()
    expect(window.localStorage.getItem('denk.yerel.sahip')).toBeNull()
  })
})
