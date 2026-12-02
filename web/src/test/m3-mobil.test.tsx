import { act } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler, bilgiMetni } from './harness'
import { PAYLASIM_ANAHTARLARI, paylasimBaglantisi } from '../pages/mobil/paylas'
import { BASLANGIC, baglantiSifirla, gorunum, mesajIsle } from '../shell/baglanti'

/** Ekran genişliğini taklit eder: telefon (≤767), tablet dikey (768–1023) ya da masaüstü (≥1280). */
function ekran(tur: 'telefon' | 'tablet-dikey' | 'masaustu') {
  const eslesen: Record<typeof tur, string[]> = {
    telefon: ['(max-width: 767px)', '(max-width: 1023px)', '(max-width: 1279px)'],
    'tablet-dikey': ['(max-width: 1023px)', '(max-width: 1279px)', '(min-width: 768px) and (max-width: 1279px)'],
    masaustu: [],
  }
  vi.stubGlobal('matchMedia', (q: string) => ({
    matches: eslesen[tur].includes(q),
    media: q,
    addEventListener: () => {},
    removeEventListener: () => {},
  }))
}

const RISK = {
  single_source_products: [{ product_id: 77, product_name: 'Ürün Gizli', supplier_count: 1, total_spend: 300_000 }],
  late_invoice_suppliers: [{ supplier_id: 45, supplier_name: 'Tedarikçi Y', count: 2, total_amount: 40_000 }],
  old_pending_orders: [{ order_id: 1001, order_no: '52', supplier_id: 44, supplier_name: 'Tedarikçi X', company_id: 3, approval_date: '2026-01-02', age_days: 200, total_spend: 25_000 }],
  paging: { limit: 20, offset: 0 },
  totals: { gecikmis_kalem: { durum: 'kilitli', count: null } },     // T15D: termin yok → kilitli, sayaca katkısı yok
  basis: {
    single_source_products: { single_source_groups: 1, returned: 1, unknown_product_items: 0, tanim: 'tek tedarikçiden alınan ürün' },
    late_invoice_suppliers: { supplier_groups: 1, item_count: 2, returned: 1, delivered_missing_invoice_status: 0 },
    old_pending_orders: { order_count: 1, returned: 1, excluded_null_delivery_status: 0, filter_applied: true, tanim: 'onaydan 90+ gün, teslim yok', reference_date: '2026-07-30' },
  },
}
const KPIS = {
  order_count: 10,
  supplier_count: 4,
  total_spend: 1_120_000,
  otif_pct: 80,
  avg_lead_time: 12,
  basis: { order_count: 10, item_count: 40, date_range: { min: '2026-01-02', max: '2026-07-30' }, avg_lead_time: { n: 30, missing_stock_date: 10 }, otif_pct: { n: 40, missing_delivery_status: 0 }, total_spend: { n: 40, missing_amount: 0 } },
}
const YETKISIZ = 'Bu firmanın verisini görme yetkiniz yok'
/** uyum ucu `onaysiz` (T12B: telefon Risk listesinin dördüncü türü). Uydurma sipariş. */
const UYUM = {
  onaysiz: {
    siparis: 1,
    toplam_try: 650_000,
    rows: [{ order_id: 2002, order_no: '77', supplier_name: 'Tedarikçi Z', company_name: 'Firma Q', tutar_try: 650_000 }],
    basis: { text: 'onay bilgisi alanı boş ve sipariş tutarı ≥ 500 bin TL (Ayarlar)' },
  },
}
const uyumlu: Handler = (url, init) => (url.pathname === '/api/analytics/uyum' ? { status: 200, body: UYUM } : handler(url, init))

/** Sunucu gibi davranır: company_id=9 bu kullanıcının yetkisinde değil → 403 (app/auth.py firma_kapsami). */
const handler: Handler = (url) => {
  if (url.pathname.startsWith('/api/') && url.searchParams.get('company_id') === '9') return { status: 403, body: { detail: YETKISIZ } }
  switch (url.pathname) {
    case '/api/auth/me':
      return { status: 200, body: ADMIN }
    case '/api/analytics/companies':
      return { status: 200, body: COMPANIES }
    case '/api/analytics/kpis':
      return { status: 200, body: KPIS }
    case '/api/analytics/monthly-trend':
      return { status: 200, body: [] }
    case '/api/analytics/risk':
      return { status: 200, body: RISK }
  }
  return undefined
}

