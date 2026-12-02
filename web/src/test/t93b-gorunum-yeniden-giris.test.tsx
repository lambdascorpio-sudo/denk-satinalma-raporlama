/**
 * Tur 93-B (karar: "kayıt ettiğim sütun listesi sayfaya her girdiğimde başa dönüyor"): varsayılan / son açılan tablo
 * görünümü sayfaya UYGULAMA İÇİNDEN yeniden girince (bileşen sökülüp takılır, katalog ve görünüm listesi önbellekte)
 * sütunlarıyla gelir. Sütun kataloğu gecikmeli gelse de görünüm uygulanır.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, useLocation, useNavigate } from 'react-router'
import { QueryClientProvider } from '@tanstack/react-query'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler } from './harness'
import { createQueryClient } from '../api/query'
import { useTabloAdresi, useTabloGorunumleri } from '../pages/satinalma/tabloFiltreBag'
import type { Katalog } from '../ui/tabloKurali'

const sut = (anahtar: string, varsayilan: boolean) => ({ anahtar, ad: anahtar.toUpperCase(), grup: 'g', tur: 'metin', varsayilan_gorunur: varsayilan, filtrelenir: true, siralanir: true, veri_yok: false })

interface Sayfa {
  ad: string
  yol: string
  tablo: string
  katalog: string[]
  /** kaydedilen (çözülmüş) sütun listesi — yerel sütunlar dahil, ekranın kaydettiği biçimde */
  sutunlar: string[]
}

const SAYFALAR: Sayfa[] = [
  { ad: 'Tedarikçiler', yol: '/tedarikciler', tablo: 'tedarikciler', katalog: ['tedarikci_adi', 'siparis_sayisi', 'tutar_try', 'sehir'], sutunlar: ['yerel_pay', 'tedarikci_adi', 'sehir', 'tutar_try'] },
  { ad: 'Siparişler', yol: '/siparisler', tablo: 'siparisler', katalog: ['siparis_no', 'siparis_tarihi', 'tedarikci_adi', 'tutar_try', 'sehir'], sutunlar: ['siparis_no', 'sehir', 'tedarikci_adi', 'yerel_durum'] },
]

function katalog(s: Sayfa) {
  return { tablo: s.tablo, gruplar: [{ anahtar: 'g', ad: 'Genel' }], sutunlar: s.katalog.map((a) => sut(a, a !== 'sehir')) }
}

function gorunum(s: Sayfa) {
  return { id: 41, name: 'Benim Düzenim', screen: `tablo-${s.tablo}`, mine: true, owner: null, state: { tablo: s.tablo, tf: [], siralama: null, sutunlar: s.sutunlar, varsayilan: true, yildiz: false } }
}

function handler(s: Sayfa): Handler {
  return (url, init) => {
    const p = url.pathname
    if (p === '/api/auth/me') return { status: 200, body: ADMIN }
    if (p === '/api/analytics/companies') return { status: 200, body: COMPANIES }
    if (p === `/api/tablolar/${s.tablo}/sutunlar`) return { status: 200, body: katalog(s) }
    if (p === '/api/views' && init.method === 'GET') return { status: 200, body: [gorunum(s)] }
    return { status: 200, body: {} }
  }
}

/** Katalog yanıtı `ac()` çağrılana kadar bekletilir (sütun tanımları gecikmeli gelir). */
function kataloguGeciktir(fetchMock: (i: RequestInfo | URL, init?: RequestInit) => Promise<Response>) {
  let ac!: () => void
  const kapi = new Promise<void>((r) => (ac = r))
  vi.stubGlobal('fetch', async (i: RequestInfo | URL, init?: RequestInit) => {
    if (/\/api\/tablolar\/[^/]+\/sutunlar/.test(String(i))) await kapi
    return fetchMock(i, init)
  })
  return ac
}

const konum = () => screen.getByTestId('location').textContent ?? ''
const parametre = (k: string) => new URLSearchParams(konum().split('?')[1] ?? '').get(k)
const bag = (onek: string) => screen.getAllByRole('link').find((a) => a.getAttribute('href')?.startsWith(onek))!

afterEach(() => {
  localStorage.clear()
  vi.unstubAllGlobals()
})

