/** Tur 5 F: kod sözlüğü + sütun bazlı veri yetkisi ekranları (Ayarlar) — sahte sunucu, uydurma veri. */
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { kodAdiKisa, kodMetni, parseSozlukEtiketleri } from '../pages/ayarlar/sozlukAdi'
import { firmaBasligi } from '../pages/satinalma/firmaGostergeleri'
import { nextSteps } from '../pages/VeriKapsamiPage'
import { parseCaps } from '../pages/satinalma/kapsam'
import { ADMIN, COMPANIES, mockServer, renderApp, bilgiMetni } from './harness'

afterEach(() => vi.unstubAllGlobals())

const SOZLUK = {
  fields: [
    {
      field: 'evrak_tipi',
      label: 'Evrak tipi',
      entries: [
        { code: 'K01', label: 'Yurtiçi', count: 12, in_data: true },
        { code: 'K04', label: 'Hizmet alımı', count: 0, in_data: false },
      ],
      unlabeled: [{ code: 'V45', count: 3 }],
      unlabeled_count: 1,
    },
  ],
  labels: { evrak_tipi: { K01: 'Yurtiçi', K04: 'Hizmet alımı' } },
  available_fields: [
    { field: 'evrak_tipi', label: 'Evrak tipi' },
    { field: 'odeme_yontemi', label: 'Ödeme yöntemi' },
  ],
}
const USERS = [
  { id: 1, username: 'admin', role: 'admin', is_active: 1, all_companies: true, firmalar: [], veri_yetkisi: [] },
  {
    id: 7,
    username: 'izleyici1',
    role: 'viewer',
    is_active: 1,
    all_companies: true,
    firmalar: [],
    veri_yetkisi: [{ field: 'evrak_tipi', label: 'Evrak tipi', values: [{ value: 'K01', label: 'Yurtiçi' }] }],
  },
]
const ALANLAR = {
  total_orders: 20,
  fields: [
    { field: 'evrak_tipi', label: 'Evrak tipi', empty: 2, values: [{ value: 'K01', label: 'Yurtiçi', count: 12 }, { value: 'K02', label: 'K02', count: 6 }] },
    { field: 'talep_eden', label: 'Talep eden', empty: 0, values: [{ value: 'Ali', label: 'Ali', count: 20 }] },
  ],
}

function server() {
  return mockServer((url) => {
    const p = url.pathname
    if (p === '/api/auth/me') return { status: 200, body: ADMIN }
    if (p === '/api/settings/sozluk') return { status: 200, body: SOZLUK }
    if (p === '/api/settings/sozluk/sil') return { status: 200, body: { ok: true } }
    if (p === '/api/auth/users') return { status: 200, body: USERS }
    if (p === '/api/settings/backups') return { status: 200, body: [] }
    if (p === '/api/analytics/companies') return { status: 200, body: COMPANIES }
    if (p === '/api/auth/veri-yetkisi/alanlar') return { status: 200, body: ALANLAR }
    return undefined
  })
}

describe('kod sözlüğü yardımcıları', () => {
  it('ad varsa "Ad · KOD", yoksa ham kod; kod yoksa null — kod kaybolmaz', () => {
    expect(kodMetni('Yurtiçi', 'K01')).toBe('Yurtiçi · K01')
    expect(kodMetni(null, 'V45')).toBe('V45')
    expect(kodMetni('K02', 'K02')).toBe('K02')
    expect(kodMetni('X', null)).toBeNull()
    expect(parseSozlukEtiketleri(SOZLUK)).toEqual({ evrak_tipi: { K01: 'Yurtiçi', K04: 'Hizmet alımı' } })
    expect(parseSozlukEtiketleri({ labels: { a: { k: 5 } } })).toEqual({ a: {} })
  })
})

describe('Ayarlar · Kod sözlüğü', () => {
  it('kodlar, veride yok durumu, etiketsiz kod uyarısı; kaldırma POST /sil gövdesiyle', async () => {
    const { calls } = server()
    renderApp('/ayarlar?bolum=sozluk')
    const tablo = await screen.findByRole('grid', { name: 'Evrak tipi sözlüğü' })
    expect(within(tablo).getByText('Yurtiçi')).toBeInTheDocument()
    expect(within(tablo).getByText('veride yok')).toBeInTheDocument()
    expect(within(tablo).getByText('kullanımda')).toBeInTheDocument()
    expect(screen.getByText('Evrak tipi alanında 1 etiketsiz kod')).toBeInTheDocument()
    expect(screen.getByText('V45')).toBeInTheDocument()
    fireEvent.click(within(tablo).getAllByRole('button', { name: 'Kaldır' })[1] as HTMLElement)
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.path === '/api/settings/sozluk/sil')).toBe(true))
    expect(calls.find((c) => c.path === '/api/settings/sozluk/sil')?.body).toEqual({ field: 'evrak_tipi', code: 'K04' })
  })
})