describe('Denk UI alt çubuk (Tur 6 K4: tüm gezinme altta)', () => {
  // Beklenti değişti: eski çubuk 3 hedef (Özet · Bekleyenler · Ara) + üstte "Menü" idi; mesaj8 K4: Özet · Bulgular · Risk · Ara + Daha fazla.
  it('telefonda: 4 birincil (Özet · Bulgular · Risk · Ara) + Daha fazla; üstte gezinme ve "Menü" YOK', async () => {
    ekran('telefon')
    mockServer(handler)
    renderApp('/ozet')
    const bar = await screen.findByTestId('dui-thumbbar')
    const links = within(bar).getAllByRole('link')
    expect(links.map((a) => a.textContent)).toEqual(['Özet', 'Bulgular', 'Risk', 'Ara']) // "Bekleyenler" adı kalktı
    expect(links.map((a) => a.getAttribute('href'))).toEqual(['/ozet', '/bulgular', '/risk', '/ara'])
    expect(links[0]).toHaveAttribute('aria-current', 'page')
    expect(within(bar).getByRole('button', { name: 'Daha fazla' })).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByRole('navigation', { name: 'Ana gezinme' })).toBeNull()
    expect(screen.queryByRole('button', { name: /Menü/ })).toBeNull()
    expect(screen.queryByRole('button', { name: /Kullanıcı menüsü/ })).toBeNull()
  })

  it('Daha fazla: grup başlıklarıyla kalan öğeler (Kayıtlar, Analiz), yönetim, tema, hesap + Çıkış; Esc kapatır', async () => {
    ekran('telefon')
    mockServer(handler)
    renderApp('/ozet?yil=2026')
    const bar = await screen.findByTestId('dui-thumbbar')
    const dugme = within(bar).getByRole('button', { name: 'Daha fazla' })
    fireEvent.click(dugme)
    const sheet = await screen.findByRole('dialog', { name: 'Daha fazla' })
    const grup = (ad: string) => within(within(sheet).getByRole('region', { name: ad }))
    // Tur 47-F: İzle'nin Özet/Bulgular/Risk'i alt çubukta; Açık siparişler (Mesaj 36) Daha fazla › İzle'de
    expect(grup('İzle').getAllByRole('link').map((a) => a.textContent)).toEqual(['Açık siparişler'])
    expect(grup('Kayıtlar').getAllByRole('link').map((a) => a.textContent)).toEqual(['Talepler', 'Siparişler', 'Tedarikçiler', 'Ürünler', 'Teklifler']) // Mesaj 30 karar 12
    expect(grup('Kayıtlar').getByRole('link', { name: 'Siparişler' })).toHaveAttribute('href', '/siparisler?yil=2026') // süzgeç taşınır
    expect(grup('Analiz').getAllByRole('link').map((a) => a.textContent)).toEqual(['Analizler', 'Ekip', 'Raporlar']) // Tur 31-B: Ekip (mesaj21)
    expect(grup('Yönetim').getAllByRole('link').map((a) => a.textContent)).toEqual(['İçeri Aktar', 'Ayarlar'])
    expect(grup('Görünüm').getByRole('group', { name: 'Tema' })).toBeInTheDocument()
    expect(grup('Hesap').getByRole('button', { name: 'Çıkış' })).toBeInTheDocument()
    expect(grup('Hesap').getByText(/admin/)).toBeInTheDocument()
    fireEvent.keyDown(document.activeElement ?? document.body, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Daha fazla' })).toBeNull())
    expect(dugme).toHaveFocus()
  })

  it('Daha fazla içindeki sayfadayken 5. sekme o sayfanın adını alır ve vurgulu; izleyici yönetim bölümünü görmez', async () => {
    ekran('telefon')
    mockServer((url, init) => (url.pathname === '/api/auth/me' ? { status: 200, body: { ...ADMIN, role: 'viewer' } } : handler(url, init)))
    renderApp('/raporlar')
    const bar = await screen.findByTestId('dui-thumbbar')
    const dugme = within(bar).getByRole('button', { name: 'Raporlar' })
    expect(dugme.className).toContain('dui-thumbbar__more--on')
    fireEvent.click(dugme)
    const sheet = await screen.findByRole('dialog', { name: 'Daha fazla' })
    expect(within(sheet).queryByRole('region', { name: 'Yönetim' })).toBeNull()
    expect(within(sheet).getByRole('link', { name: 'Raporlar' })).toHaveAttribute('aria-current', 'page')
  })

  it('tablet dikeyde (768–1023) de alt çubuk; üst gezinme yok', async () => {
    ekran('tablet-dikey')
    mockServer(handler)
    renderApp('/ozet')
    await screen.findByTestId('dui-thumbbar')
    expect(screen.queryByRole('navigation', { name: 'Ana gezinme' })).toBeNull()
  })

  it('geniş ekranda HİÇ yok (üst çubuk yeter)', async () => {
    ekran('masaustu')
    mockServer(handler)
    renderApp('/ozet')
    await screen.findByTestId('kpi-list')
    expect(screen.queryByTestId('dui-thumbbar')).toBeNull()
  })
})