describe.each(SAYFALAR)('Tur 93-B — $ad: kaydedilen tablo görünümü sayfaya her girişte gelir', (s) => {
  const beklenen = s.sutunlar.join(',')

  it('ilk giriş, sütun kataloğu gecikmeli: varsayılan görünüm sütunlarıyla açılır', async () => {
    const { fetchMock } = mockServer(handler(s))
    const ac = kataloguGeciktir(fetchMock)
    renderApp(s.yol)
    await screen.findByTestId('location')
    await new Promise((r) => setTimeout(r, 50))
    ac()
    await waitFor(() => expect(parametre('tg')).toBe('41'))
    expect(parametre('sutunlar')).toBe(beklenen)
  })

  it('başka sayfaya gidip menüden dönünce (bileşen yeniden takılır, önbellekli) görünüm sütunlarıyla yeniden uygulanır', async () => {
    mockServer(handler(s))
    renderApp(s.yol)
    await waitFor(() => expect(parametre('sutunlar')).toBe(beklenen))
    fireEvent.click(bag('/ozet'))
    await waitFor(() => expect(konum().startsWith('/ozet')).toBe(true))
    expect(parametre('tg')).toBeNull()
    fireEvent.click(bag(s.yol))
    await waitFor(() => expect(konum().startsWith(s.yol)).toBe(true))
    await waitFor(() => expect(parametre('tg')).toBe('41'))
    expect(parametre('sutunlar')).toBe(beklenen)
    // menü düğmesi görünüm adını taşır ve değişiklik noktası yok (kaydedilen = ekrandaki)
    const dugme = screen.getByRole('button', { name: 'Görünüm' })
    expect(dugme).toHaveAttribute('title', 'Görünüm: Benim Düzenim')
    expect(dugme.querySelector('.dui-tf-gorunum__nokta')).toBeNull()
  })
})

describe.each(SAYFALAR)('Tur 93-B — $ad: süzgeçli bağlantıyla (yalnız tf) giriş', (s) => {
  const gorunumSuzgecli = () => ({ ...gorunum(s), state: { ...gorunum(s).state, tf: ['sehir:in:Bursa'], siralama: 'tutar_try:desc' } })
  const h: Handler = (url, init) => (url.pathname === '/api/views' && init.method === 'GET' ? { status: 200, body: [gorunumSuzgecli()] } : handler(s)(url, init))
  const tumParam = (k: string) => new URLSearchParams(konum().split('?')[1] ?? '').getAll(k)

  it('varsayılan görünümün sütunları + sıralaması uygulanır; süzgeç bağlantınınki kalır, görünümünki eklenmez; düğmede ad + nokta', async () => {
    mockServer(h)
    renderApp(`${s.yol}?tf=${encodeURIComponent('tedarikci_adi:in:Kuzey')}`)
    await waitFor(() => expect(parametre('tg')).toBe('41'))
    expect(parametre('sutunlar')).toBe(s.sutunlar.join(','))
    expect(tumParam('tf')).toEqual(['tedarikci_adi:in:Kuzey'])
    expect(parametre('siralama')).toBe('tutar_try:desc')
    const dugme = await screen.findByRole('button', { name: 'Görünüm' })
    expect(dugme).toHaveAttribute('title', 'Görünüm: Benim Düzenim')
    expect(dugme.querySelector('.dui-tf-gorunum__nokta')).not.toBeNull()
  })

  it('adreste sıralama varsa o kalır; adreste sütunlar varsa görünüm hiç uygulanmaz', async () => {
    mockServer(h)
    const { unmount } = renderApp(`${s.yol}?tf=${encodeURIComponent('tedarikci_adi:in:Kuzey')}&siralama=${encodeURIComponent('tedarikci_adi:asc')}`)
    await waitFor(() => expect(parametre('tg')).toBe('41'))
    expect(parametre('siralama')).toBe('tedarikci_adi:asc')
    unmount()
    renderApp(`${s.yol}?tf=${encodeURIComponent('tedarikci_adi:in:Kuzey')}&sutunlar=${s.sutunlar[0]}`)
    await new Promise((r) => setTimeout(r, 300))
    expect(parametre('tg')).toBeNull()
    expect(parametre('sutunlar')).toBe(s.sutunlar[0])
  })
})

describe('Tur 93-B — sayfa içinde tablo gizlenip geri gelince (bileşen sökülmez) görünüm yeniden kurulur', () => {
  const s = SAYFALAR[1]!
  const kalemKatalogu = { tablo: 'kalemler', gruplar: [{ anahtar: 'g', ad: 'Genel' }], sutunlar: ['siparis_no', 'tutar_try'].map((a) => sut(a, true)) }

  it('Siparişler › Kalem → Sipariş: kök neden — sekme değişimi tablo adresini siler, varsayılan görünüm sütunlarıyla geri gelir', async () => {
    const h = handler(s)
    mockServer((url, init) => (url.pathname === '/api/tablolar/kalemler/sutunlar' ? { status: 200, body: kalemKatalogu } : h(url, init)))
    renderApp(s.yol)
    await waitFor(() => expect(parametre('sutunlar')).toBe(s.sutunlar.join(',')))
    fireEvent.click(await screen.findByRole('radio', { name: 'Kalem' }))
    await waitFor(() => expect(parametre('gorunum')).toBe('kalem'))
    expect(parametre('tg')).toBeNull()
    fireEvent.click(screen.getByRole('radio', { name: 'Sipariş' }))
    await waitFor(() => expect(parametre('gorunum')).toBeNull())
    await waitFor(() => expect(parametre('tg')).toBe('41'))
    expect(parametre('sutunlar')).toBe(s.sutunlar.join(','))
  })

  it('"Tüm …" seçilince tablo görünürken varsayılan görünüm geri yazılmaz', async () => {
    mockServer(handler(s))
    renderApp(s.yol)
    await waitFor(() => expect(parametre('tg')).toBe('41'))
    fireEvent.click(screen.getByRole('button', { name: 'Görünüm' }))
    fireEvent.click(screen.getByRole('menuitem', { name: /^Tüm / }))
    await waitFor(() => expect(parametre('tg')).toBeNull())
    // tablo görünürken (aynı yaşam) açılış kuralı yeniden işlemez: "Tüm" kalır
    await new Promise((r) => setTimeout(r, 50))
    expect(parametre('tg')).toBeNull()
    expect(parametre('sutunlar')).toBeNull()
  })
})