// Tur 32-B (mesaj22): "Veri yetkisi" bölümü yetki PROFİLLERİNE taşındı (değer kuralları = profilin "Ek kapsam"ı; canlı
// önizleme = profil kapsam önizlemesi). Eski adres Yetki profillerine açılır; kural düzenleyici testleri t32b-yetki-profilleri.
describe('Ayarlar · Veri yetkisi', () => {
  it('eski adres ?bolum=veri-yetkisi → Erişim › Roller (Mesaj 38 adı); menüde "Veri yetkisi" yok', async () => {
    server()
    renderApp('/ayarlar?bolum=veri-yetkisi')
    const nav = await screen.findByRole('navigation', { name: 'Ayarlar bölümleri' })
    expect(within(nav).queryByText('Veri yetkisi')).not.toBeInTheDocument()
    expect(within(nav).getByText('Roller').closest('[aria-current]')).not.toBeNull()
    expect(screen.getByTestId('location').textContent).toBe('/ayarlar/erisim/roller')
  })
})

// ── Takip turu (KAPI): kilitli yetki çipi + sessiz boşluk yerine "yetkiniz kapsamıyor" ─────────────────
const KISITLI = {
  id: 9,
  username: 'kisitli',
  role: 'viewer',
  must_change_password: false,
  veri_yetkisi: [{ field: 'evrak_tipi', label: 'Evrak tipi', values: [{ value: 'K02', label: 'Yurtdışı' }] }],
  veri_yetkisi_kapsam_disi: ['teklif', 'talep', 'cari'],
}

function kisitliSunucu(me: unknown) {
  return mockServer((url) => {
    const p = url.pathname
    if (p === '/api/auth/me') return { status: 200, body: me }
    if (p === '/api/analytics/companies') return { status: 200, body: COMPANIES }
    if (p === '/api/quotes/summary') return { status: 200, body: { group_count: 0, basis: {} } }
    if (p === '/api/quotes/comparisons') return { status: 200, body: { data: [], total: 0, basis: {} } }
    return undefined
  })
}


describe('Veri yetkisi · kısıtlı izleyici', () => {
  it('süzgeç çubuğunda kaldırılamayan kilitli "· yetki" çipi (veri /me)', async () => {
    kisitliSunucu(KISITLI)
    renderApp('/siparisler')
    const cip = await screen.findByTestId('yetki-cipi')
    expect(cip).toHaveTextContent('Evrak tipi: Yurtdışı · yetki')
    expect(within(cip).queryByRole('button')).toBeNull()
  })

  it('Teklifler: "kayıt yok" değil "veri yetkiniz teklif kayıtlarını kapsamıyor" — teklif isteği atılmaz', async () => {
    const { calls } = kisitliSunucu(KISITLI)
    renderApp('/teklifler')
    expect(await screen.findByText('Veri yetkiniz teklif kayıtlarını kapsamıyor (sütun kuralı: evrak tipi)')).toBeInTheDocument()
    expect(calls.some((c) => c.path.startsWith('/api/quotes'))).toBe(false)
  })

  it('kuralı olmayan izleyici: çip yok, Teklifler normal', async () => {
    const { calls } = kisitliSunucu({ ...KISITLI, veri_yetkisi: [], veri_yetkisi_kapsam_disi: [] })
    renderApp('/teklifler')
    await waitFor(() => expect(calls.some((c) => c.path === '/api/quotes/comparisons')).toBe(true))
    expect(screen.queryByTestId('yetki-cipi')).toBeNull()
    expect(screen.queryByText(/kapsamıyor/)).toBeNull()
  })
})

// ── Son tur (F2-1 · F2-2): sütun kuralı yüzünden görünmeyen veri "0 / gerçek sıfır / kapalı · yükleyin" değildir ─────
const NEDEN = { tur: 'teklif', neden: 'veri yetkiniz teklif kayıtlarını kapsamıyor (sütun kuralı)' }
const CARI = { tur: 'cari', neden: 'veri yetkiniz cari kayıtlarını kapsamıyor (sütun kuralı)' }