describe('cepteki özet (telefon)', () => {
  it('kısa cümle + bekleyenler: türler tek listede, birimler ayrı, toplam yok', async () => {
    ekran('telefon')
    mockServer(uyumlu)
    renderApp('/ozet')
    expect(await screen.findByText('Sizi bekleyenler')).toBeInTheDocument()
    expect(await screen.findByText(/Sipariş 52/)).toBeInTheDocument()
    expect(screen.getAllByText('açık tutar').length).toBe(2)
    expect(screen.getByText('maruz kalan')).toBeInTheDocument()
    // T12D: Risk sayacıyla TEK tanım — dört tür (gecikmiş 1 + faturasız 1 + tek kaynak 1 + onay kaydı boş 1)
    await waitFor(() => expect(screen.getByTestId('karar-cumlesi').textContent).toMatch(/Sizi bekleyen 4 konu var/))
  })

  it('T12D: uyum ucu yoksa "Sizi bekleyen N konu" yazılmaz (onay türü bilinmiyor → sayı uydurulmaz)', async () => {
    ekran('telefon')
    mockServer(handler)
    renderApp('/ozet')
    expect(await screen.findByText(/Sipariş 52/)).toBeInTheDocument()
    expect(screen.getByTestId('karar-cumlesi').textContent).not.toMatch(/Sizi bekleyen/)
  })
})

