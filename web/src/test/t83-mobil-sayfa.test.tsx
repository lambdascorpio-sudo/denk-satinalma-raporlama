/**
 * Tur 83 (telefon ölçümü 2026-11-06): telefonda sayfayı gereksiz uzatan listeler sınırlanır, sınır görünür
 * ("20 / 31 · Daha fazla", "Tümünü göster (n)") — sessiz kesme yok. "Onun gözüyle" parametresiz açılınca istek atmaz.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { QueryClientProvider } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { createQueryClient } from '../api/query'
import { MeContext } from '../auth/MeContext'
import type { Me } from '../auth/session'
import { KuralListesi, KURAL_ILK } from '../pages/ayarlar/kurallar/KuralListesi'
import { OnunGozuylePage } from '../pages/raporlar/PaylasZamanla'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler } from './harness'
import { DataTable, ListFooter, useListeSayfasi, type Column } from '../ui'

function ekran(tur: 'telefon' | 'masaustu') {
  const eslesen = tur === 'telefon' ? ['(max-width: 767px)', '(max-width: 1023px)', '(max-width: 1279px)'] : []
  vi.stubGlobal('matchMedia', (q: string) => ({ matches: eslesen.includes(q), media: q, addEventListener: () => {}, removeEventListener: () => {} }))
}

function sar(children: ReactNode, yol: string) {
  const qc = createQueryClient()
  qc.setDefaultOptions({ queries: { ...qc.getDefaultOptions().queries, retry: false } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[yol]}>
        <MeContext.Provider value={ADMIN as Me}>{children}</MeContext.Provider>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

afterEach(() => {
  vi.unstubAllGlobals()
})

// ── Risk (telefon): 31 bekleyen konu → ilk 20 kart + "20 / 31 · Daha fazla" ─────────────────────────────────────────
const SIPARIS_SAYISI = 31
const RISK = {
  old_pending_orders: Array.from({ length: SIPARIS_SAYISI }, (_, i) => ({
    order_id: 5000 + i, order_no: `P${i + 1}`, supplier_id: 44, supplier_name: 'Uyd Tedarikçi', company_id: 3, approval_date: '2026-01-02', age_days: 120, total_spend: 1000,
  })),
  single_source_products: [],
  late_invoice_suppliers: [],
  paging: { limit: 500, offset: 0 },
  totals: { gecikmis_kalem: { durum: 'kilitli', count: null } },
  basis: { old_pending_orders: { order_count: SIPARIS_SAYISI, returned: SIPARIS_SAYISI, excluded_null_delivery_status: 0, filter_applied: true, tanim: 'onaydan 90+ gün', reference_date: '2026-07-30' } },
}
const riskSunucu: Handler = (url) => {
  switch (url.pathname) {
    case '/api/auth/me':
      return { status: 200, body: ADMIN }
    case '/api/analytics/companies':
      return { status: 200, body: COMPANIES }
    case '/api/analytics/risk':
      return { status: 200, body: RISK }
    case '/api/analytics/uyum':
      return { status: 200, body: { onaysiz: { siparis: 0, toplam_try: 0, rows: [], basis: { text: 'onay boş' } } } }
  }
  return undefined
}
const siparisKartlari = () => screen.queryAllByText(/^Sipariş P\d+/)

describe('Tur 83 #5 Risk telefon listesi', () => {
  it('ilk 20 kart + "20 / 31" sayacı + Daha fazla → tamamı', async () => {
    ekran('telefon')
    mockServer(riskSunucu)
    renderApp('/risk')
    await waitFor(() => expect(siparisKartlari().length).toBeGreaterThan(0))
    expect(siparisKartlari()).toHaveLength(20)
    const alt = screen.getByTestId('liste-alt-cubuk')
    expect(alt).toHaveTextContent(`20 / ${SIPARIS_SAYISI}`)
    fireEvent.click(within(alt).getByRole('button', { name: 'Daha fazla' }))
    await waitFor(() => expect(siparisKartlari()).toHaveLength(SIPARIS_SAYISI))
    expect(screen.queryByTestId('liste-alt-cubuk')).toBeNull()
  })
})

// ── Ürünler (telefon): sunucudan 20'şer kart ─────────────────────────────────────────────────────────────────────────
describe('Tur 83 #9 Ürünler telefon listesi', () => {
  it('ürün ucu telefonda page_size=20 ile çağrılır (50 değil)', async () => {
    ekran('telefon')
    const { calls } = mockServer((url) => {
      if (url.pathname === '/api/auth/me') return { status: 200, body: ADMIN }
      if (url.pathname === '/api/analytics/companies') return { status: 200, body: COMPANIES }
      if (url.pathname === '/api/products/') return { status: 200, body: { total: 0, data: [], counts: {}, basis: null } }
      if (url.pathname === '/api/views') return { status: 200, body: [] }
      return undefined
    })
    renderApp('/urunler')
    await waitFor(() => expect(calls.some((c) => c.path === '/api/products/')).toBe(true))
    const boylar = calls.filter((c) => c.path === '/api/products/').map((c) => new URLSearchParams(c.search).get('page_size'))
    expect(boylar).toContain('20')
    expect(boylar).not.toContain('50')
  })
})

// ── Hesap kuralları (telefon): konu başına ilk 5 + Tümünü göster ─────────────────────────────────────────────────────
const kural = (i: number, konu: string) => ({
  anahtar: `${konu}_kural_${i}`, konu, konu_adi: konu, ad: `Uyd kural ${konu} ${i}`, aciklama: null, birim: 'gün', tur: 'tamsayi', min: 0, maks: null,
  kullanan: ['Analizler'], deger: i, varsayilan: i, varsayilandan_farkli: false, degerler_farkli: false, okuma_hatasi: null, firma_istisnasi: null,
  son_degisiklik: { durum: 'kayit_yok', kayit_baslangic: null }, anahtarlar: [{ anahtar: `${konu}_kural_${i}`, depo: 'settings', deger: i, varsayilan: i, kayitli: false }],
})
const KURALLAR = {
  toplam: 10,
  denetim_baslangic: null,
  konular: [{ anahtar: 'teslim', ad: 'Teslim', kural_sayisi: 8 }, { anahtar: 'ekip', ad: 'Ekip', kural_sayisi: 2 }],
  kurallar: [...Array.from({ length: 8 }, (_, i) => kural(i + 1, 'teslim')), kural(1, 'ekip'), kural(2, 'ekip')],
}
const kuralSunucu: Handler = (url) => (url.pathname === '/api/ayarlar/kurallar' ? { status: 200, body: KURALLAR } : undefined)
const satirSayisi = (ad: string) => within(screen.getByRole('table', { name: `Hesap kuralları · ${ad}` })).getAllByText(/^Uyd kural/).length

describe('Tur 83 #6 Hesap kuralları telefonda sınırlı', () => {
  it('telefon: 8 kurallı konu ilk 5 + "Tümünü göster (8)"; 2 kurallı konu (Ekip) düğmesiz', async () => {
    ekran('telefon')
    mockServer(kuralSunucu)
    sar(<KuralListesi konu="tumu" />, '/ayarlar/kurallar/tumu')
    await screen.findByRole('table', { name: 'Hesap kuralları · Teslim' })
    expect(satirSayisi('Teslim')).toBe(KURAL_ILK)
    expect(satirSayisi('Ekip')).toBe(2)
    const dugme = screen.getByTestId('kural-tumu-Teslim')
    expect(dugme).toHaveTextContent('Tümünü göster (8)')
    expect(screen.queryByTestId('kural-tumu-Ekip')).toBeNull()
    fireEvent.click(dugme)
    expect(satirSayisi('Teslim')).toBe(8)
  })

  it('masaüstü: kesme yok', async () => {
    ekran('masaustu')
    mockServer(kuralSunucu)
    sar(<KuralListesi konu="tumu" />, '/ayarlar/kurallar/tumu')
    await screen.findByRole('table', { name: 'Hesap kuralları · Teslim' })
    expect(satirSayisi('Teslim')).toBe(8)
    expect(screen.queryByTestId('kural-tumu-Teslim')).toBeNull()
  })

  it('telefon: bağlantıdaki vurgulu kural gizli kısımdaysa liste tam açılır', async () => {
    ekran('telefon')
    mockServer(kuralSunucu)
    sar(<KuralListesi konu="tumu" />, '/ayarlar/kurallar/tumu?vurgu=teslim_kural_7')
    await screen.findByRole('table', { name: 'Hesap kuralları · Teslim' })
    expect(satirSayisi('Teslim')).toBe(8)
  })
})

// ── Onun gözüyle: parametresiz açılış istek atmaz ────────────────────────────────────────────────────────────────────
describe('Tur 83 #22 Onun gözüyle', () => {
  it('bağlantıda alıcı/rapor yoksa alici-gorunumu çağrılmaz, ekran nedenini yazar', async () => {
    ekran('masaustu')
    const { calls } = mockServer(() => undefined)
    sar(<OnunGozuylePage />, '/raporlar/gozuyle')
    expect(await screen.findByTestId('gozuyle-parametre-yok')).toHaveTextContent('Önizlenecek alıcı ya da rapor seçilmedi')
    await new Promise((r) => setTimeout(r, 20))
    expect(calls.filter((c) => c.path === '/api/raporlar/alici-gorunumu')).toHaveLength(0)
  })

  it('alıcı ve rapor bağlantıdaysa istek atılır', async () => {
    ekran('masaustu')
    const { calls } = mockServer(() => undefined)
    sar(<OnunGozuylePage />, '/raporlar/gozuyle?hedef_tur=kullanici&hedef_id=4&hazir_id=tedarikci-harcama')
    await waitFor(() => expect(calls.filter((c) => c.path === '/api/raporlar/alici-gorunumu')).toHaveLength(1))
    expect(screen.queryByTestId('gozuyle-parametre-yok')).toBeNull()
  })
})

// ── Hazır rapor telefonda TEK gezgin: rapor sayfası 20'şer, kart gezgini yok, sayaç tüm satırlardan ──────────────────
const RAPOR_SATIR = 60
const HAZIR = {
  id: 'donem-ozeti',
  konu: 'teklif',
  soru: 'Dönem satınalma özeti: ürünler?',
  aciklama: '',
  cevap: 'Uydurma cevap.',
  sayilar: [],
  tablo: {
    sutunlar: [
      { anahtar: 'urun', baslik: 'Ürün', tur: 'text', grup: null },
      { anahtar: 'harcama', baslik: 'Harcama TL', tur: 'money', grup: null },
    ],
    satirlar: Array.from({ length: RAPOR_SATIR }, (_, i) => ({ urun: `Ürün ${i + 1}`, harcama: 1000 - i })),
    toplam: null,
    satir_sayisi: RAPOR_SATIR,
    kesildi: false,
    sirali_sutun: 'harcama',
  },
  grafik: null,
  dayanak: { kayit: RAPOR_SATIR, kur_yok: 0, veri_yok: [], kapsam_notu: null, uygulanmayan_suzgecler: [], notlar: [] },
  aralik: true,
  motor_tanimi: null,
  kilit: null,
  parametreler: [],
}
const raporSunucu: Handler = (url) => {
  switch (url.pathname) {
    case '/api/auth/me':
      return { status: 200, body: ADMIN }
    case '/api/analytics/companies':
      return { status: 200, body: COMPANIES }
    case '/api/raporlar/katalog':
      return { status: 200, body: { konular: [{ anahtar: 'teklif', ad: 'Teklif', raporlar: [{ id: 'donem-ozeti', soru: HAZIR.soru, aciklama: '' }] }] } }
    case '/api/raporlar/hazir/donem-ozeti':
      return { status: 200, body: HAZIR }
    case '/api/categories/':
      return { status: 200, body: { tree: [] } }
  }
  return undefined
}

describe('Tur 83 hazır rapor telefonda tek gezgin', () => {
  it('telefon: rapor 20 satırla istenir, 20 kart, yalnız rapor sayacı "1–20 / 60" (kart gezgini yok); sonraki sayfa 21–40', async () => {
    ekran('telefon')
    const { calls } = mockServer(raporSunucu)
    renderApp('/raporlar/hazir/donem-ozeti?bas=2025-07-01&bit=2025-09-30')
    const kartlar = await screen.findByTestId('rapor-kartlari')
    expect(kartlar.querySelectorAll('li')).toHaveLength(20)
    expect(screen.queryByTestId('tablo-sayfa')).toBeNull()
    expect(screen.getAllByTestId('rapor-sayfalama')).toHaveLength(1)
    expect(screen.getByTestId('rapor-sayfa-sayac')).toHaveTextContent('1–20 / 60 satır')
    expect(screen.queryByLabelText('Sayfa başına satır')).toBeNull()
    const istek = calls.filter((c) => c.path === '/api/raporlar/hazir/donem-ozeti')
    expect(new URLSearchParams(istek[0]!.search).get('limit')).toBe('20')
    fireEvent.click(screen.getByRole('button', { name: 'Sonraki sayfa' }))
    await waitFor(() => expect(screen.getByTestId('rapor-sayfa-sayac')).toHaveTextContent('21–40 / 60 satır'))
    expect(screen.getByTestId('rapor-kartlari').querySelectorAll('li')).toHaveLength(20)
  })
})

// ── ListFooter "Sonraki N yükle": sayfalı tabloda yalnız SON sayfada; sayfalanmayan tabloda her zaman ──────────────────
type LR = { id: string }
const L_COLS: Column<LR>[] = [{ key: 'id', header: 'Kimlik', cell: (r) => r.id }]
function Liste({ n, onLoad }: { n: number; onLoad: () => void }) {
  const [sayfa, setSayfa] = useListeSayfasi()
  const rows = Array.from({ length: n }, (_, i) => ({ id: `r${i}` }))
  return (
    <>
      <DataTable rows={rows} columns={L_COLS} rowKey={(r) => r.id} label="Deneme" height="fill" onSayfa={setSayfa} />
      <ListFooter hints={[]} sayfa={sayfa} more={{ label: 'Sonraki 500 satırı yükle', onLoad }} />
    </>
  )
}
const yukleDugmesi = () => screen.queryByRole('button', { name: 'Sonraki 500 satırı yükle' })

describe('Tur 83 ListFooter yükleme düğmesi yalnız son sayfada', () => {
  it('telefon: 60 satır (3 sayfa) — 1. ve 2. sayfada yok, 3. sayfada var; basınca çağrılır', () => {
    ekran('telefon')
    const onLoad = vi.fn()
    render(<Liste n={60} onLoad={onLoad} />)
    const gez = () => within(screen.getByTestId('tablo-sayfa'))
    expect(screen.getByTestId('tablo-sayfa')).toHaveTextContent('1–25 / 60')
    expect(yukleDugmesi()).toBeNull()
    fireEvent.click(gez().getByRole('button', { name: /Sonraki/ }))
    expect(screen.getByTestId('tablo-sayfa')).toHaveTextContent('26–50 / 60')
    expect(yukleDugmesi()).toBeNull()
    fireEvent.click(gez().getByRole('button', { name: /Sonraki/ }))
    expect(screen.getByTestId('tablo-sayfa')).toHaveTextContent('51–60 / 60')
    fireEvent.click(yukleDugmesi()!)
    expect(onLoad).toHaveBeenCalledTimes(1)
  })

  it('telefon: tek sayfaya sığan liste (20 satır) — düğme görünür', () => {
    ekran('telefon')
    render(<Liste n={20} onLoad={() => {}} />)
    expect(yukleDugmesi()).not.toBeNull()
  })

  it('masaüstü: sayfalama yok — düğme her zaman görünür', () => {
    ekran('masaustu')
    render(<Liste n={60} onLoad={() => {}} />)
    expect(screen.queryByTestId('tablo-sayfa')).toBeNull()
    expect(yukleDugmesi()).not.toBeNull()
  })
})