function urunSunucu(me: unknown, kural: boolean) {
  vi.stubGlobal('matchMedia', (q: string) => ({ matches: false, media: q, addEventListener: () => {}, removeEventListener: () => {} }))
  return mockServer((url) => {
    const p = url.pathname
    if (p === '/api/auth/me') return { status: 200, body: me }
    if (p === '/api/analytics/companies') return { status: 200, body: COMPANIES }
    if (p === '/api/products/')
      return {
        status: 200,
        body: {
          total: 0,
          page: 1,
          page_size: 100,
          counts: { tumu: 3, a_sinifi: 1, tek_kaynakli: 0, fiyati_sapan: 0, tasarruf: kural ? null : 0, kategorisiz: 0 },
          data: [],
          basis: { sayilar: { products: 3 }, sekme_tanimlari: { tasarruf: 'tasarruf tanımı' } },
          ...(kural ? { kapsam_disi: { 'counts.tasarruf': NEDEN } } : {}),
        },
      }
    return undefined
  })
}

const alan = (field: string, label: string, base: string, kd: unknown) => ({
  field, label, source: 'standart', base, filled: kd ? null : 0, total: kd ? null : 0, pct: null,
  status: kd ? 'kapsam_disi' : 'kapali', action: kd ? null : 'Teklif listesini içeri aktar', ...(kd ? { kapsam_disi: kd } : {}),
})

function kapsamSunucu(me: unknown, kural: boolean) {
  const kd = kural ? NEDEN : null
  const kdc = kural ? CARI : null
  const teklif = alan('teklif.fiyat', 'Teklif fiyatı', 'teklif', kd)
  const cari = alan('cari.satir', 'Cari satırı', 'cari', kdc)
  const analiz = (key: string, title: string, f: ReturnType<typeof alan>, d: unknown) => ({
    key, title, status: d ? 'kapsam_disi' : 'kapali', threshold_pct: 90, requires: [f], action: d ? null : f.action, ...(d ? { kapsam_disi: d } : {}),
  })
  return mockServer((url) => {
    const p = url.pathname
    if (p === '/api/auth/me') return { status: 200, body: me }
    if (p === '/api/analytics/companies') return { status: 200, body: COMPANIES }
    if (p === '/api/capabilities')
      return {
        status: 200,
        body: {
          analyses: [analiz('teklif_karsilastirma', 'Teklif karşılaştırma', teklif, kd), analiz('cari_bakiye', 'Cari bakiye', cari, kdc)],
          summary: kural ? { acik: 0, kismi: 0, kapali: 0, kapsam_disi: 2 } : { acik: 0, kismi: 0, kapali: 2 },
          fields: [],
          breakdown_dims: [],
          basis: {
            bases: {
              teklif: { label: 'teklif satırı', total: kural ? null : 0, ...(kd ? { kapsam_disi: kd } : {}) },
              cari: { label: 'cari hesap satırı', total: kural ? null : 0, ...(kdc ? { kapsam_disi: kdc } : {}) },
            },
            standard_fields: [teklif, cari],
          },
        },
      }
    return undefined
  })
}