describe('paylaşılan bağlantı veri taşımaz (yalnız kimlik)', () => {
  it('yalnız izinli anahtar + izinli biçim kalır; ad/tutar/serbest metin düşer', () => {
    const url = paylasimBaglantisi(
      'https://pano.local',
      '/risk',
      '?firma=3&yil=2026&risk=fatura%3A45&tutar=25000&not=gizli&sayfa=2&secim=f%3ADenk%20G%C4%B1da&cekmece=tedarikci%3A45%3Akarne',
    )
    const u = new URL(url)
    expect(u.pathname).toBe('/app/risk')
    expect(Object.fromEntries(u.searchParams)).toEqual({ firma: '3', yil: '2026', risk: 'fatura:45', cekmece: 'tedarikci:45:karne' })
    // adlı eski biçim ve ad taşıyan değerler düşer
    const adli = new URL(paylasimBaglantisi('https://pano.local', '/risk', '?risk=fatura%3ATedarik%C3%A7i%20Y&firma=Denk'))
    expect([...adli.searchParams.keys()]).toEqual([])
    expect((PAYLASIM_ANAHTARLARI as readonly string[]).includes('secim')).toBe(false)
  })

  it.each([
    ['gecikmis:1001', /Sipariş 52/],
    ['fatura:45', /Tedarikçi Y · faturası gelmemiş \(tümü\)/],   // /risk kümesi eşiksiz: "(tümü)" adıyla
    ['tekkaynak:77', /Ürün Gizli · tek kaynak/],
    ['onay:2002', /Sipariş 77 · onay kaydı boş/],                 // T12B: dördüncü tür, uyum ucundan
  ])('"Sorumluya ilet" (%s) yalnız kimlikli adres paylaşır: ad, tutar yok', async (anahtar, baslik) => {
    ekran('telefon')
    const writeText = vi.fn(async () => {})
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
    mockServer(uyumlu)
    renderApp(`/risk?firma=3&risk=${encodeURIComponent(anahtar)}`)
    expect(await screen.findByRole('heading', { name: baslik })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Sorumluya ilet/ }))
    await waitFor(() => expect(writeText).toHaveBeenCalledTimes(1))
    const shared = String((writeText.mock.calls[0] as unknown[])[0])
    const u = new URL(shared)
    expect(u.pathname).toBe('/app/risk')
    expect(Object.fromEntries(u.searchParams)).toEqual({ firma: '3', risk: anahtar })
    expect(decodeURIComponent(u.search)).not.toMatch(/Tedarik|Ürün|Gizli|Firma Q|25[.,]?0|40[.,]?0|300|650/)
  })

  it('adlı eski bağlantı desteklenmez: genel "size kapalı", ad ekrana yazılmaz', async () => {
    ekran('telefon')
    const { calls } = mockServer(handler)
    renderApp('/risk?risk=fatura%3ATedarik%C3%A7i%20Y')
    expect(await screen.findByText('Bu kayıt size kapalı')).toBeInTheDocument()
    expect(screen.queryByText(/Tedarikçi Y/)).toBeNull()
    // Tur 6 H4: kabuğun Risk sayacı risk ucunu SÜZGEÇ sorgusuyla çağırır (ad/kimlik taşımaz); aranan, kaydı bulmak için
    // yapılan arama isteğinin (limit=500) hiç atılmaması
    expect(calls.some((c) => c.path === '/api/analytics/risk' && c.search.includes('limit='))).toBe(false)
    expect(calls.filter((c) => c.path === '/api/analytics/risk').every((c) => !/Tedarik/.test(decodeURIComponent(c.search)))).toBe(true)
  })

  it('alıcının listesinde olmayan kimlik: genel "size kapalı", kimlik/ad yazılmaz', async () => {
    ekran('telefon')
    mockServer(handler)
    renderApp('/risk?risk=fatura%3A999')
    expect(await screen.findByText('Bu kayıt size kapalı')).toBeInTheDocument()
    expect(document.querySelector('.dui-phonepage')!.textContent).not.toMatch(/999/)
  })

  it('S4: liste sınırı metni gerçeğe uyar (her türün ilk N kaydı; toplam = başlıktaki dört türlü sayaç)', async () => {
    ekran('telefon')
    mockServer((url) =>
      url.pathname === '/api/analytics/risk'
        ? { status: 200, body: { ...RISK, totals: { single_source_products: { count: 30 }, late_invoice_suppliers: { count: 25 }, gecikmis_kalem: { durum: 'kilitli', count: null } }, basis: { ...RISK.basis, old_pending_orders: { ...RISK.basis.old_pending_orders, order_count: 40 } } } }
        : uyumlu(url, {}),
    )
    renderApp('/risk')
    expect((await screen.findByTestId('liste-siniri')).textContent).toMatch(/Her türün ilk 20 kaydı listelendi \(4 \/ toplam 96 konu\)/)
  })
})