// ── Sayfa AÇIKKEN aynı sayfaya süzgeçli gezinme (çekmecenin "Tümü · filtreyle" bağlantısı): bileşen sökülmez ──
const KANCA_KATALOG: Katalog = {
  tablo: 'siparisler',
  gruplar: [{ anahtar: 'g', ad: 'Genel' }],
  sutunlar: ['siparis_no', 'siparis_tarihi', 'tedarikci_adi', 'sehir'].map((anahtar) => ({ anahtar, ad: anahtar, grup: 'g', tur: 'metin' as const, varsayilanGorunur: anahtar !== 'sehir', filtrelenir: true, siralanir: true, veriYok: false })),
}
const KANCA_GORUNUM = { id: 41, name: 'Benim Düzenim', screen: 'tablo-siparisler', mine: true, owner: null, state: { tablo: 'siparisler', tf: [], siralama: null, sutunlar: ['siparis_no', 'sehir', 'tedarikci_adi'], varsayilan: true, yildiz: false } }

function KancaSayfasi() {
  const adres = useTabloAdresi(KANCA_KATALOG)
  const g = useTabloGorunumleri({ tablo: 'siparisler', katalog: KANCA_KATALOG, adres, siralama: null, setSiralama: () => {}, siralamaParam: 'siralama' })
  const git = useNavigate()
  const loc = useLocation()
  return (
    <>
      <output data-testid="location">{loc.pathname + loc.search}</output>
      <button onClick={() => git({ pathname: '/siparisler', search: `?tf=${encodeURIComponent('tedarikci_adi:in:Kuzey')}` })}>cekmece-bagi</button>
      <button onClick={() => adres.setFiltreler([{ anahtar: 'sehir', op: 'in', degerler: ['Bursa'] }])}>kendi-suzgec</button>
      <button onClick={() => g.onAc(null)}>tum</button>
      <button onClick={() => git(-1)}>geri</button>
    </>
  )
}

function kancaCiz() {
  mockServer((url, init) => (url.pathname === '/api/views' && init.method === 'GET' ? { status: 200, body: [KANCA_GORUNUM] } : { status: 200, body: {} }))
  const qc = createQueryClient()
  qc.setDefaultOptions({ queries: { ...qc.getDefaultOptions().queries, retry: false } })
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={['/siparisler']}>
        <KancaSayfasi />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}
const BEKLENEN = 'siparis_no,sehir,tedarikci_adi'
const tfler = () => new URLSearchParams(konum().split('?')[1] ?? '').getAll('tf')

describe('Tur 93-B — sayfa açıkken aynı sayfaya süzgeçli gezinme', () => {
  it('çekmece bağlantısı (tg/sütunlarsız tf) → görünümün sütunları gelir, süzgeç bağlantınınki', async () => {
    kancaCiz()
    await waitFor(() => expect(parametre('sutunlar')).toBe(BEKLENEN))
    fireEvent.click(screen.getByText('cekmece-bagi'))
    await waitFor(() => expect(parametre('tg')).toBe('41'))
    expect(parametre('sutunlar')).toBe(BEKLENEN)
    expect(tfler()).toEqual(['tedarikci_adi:in:Kuzey'])
  })

  it('"Tüm …" seçimi ve kullanıcının kendi süzgeci görünümü geri yazmaz; geri tuşu da yazmaz', async () => {
    kancaCiz()
    await waitFor(() => expect(parametre('tg')).toBe('41'))
    fireEvent.click(screen.getByText('tum'))
    await waitFor(() => expect(parametre('tg')).toBeNull())
    fireEvent.click(screen.getByText('kendi-suzgec'))
    await waitFor(() => expect(tfler()).toEqual(['sehir:in:Bursa']))
    await new Promise((r) => setTimeout(r, 50))
    expect(parametre('tg')).toBeNull()
    expect(parametre('sutunlar')).toBeNull()
    fireEvent.click(screen.getByText('geri'))
    await waitFor(() => expect(tfler()).toEqual([]))
    await new Promise((r) => setTimeout(r, 50))
    expect(parametre('tg')).toBeNull()
    expect(parametre('sutunlar')).toBeNull()
  })
})