describe('Veri yetkisi · kısıtlı izleyici · sayı/durum', () => {
  it('Ürünler tasarruf sekmesi: etiket "kapsam dışı" (0 değil), boş durum "Gerçek sıfır" değil yetki kartı', async () => {
    urunSunucu(KISITLI, true)
    renderApp('/urunler?sekme=tasarruf')
    expect(await screen.findByText('Veri yetkiniz teklif kayıtlarını kapsamıyor (sütun kuralı: evrak tipi)')).toBeInTheDocument()
    expect(await screen.findByText('Teklifle tasarruf fırsatı · kapsam dışı', { selector: '.dui-dchip__value' })).toBeInTheDocument()
    expect(screen.queryByText(/Gerçek sıfır/)).toBeNull()
  })

  it('kuralsız: tasarruf sekmesi sayı taşır ve boşsa "Gerçek sıfır" (davranış aynı)', async () => {
    urunSunucu({ ...KISITLI, veri_yetkisi: [], veri_yetkisi_kapsam_disi: [] }, false)
    renderApp('/urunler?sekme=tasarruf')
    expect(await screen.findByText(/Gerçek sıfır/)).toBeInTheDocument()
    expect(await screen.findByText('Teklifle tasarruf fırsatı 0', { selector: '.dui-dchip__value' })).toBeInTheDocument()
    expect(screen.queryByText(/kapsamıyor/)).toBeNull()
  })

  it('Veri kapsamı: teklif/cari "Açılmayı bekleyen · içeri aktar" değil "Veri yetkinizin dışında"; sıradaki adım önerilmez', async () => {
    kapsamSunucu(KISITLI, true)
    renderApp('/veri-kapsami')
    const bolum = await screen.findByRole('region', { name: 'Veri yetkinizin dışında' })
    expect(within(bolum).getByText('Teklif karşılaştırma')).toBeInTheDocument()
    expect(within(bolum).getByText('Cari bakiye')).toBeInTheDocument()
    expect(within(bolum).getAllByText(/kapsamıyor \(sütun kuralı\)/)).toHaveLength(2)
    expect(screen.queryByRole('region', { name: 'Açılmayı bekleyen' })).toBeNull()
    expect(screen.queryByText(/içeri aktar/i, { selector: 'strong' })).toBeNull()
    // mesaj18: kart alt başlığı (i) içinde
    expect(bilgiMetni(document.body)).toContain('teklif satırı: veri yetkinizin dışında · cari hesap satırı: veri yetkinizin dışında')
    expect(screen.getByText('2’i veri yetkinizin dışında')).toBeInTheDocument()
    expect(screen.queryByText('Bütün analizler açık')).toBeNull()
    expect(screen.getByText('İçeri aktarmayla açılacak analiz yok')).toBeInTheDocument()
  })

  it('Veri kapsamı kuralsız: aynı tabanlar "Açılmayı bekleyen" + içeri aktarma eylemi (davranış aynı)', async () => {
    kapsamSunucu({ ...KISITLI, veri_yetkisi: [], veri_yetkisi_kapsam_disi: [] }, false)
    renderApp('/veri-kapsami')
    expect(await screen.findByRole('region', { name: 'Açılmayı bekleyen' })).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Veri yetkinizin dışında' })).toBeNull()
    expect(screen.queryByText(/veri yetkinizin dışında/)).toBeNull()
  })
})

describe('Veri kapsamı · sıradaki adım', () => {
  it('kapsam dışı analiz eylem taşısa bile "içeri aktar" adımı olarak önerilmez', () => {
    const caps = parseCaps({
      analyses: [{ key: 'teklif_karsilastirma', title: 'Teklif karşılaştırma', status: 'kapsam_disi', requires: [], action: 'Teklif listesini içeri aktar', kapsam_disi: NEDEN }],
      summary: { kapsam_disi: 1 },
    })
    expect(caps?.analyses[0]?.status).toBe('kapsam_disi')
    expect(caps ? nextSteps(caps) : null).toEqual([])
  })
})

// Tur 38: tek gösterim kuralı (dar yer: ad, yoksa kod) + adsız kod tabloda hazır satır ("Ad yaz")
describe('Tur 38 kod adı', () => {
  it('kodAdiKisa: ad varsa yalnız ad, yoksa kod; kod yoksa null', () => {
    expect(kodAdiKisa('Merkez Fabrika', '01')).toBe('Merkez Fabrika')
    expect(kodAdiKisa(null, '01')).toBe('01')
    expect(kodAdiKisa('', 'PO006')).toBe('PO006')
    expect(kodAdiKisa('Ad', null)).toBeNull()
  })

  it('firma kart başlığı: ad koddan farklıysa "kod · ad", değilse yalnız kod', () => {
    expect(firmaBasligi({ code: '01', name: 'Merkez' })).toBe('01 · Merkez')
    expect(firmaBasligi({ code: '01', name: '01' })).toBe('01')
    expect(firmaBasligi({ code: null, name: 'X' })).toBe('X')
  })

  it('adsız kod tabloda satır olarak gelir; "Ad yaz" formu kodu doldurur', async () => {
    server()
    renderApp('/ayarlar?bolum=sozluk')
    const tablo = await screen.findByRole('grid', { name: 'Evrak tipi sözlüğü' })
    expect(within(tablo).getByText('V45')).toBeInTheDocument()
    expect(within(tablo).getByText('adsız')).toBeInTheDocument()
    fireEvent.click(within(tablo).getByRole('button', { name: 'Ad yaz' }))
    expect(await screen.findByDisplayValue('V45')).toBeInTheDocument()
  })
})