describe('T10C telefon Risk başlığı = üst çubuk sayacı (tek tanım)', () => {
  it('T12B: başlık dört işlem türünü sayar ve liste dört türü gösterir; "listede yok" notu kalktı', async () => {
    ekran('telefon')
    const onaysiz = {
      ...UYUM.onaysiz,
      siparis: 7,
      rows: Array.from({ length: 7 }, (_, i) => ({ order_id: 3000 + i, order_no: `O${i}`, supplier_name: `T${i}`, company_name: 'Firma Q', tutar_try: 900_000 - i })),
    }
    mockServer((url) =>
      url.pathname === '/api/analytics/risk'
        ? { status: 200, body: { ...RISK, totals: { single_source_products: { count: 30 }, late_invoice_suppliers: { count: 25 }, gecikmis_kalem: { durum: 'kilitli', count: null } }, basis: { ...RISK.basis, old_pending_orders: { ...RISK.basis.old_pending_orders, order_count: 40 } } } }
        : url.pathname === '/api/analytics/uyum'
          ? { status: 200, body: { onaysiz } }
          : handler(url, {}),
    )
    renderApp('/risk')
    await waitFor(() => expect(screen.getByTestId('mobil-risk-toplam').textContent).toBe('102 konu'))
    expect(screen.queryByTestId('mobil-onay-bos')).toBeNull()
    expect(document.body.textContent).not.toMatch(/bu listede yok/)
    // 7 onay satırı listede (sayfa boyu 20 içinde), sıra: gecikmiş → faturasız → onay → tek kaynak
    const basliklar = [...document.querySelectorAll('.dui-touchlist')].flatMap((l) => [...l.querySelectorAll('button')].map((b) => b.textContent ?? ''))
    expect(basliklar.filter((t) => /onay kaydı boş/.test(t))).toHaveLength(7)
    const i = (re: RegExp) => basliklar.findIndex((t) => re.test(t))
    expect(i(/Sipariş 52/)).toBeLessThan(i(/Tedarikçi Y/))
    expect(i(/Tedarikçi Y/)).toBeLessThan(i(/Sipariş O0 · onay kaydı boş/))
    expect(i(/Sipariş O6 · onay kaydı boş/)).toBeLessThan(i(/Ürün Gizli/))
    // liste sınırı: toplam başlıktaki sayaçla aynı (102), listelenen 10
    expect(screen.getByTestId('liste-siniri').textContent).toMatch(/\(10 \/ toplam 102 konu\)/)
  })

  it('T12B: onay türü sayfa boyunda kesilir; uyum ucu hata verirse tür yok ve toplam uydurulmaz', async () => {
    const { bekleyenler: bek } = await import('../pages/mobil/bekleyenler')
    const onaysiz = { rows: Array.from({ length: 5 }, (_, i) => ({ order_id: 10 + i, order_no: `N${i}`, tutar_try: null })) }
    const l = bek(RISK, { onaysiz }, 2)
    expect(l.filter((b) => b.tur === 'onay').map((b) => b.anahtar)).toEqual(['onay:10', 'onay:11'])
    expect(l.find((b) => b.tur === 'onay')!.tutar).toBeNull()                 // tutar yok → null, 0 değil
    expect(bek(RISK).some((b) => b.tur === 'onay')).toBe(false)               // uyum verilmezse tür yok
    ekran('telefon')
    mockServer((url) => (url.pathname === '/api/analytics/uyum' ? { status: 500, body: { detail: 'x' } } : handler(url, {})))
    renderApp('/risk')
    expect(await screen.findByTestId('mobil-onay-hata')).toBeInTheDocument()
    expect(screen.getByTestId('mobil-risk-toplam').textContent).toBe('')
  })
})

describe('yetkisiz firma içeren bağlantı: dürüst durum', () => {
  it('özet: sunucu 403 → "bu firmayı görme yetkiniz yok", sayı gösterilmez', async () => {
    ekran('telefon')
    const { calls } = mockServer(handler)
    renderApp('/ozet?firma=9')
    expect(await screen.findByText('Bu firmayı görme yetkiniz yok')).toBeInTheDocument()
    expect(calls.some((c) => c.path === '/api/analytics/kpis' && c.search.includes('company_id=9'))).toBe(true)
    expect(screen.queryByTestId('kpi-list')).toBeNull()
    expect(screen.queryByText(/1,1 Mn/)).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Yetkili olduğum firmalarla aç' }))
    await waitFor(() => expect(screen.getByTestId('location').textContent).toBe('/ozet'))
  })

  it('paylaşılan risk bağlantısı: 403 → aynı dürüst durum, risk kaydı açılmaz', async () => {
    ekran('telefon')
    mockServer(handler)
    renderApp('/risk?firma=9&risk=gecikmis%3A52')
    expect(await screen.findByText('Bu firmayı görme yetkiniz yok')).toBeInTheDocument()
    expect(screen.queryByText(/Sipariş 52/)).toBeNull()
  })
})

describe('bağlantı şeridi (kırmızı çizgi 1)', () => {
  afterEach(() => {
    act(() => baglantiSifirla())
    delete (navigator as unknown as Record<string, unknown>).serviceWorker
  })
  function sahteSW() {
    const sw = Object.assign(new EventTarget(), { controller: null, ready: new Promise(() => {}) })
    Object.defineProperty(navigator, 'serviceWorker', { value: sw, configurable: true })
    return (data: Record<string, unknown>) => act(() => void sw.dispatchEvent(new MessageEvent('message', { data: { tur: 'denk-baglanti', ...data } })))
  }
  const T = new Date(2026, 8, 22, 18, 40).getTime()
  const SON = new Date(2026, 8, 23, 18, 40).getTime()

  it('M8: SW son kopya bildirince kabukta şerit çizilir; başka adres ağdan gelince KALKMAZ, aynı adres gelince kalkar (S1)', async () => {
    ekran('telefon')
    const gonder = sahteSW()
    mockServer(handler)
    renderApp('/ozet')
    await screen.findByTestId('dui-thumbbar')
    expect(screen.queryByTestId('baglanti-seridi')).toBeNull()
    gonder({ durum: 'cevrimdisi', anahtar: '/api/analytics/kpis', alindi: T, gecerliSon: SON })
    const serit = await screen.findByTestId('baglanti-seridi')
    expect(serit.textContent).toMatch(/son veri 22\.09 18:40/)
    expect(serit.textContent).toMatch(/çevrimdışı erişimin bitişi 23\.09 18:40/)
    gonder({ durum: 'cevrimici', anahtar: '/api/analytics/risk' })
    expect(screen.getByTestId('baglanti-seridi')).toBeInTheDocument()
    gonder({ durum: 'cevrimici', anahtar: '/api/analytics/kpis' })
    await waitFor(() => expect(screen.queryByTestId('baglanti-seridi')).toBeNull())
  })

  it('T12: toplantı modu Riskler listesi telefonla aynı dört türü taşır (onay kaydı boş dahil)', async () => {
    ekran('masaustu')
    mockServer(uyumlu)
    renderApp('/toplanti?gorunum=riskler')
    await screen.findByTestId('toplanti-modu')
    await waitFor(() => expect(document.body.textContent).toMatch(/onay kaydı boş/i))
  })

  it('B3: toplantı modunda da şerit (eski veri tarihiyle)', async () => {
    ekran('masaustu')
    const gonder = sahteSW()
    mockServer(handler)
    renderApp('/toplanti')
    await screen.findByTestId('toplanti-modu')
    gonder({ durum: 'cevrimdisi', anahtar: '/api/analytics/sankey', alindi: T, gecerliSon: SON })
    expect((await screen.findByTestId('baglanti-seridi')).textContent).toMatch(/son veri 22\.09 18:40/)
  })

  it('saf geçiş: en ESKİ son-kopya zamanı yazılır; kopyası olmayan istek de şerit açar', () => {
    let d = mesajIsle(BASLANGIC, { tur: 'denk-baglanti', durum: 'cevrimdisi', anahtar: '/a', alindi: 2000 })
    d = mesajIsle(d, { tur: 'denk-baglanti', durum: 'cevrimdisi', anahtar: '/b', alindi: 1000 })
    expect(gorunum(d)).toEqual({ durum: 'ag-yok', sonVeri: 1000, gecerliSon: null })
    expect(gorunum({ ...d, cevrimici: false }).durum).toBe('cevrimdisi')
    d = mesajIsle(d, { tur: 'denk-baglanti', durum: 'cevrimici', anahtar: '/b' })
    expect(gorunum(d)).toMatchObject({ sonVeri: 2000 })
    d = mesajIsle(d, { tur: 'denk-baglanti', durum: 'cevrimici', anahtar: '/a' })
    expect(gorunum(d)).toEqual({ durum: 'cevrimici' })
    expect(gorunum(mesajIsle(BASLANGIC, { tur: 'denk-baglanti', durum: 'cevrimdisi', anahtar: '/c', alindi: null })).durum).toBe('ag-yok')
  })
})

// ── Tur 5 g1: X1 telefon/tablet özeti · X3 Özet "en eski" tam kümeden ────────────────────────────

describe('X1 telefon ve tablet özeti: önceki yıl verisi yoksa fark çizilmez; varsa aynı', () => {
  const NEDEN = 'Önceki yıl verisi yok; fark çizilmez.'
  // yıl=2025 kasıtlı DOLU: kilit, veri gelse bile kabuk çipiyle aynı karardan (tüm-yıllar eğilimi) uygulanır
  const ozet = (yillar: string[]): Handler => (url, init) => {
    if (url.pathname === '/api/analytics/monthly-trend') {
      const y = url.searchParams.get('year')
      if (y === '2026') return { status: 200, body: [{ month: '2026-02', total_spend: 100, order_count: 4 }] }
      if (y === '2025') return { status: 200, body: [{ month: '2025-02', total_spend: 50, order_count: 2 }] }
      return { status: 200, body: yillar.map((m) => ({ month: m, total_spend: 1, order_count: 1 })) }
    }
    if (url.pathname === '/api/analytics/kpis' && url.searchParams.get('year') === '2025') return { status: 200, body: { ...KPIS, otif_pct: 70 } }
    return handler(url, init)
  }
  afterEach(() => vi.unstubAllGlobals())

  it('telefon, yalnız 2026: neden yazılır, yüzde fark ve "arttı" yok', async () => {
    ekran('telefon')
    mockServer(ozet(['2026-02']))
    renderApp('/ozet?yil=2026')
    // Tur 86: neden, telefonda "Bu sayfa hakkında" alt sayfasında
    await waitFor(() => expect(document.body).toHaveTextContent('önceki dönem: veri yok'))
    expect(screen.getByTestId('sayfa-bilgi')).toHaveTextContent(NEDEN)
    expect(document.body).not.toHaveTextContent('+%100,0')
    expect(screen.getByTestId('karar-cumlesi')).not.toHaveTextContent('arttı')
  })
  it('telefon, 2025 de var: fark çizilir (eski davranış)', async () => {
    ekran('telefon')
    mockServer(ozet(['2025-02', '2026-02']))
    renderApp('/ozet?yil=2026')
    await waitFor(() => expect(document.body).toHaveTextContent('+%100,0'))
    expect(document.body).not.toHaveTextContent(NEDEN)
  })
  it('tablet toplantı, yalnız 2026: neden yazılır, fark yok', async () => {
    ekran('masaustu')
    mockServer(ozet(['2026-02']))
    renderApp('/toplanti?yil=2026')
    await screen.findByTestId('toplanti-modu')
    await waitFor(() => expect(document.body).toHaveTextContent('önceki dönem: veri yok'))
    expect(bilgiMetni(document.body)).toContain(NEDEN)
    expect(document.body).not.toHaveTextContent('+%100,0')
  })
  it('tablet toplantı, 2025 de var: fark çizilir', async () => {
    ekran('masaustu')
    mockServer(ozet(['2025-02', '2026-02']))
    renderApp('/toplanti?yil=2026')
    await waitFor(() => expect(document.body).toHaveTextContent('+%100,0'))
  })
})

describe('X3 Özet gecikmiş: liste TL sırasında, "en eski" dayanaktan (tam küme)', () => {
  afterEach(() => vi.unstubAllGlobals())
  it('ilk satır en eski DEĞİL; alt not ve karar dayanağı 400 gün yazar', async () => {
    ekran('masaustu')
    const risk = {
      ...RISK,
      old_pending_orders: [
        { ...RISK.old_pending_orders[0], order_id: 1001, order_no: '52', age_days: 120, total_spend: 90_000 },
        { ...RISK.old_pending_orders[0], order_id: 1002, order_no: '53', age_days: 200, total_spend: 10_000 },
      ],
      totals: { old_pending_orders: { count: 30, amount: 500_000 }, gecikmis_kalem: { durum: 'kilitli', count: null } },
      basis: { ...RISK.basis, old_pending_orders: { ...RISK.basis.old_pending_orders, order_count: 30, returned: 2, oldest_age_days: 400 } },
    }
    mockServer((url, init) => (url.pathname === '/api/analytics/risk' ? { status: 200, body: risk } : handler(url, init)))
    renderApp('/ozet')
    await waitFor(() => expect(document.body).toHaveTextContent('açık tutar · en eski 400 gün'))
    expect(document.body).not.toHaveTextContent('en eski 120 gün')
  })
})

describe('T15D telefon: gecikmiş açık kalem 5. tür (Mesaj 14 KAPI 1)', () => {
  /** Uydurma: termini verili iki gecikmiş kalem (kısmi + hiç teslim). */
  const KALEMLER = [
    { item_id: 901, order_id: 1001, order_no: '52', supplier_id: 44, supplier_name: 'Uyd Ted K', product_name: 'Uyd film', promised_date: '2026-06-12',
      gecikme_gun: 109, delivery_status: 'Kısmen', quantity: 10000, received_qty: 6000, acik_tutar_try: 412_800, kur_yok: false },
    { item_id: 902, order_id: 1002, order_no: '53', supplier_id: 45, supplier_name: 'Uyd Ted L', product_name: 'Uyd koli', promised_date: '2026-07-19',
      gecikme_gun: 72, delivery_status: 'Hiç', quantity: 5, received_qty: 0, acik_tutar_try: 61_200, kur_yok: false },
  ]
  const RISK5 = { ...RISK, gecikmis_kalem_items: KALEMLER, totals: { gecikmis_kalem: { durum: 'hesaplandi', count: 2, kural: 'gecikmiş açık kalem tanımı' } } }
  const sunucu: Handler = (url, init) => (url.pathname === '/api/analytics/risk' ? { status: 200, body: RISK5 } : uyumlu(url, init))

  it('başlık sayısı = listedeki satır sayısı (beş tür; kalem satırı kalem adı + teslim durumu)', async () => {
    ekran('telefon')
    mockServer(sunucu)
    renderApp('/risk')
    // tek kaynak 1 + gecikmiş sipariş 1 + faturası gelmemiş 1 + onay kaydı boş 1 + gecikmiş açık kalem 2
    await waitFor(() => expect(screen.getByTestId('mobil-risk-toplam').textContent).toBe('6 konu'))
    const satirlar = [...document.querySelectorAll('.dui-touchlist button')].map((b) => b.textContent ?? '')
    expect(satirlar).toHaveLength(6)
    expect(screen.queryByTestId('liste-siniri')).toBeNull()
    const k = satirlar.find((t) => /Uyd Ted K · 109 gün gecikti/.test(t))!
    expect(k).toMatch(/Uyd film · Kısmi · 6\.000 \/ 10\.000/)
    expect(satirlar.find((t) => /Uyd Ted L/.test(t))).toMatch(/Uyd koli · Teslim edilmedi/)
    const i = (re: RegExp) => satirlar.findIndex((t) => re.test(t))
    expect(i(/Sipariş 52 ·/)).toBeLessThan(i(/Uyd Ted K/))          // gecikmiş sipariş → gecikmiş kalem → faturasız
    expect(i(/Uyd Ted L/)).toBeLessThan(i(/Tedarikçi Y/))
  })

  it('B4 geriye uyumlu: yeni kalem:<id> anahtarı açılır ve yalnız kimlikle paylaşılır; eski anahtar biçimleri aynen çözülür', async () => {
    const { anahtarCoz } = await import('../pages/mobil/bekleyenler')
    expect(anahtarCoz('kalem:901')).toEqual({ tur: 'kalem', kimlik: 901 })
    for (const eski of ['gecikmis:1001', 'fatura:45', 'onay:2002', 'tekkaynak:77'])
      expect(anahtarCoz(eski)).toEqual({ tur: eski.split(':')[0], kimlik: Number(eski.split(':')[1]) })
    expect(anahtarCoz('kalem:Uyd film')).toBeNull()
    ekran('telefon')
    const writeText = vi.fn(async () => {})
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
    mockServer(sunucu)
    renderApp('/risk?risk=kalem%3A901')
    expect(await screen.findByRole('heading', { name: /Uyd Ted K · 109 gün gecikti/ })).toBeInTheDocument()
    expect(screen.getByText('gecikmiş açık kalem tanımı')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Kalemi aç' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Sorumluya ilet/ }))
    await waitFor(() => expect(writeText).toHaveBeenCalledTimes(1))
    const u = new URL(String((writeText.mock.calls[0] as unknown[])[0]))
    expect(Object.fromEntries(u.searchParams)).toEqual({ risk: 'kalem:901' })
    expect(decodeURIComponent(u.search)).not.toMatch(/Uyd|film|412/)
  })
})
