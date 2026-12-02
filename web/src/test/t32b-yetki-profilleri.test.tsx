import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ADMIN, COMPANIES, bilgiMetni, mockServer, renderApp, type Handler } from './harness'
import { MeContext } from '../auth/MeContext'
import { parseMe } from '../auth/session'
import { DisaAktarDugmesi } from '../components/IndirmeBildirimi'

/**
 * Tur 32-B (Mesaj 22 arayüz yarısı) — yetki profilleri. Sözleşme docs/YETKI-API.md. GÜVENLİK SUNUCUDA: arayüz yalnız
 * /me'nin açık ekran listesine göre menüyü kurar, kapalı ekranda "açık değil" der, "N kayıt gizlendi" gibi sızdıran
 * sayı yazmaz. Fixture UYDURMA (gerçek firma/kişi adı yok).
 */
afterEach(() => vi.unstubAllGlobals())

const TUM_EKRAN = ['ozet', 'bulgular', 'risk', 'siparisler', 'tedarikciler', 'urunler', 'teklifler', 'analizler', 'ekip', 'raporlar', 'iceri_aktar', 'ayarlar']
const ACIK_KAPSAM = { tum_firmalar: true, firmalar: [], tum_siparis_tipleri: true, siparis_tipleri: [], ek_kurallar: [] }

/** Yönetici /me (32-A biçimi): tüm ekranlar, kısıtsız kapsam. */
const YONETICI_ME = {
  ...ADMIN,
  firmalar: COMPANIES,
  tum_firmalar: true,
  profil: { id: 1, ad: 'Yönetici', tur: 'yerlesik', yonetici: true },
  ekranlar: TUM_EKRAN,
  ozel_anahtarlar: ['ekip.kisi', 'export.excel'],
  kapsam: ACIK_KAPSAM,
  kapsam_kisitli: false,
  kapsam_surumu: 'y1',
  yonetici_adlari: ['Uydurma Yonetici', 'Deneme Yonetici'],
  onizleme: null,
}

/** Kısıtlı izleyici: Risk, Analizler, Ekip, Yönetim kapalı; firma 3 + tip PO001/PO003 + 1 ek kural. */
function kisitliMe(o: Record<string, unknown> = {}) {
  return {
    id: 7,
    username: 'deneme',
    role: 'viewer',
    must_change_password: false,
    firmalar: [COMPANIES[0]],
    tum_firmalar: false,
    veri_yetkisi: [
      { field: 'evrak_tipi', label: 'Evrak tipi', values: [{ value: 'PO001', label: 'PO001' }, { value: 'PO003', label: 'PO003' }] },
      { field: 'urun_grubu', label: 'Ürün grubu', values: [{ value: 'AMB', label: 'Ambalaj' }] },
    ],
    veri_yetkisi_kapsam_disi: ['teklif', 'talep', 'cari'],
    profil: { id: 4, ad: 'Deneme satınalma', tur: 'normal', yonetici: false },
    ekranlar: ['ozet', 'bulgular', 'siparisler', 'tedarikciler', 'urunler', 'teklifler', 'raporlar'],
    ozel_anahtarlar: [],
    kapsam: {
      tum_firmalar: false,
      firmalar: [{ id: 3, ad: 'Üç A.Ş.' }],
      tum_siparis_tipleri: false,
      siparis_tipleri: ['PO001', 'PO003'],
      ek_kurallar: [{ field: 'urun_grubu', label: 'Ürün grubu', values: [{ value: 'AMB', label: 'Ambalaj' }] }],
    },
    kapsam_kisitli: true,
    kapsam_surumu: 'k1',
    yonetici_adlari: ['Uydurma Yonetici', 'Deneme Yonetici'],
    onizleme: null,
    ...o,
  }
}

function sunucu(me: unknown | (() => unknown), ek?: Handler) {
  return mockServer((url, init) => {
    const r = ek?.(url, init)
    if (r) return r
    if (url.pathname === '/api/auth/me') return { status: 200, body: typeof me === 'function' ? (me as () => unknown)() : me }
    if (url.pathname === '/api/analytics/companies') return { status: 200, body: COMPANIES }
    return undefined
  })
}

const navLinkAdlari = () =>
  screen
    .getAllByRole('link')
    .map((a) => a.textContent?.trim() ?? '')
    .filter(Boolean)

describe('Menü /me açık ekranlarından', () => {
  it('kapalı ekran menüde HİÇ yok (üst çubuk, alt çubuk, Daha fazla, yönetim); Risk sayacı çizilmez', async () => {
    const { calls } = sunucu(kisitliMe())
    renderApp('/ozet')
    await screen.findByRole('navigation', { name: 'Ana gezinme' })
    const adlar = navLinkAdlari()
    for (const ad of ['Özet', 'Siparişler', 'Raporlar']) expect(adlar.some((a) => a.startsWith(ad))).toBe(true)
    for (const ad of ['Risk', 'Analizler', 'Ekip', 'Ayarlar', 'İçeri Aktar']) expect(adlar.some((a) => a.startsWith(ad))).toBe(false)
    // risk/uyum uçları ortak veri ucudur (Özet de kullanır); kabuğun Risk sayacı ise Risk kapalıyken hiç çizilmez
    expect(screen.queryByTestId('risk-sayac')).toBeNull()
    expect(calls.some((c) => c.path === '/api/import/runs')).toBe(false)
  })

  it('"g e" kısayolu Ekip kapalıyken gezinmez', async () => {
    sunucu(kisitliMe())
    renderApp('/ozet')
    await screen.findByRole('navigation', { name: 'Ana gezinme' })
    fireEvent.keyDown(document, { key: 'g' })
    fireEvent.keyDown(document, { key: 'e' })
    expect(screen.getByTestId('location')).toHaveTextContent(/^\/ozet/)
  })

  it('eski /me (ekran listesi yok) → eski rol davranışı: yöneticide tüm menü', async () => {
    sunucu(ADMIN)
    renderApp('/ozet')
    await screen.findByRole('navigation', { name: 'Ana gezinme' })
    const adlar = navLinkAdlari()
    for (const ad of ['Risk', 'Analizler', 'Ekip']) expect(adlar.some((a) => a.startsWith(ad))).toBe(true)
  })

  it('yalnız Ekip açık: açılış sayfası Ekip', async () => {
    sunucu(kisitliMe({ ekranlar: ['ekip'] }))
    renderApp('/')
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent(/^\/ekip/))
  })
})

describe('Kapalı ekran sayfası', () => {
  it('doğrudan adres: "Bu ekran profilinize açık değil · Erişim için: yöneticiler"; ekranın verisi hiç istenmez', async () => {
    const { calls } = sunucu(kisitliMe())
    renderApp('/ekip')
    const sayfa = await screen.findByTestId('ekran-kapali')
    expect(sayfa).toHaveTextContent('Bu ekran profilinize açık değil')
    expect(sayfa).toHaveTextContent('Erişim için: Uydurma Yonetici, Deneme Yonetici')
    expect(within(sayfa).getByRole('link', { name: 'Özet’e dön' })).toBeInTheDocument()
    expect(calls.some((c) => c.path.startsWith('/api/ekip'))).toBe(false)
    // sızdıran sayı yok
    expect(document.body.textContent).not.toMatch(/gizlendi|kayıt daha/)
  })

  it('Ayarlar yalnız Yönetici: izleyicide aynı "açık değil" sayfası, ayar istekleri yok', async () => {
    const { calls } = sunucu(kisitliMe())
    renderApp('/ayarlar/erisim/kullanicilar')
    expect(await screen.findByTestId('ekran-kapali')).toBeInTheDocument()
    expect(calls.some((c) => c.path === '/api/auth/users' || c.path === '/api/auth/profiller')).toBe(false)
  })
})

describe('Kapsam çipi', () => {
  it('kısıtlı kapsamda kilitli "Kapsam: …" çipi + (i) profil adı; eski "· yetki" çipleri çizilmez', async () => {
    sunucu(kisitliMe())
    renderApp('/ozet')
    const cip = await screen.findByTestId('kapsam-cipi')
    expect(cip).toHaveTextContent('Kapsam:')
    expect(cip).toHaveTextContent('UC · PO001, PO003 · +1 kural')
    const bilgi = bilgiMetni(cip)
    expect(bilgi).toContain('Profiliniz: Deneme satınalma.')
    expect(bilgi).toContain('Ürün grubu: Ambalaj')
    expect(bilgi).toContain('Kapsamı yalnız yönetici değiştirir.')
    expect(screen.queryByTestId('yetki-cipi')).toBeNull()
    expect(screen.queryByTestId('firma-kilit')).toBeNull()
    expect(document.body.textContent).not.toMatch(/gizlendi|kayıt daha/)
  })

  it('kısıtsız kapsamda (kapsam_kisitli=false) çip yok', async () => {
    sunucu(YONETICI_ME)
    renderApp('/ozet')
    await screen.findByRole('navigation', { name: 'Ana gezinme' })
    expect(screen.queryByTestId('kapsam-cipi')).toBeNull()
  })

  it('kapsam_surumu değişince "Yetkiniz güncellendi." + yeni kapsam; 403 sonrası /me yeniden sorulur', async () => {
    let surum = 'k1'
    let kpiIstek = 0
    sunucu(
      () => kisitliMe({ kapsam_surumu: surum, firmalar: surum === 'k1' ? [COMPANIES[0]] : COMPANIES, kapsam: { ...kisitliMe().kapsam, firmalar: surum === 'k1' ? [{ id: 3, ad: 'Üç A.Ş.' }] : [{ id: 3, ad: 'Üç A.Ş.' }, { id: 5, ad: 'Beş Ltd.' }] } }),
      (url) => {
        if (url.pathname !== '/api/analytics/kpis') return undefined
        kpiIstek += 1
        // ilk istek: kapsam değişti → sunucu 403 (ekran_kapali) — arayüz /me'yi yeniden sorar
        if (kpiIstek === 1) {
          surum = 'k2'
          return { status: 403, body: { detail: 'Bu ekran profilinize açık değil', ekran_kapali: true, gereken_ekranlar: ['ozet'] } }
        }
        return undefined
      },
    )
    renderApp('/ozet')
    const serit = await screen.findByTestId('yetki-guncellendi')
    expect(serit).toHaveTextContent('Yetkiniz güncellendi.')
    expect(serit).toHaveTextContent('Kapsam: UC, BS · PO001, PO003 · +1 kural')
    fireEvent.click(within(serit).getByRole('button', { name: /Tamam/ }))
    expect(screen.queryByTestId('yetki-guncellendi')).toBeNull()
  })

  it('ilk yüklemede şerit çıkmaz', async () => {
    sunucu(kisitliMe())
    renderApp('/ozet')
    await screen.findByTestId('kapsam-cipi')
    expect(screen.queryByTestId('yetki-guncellendi')).toBeNull()
  })
})

describe('Excel’e aktarma', () => {
  const da = { etiket: 'Excel’e aktar', secimli: false, hedef: '/x.xlsx', calistir: () => {} }
  // Tur 52 P0 (Mesaj 40 kural B, KAPI): kapalı eylem GİZLENMEZ — kilitli + neden (sunucu yine 403)
  it('profilde kapalıysa dışa aktarma düğmesi kilitli (kesik çizgi + neden), tıklama indirmez; açıksa normal', () => {
    const kapali = parseMe(kisitliMe())
    const v = render(
      <MeContext.Provider value={kapali}>
        <DisaAktarDugmesi da={da} testId="dis" />
      </MeContext.Provider>,
    )
    const kilitli = screen.getByTestId('dis')
    expect(kilitli).toHaveAttribute('aria-disabled', 'true')
    expect(kilitli).toHaveAttribute('data-kilitli', 'true')
    expect(kilitli.getAttribute('title')).toMatch(/Excel kilitli: Rolünüzde Excel’e aktarma kapalı/)
    expect(kilitli).not.toHaveAttribute('data-url')
    v.unmount()
    render(
      <MeContext.Provider value={parseMe(kisitliMe({ ozel_anahtarlar: ['export.excel'] }))}>
        <DisaAktarDugmesi da={da} testId="dis" />
      </MeContext.Provider>,
    )
    expect(screen.getByTestId('dis')).toBeInTheDocument()
  })
})

describe('Önizleme şeridi', () => {
  const ONIZLEME_ME = () => kisitliMe({ id: 1, username: 'admin', role: 'admin', onizleme: { profil_id: 4, profil_adi: 'Deneme satınalma' } })
  it('koyu şerit: "Önizleme · profil · salt okunur"; yönetim bağlantısı yok; Esc → çıkış ucu', async () => {
    const { calls } = sunucu(ONIZLEME_ME, (url, init) => (url.pathname === '/api/auth/profil-onizle/cik' && init.method === 'POST' ? { status: 200, body: { ok: true, onizleme_vardi: true } } : undefined))
    renderApp('/ozet')
    const serit = await screen.findByTestId('onizleme-seridi')
    expect(serit).toHaveTextContent('Önizleme')
    expect(serit).toHaveTextContent('Deneme satınalma · salt okunur')
    expect(within(serit).getByRole('button', { name: /Önizlemeden çık/ })).toBeInTheDocument()
    // salt okunur: önizlenen profilin yönetim ekranı yok → Ayarlar/İçeri Aktar bağlantısı ve yönetici istekleri yok
    expect(navLinkAdlari().some((a) => a.startsWith('Ayarlar') || a.startsWith('İçeri Aktar'))).toBe(false)
    expect(calls.some((c) => c.path === '/api/import/runs')).toBe(false)
    fireEvent.keyDown(document, { key: 'Escape' })
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.path === '/api/auth/profil-onizle/cik')).toBe(true))
  })

  it('önizleme yokken şerit yok', async () => {
    sunucu(YONETICI_ME)
    renderApp('/ozet')
    await screen.findByRole('navigation', { name: 'Ana gezinme' })
    expect(screen.queryByTestId('onizleme-seridi')).toBeNull()
  })
})

// ── Ayarlar › Yetki profilleri ───────────────────────────────────────────────────────────────────────────────────
const KATALOG = {
  ekranlar: [
    ['ozet', 'Özet', 'İzle'],
    ['bulgular', 'Bulgular', 'İzle'],
    ['risk', 'Risk', 'İzle'],
    ['siparisler', 'Siparişler', 'Kayıtlar'],
    ['tedarikciler', 'Tedarikçiler', 'Kayıtlar'],
    ['urunler', 'Ürünler', 'Kayıtlar'],
    ['teklifler', 'Teklifler', 'Kayıtlar'],
    ['analizler', 'Analizler', 'Analiz'],
    ['ekip', 'Ekip', 'Analiz'],
    ['raporlar', 'Raporlar', 'Analiz'],
    ['iceri_aktar', 'İçeri aktar', 'Yönetim'],
    ['ayarlar', 'Ayarlar', 'Yönetim'],
  ].map(([anahtar, ad, grup]) => ({ anahtar, ad, grup, yalniz_yonetici: grup === 'Yönetim' })),
  ozel_anahtarlar: [
    { anahtar: 'ekip.kisi', ad: 'Kişi bazlı veriyi görebilir', bagli_ekran: 'ekip', grup: null },
    { anahtar: 'export.excel', ad: 'Excel’e aktarma', bagli_ekran: null, grup: 'Diğer' },
  ],
  ekran_toplam: 12,
  siparis_tipi_alani: 'evrak_tipi',
}
function profil(o: Record<string, unknown>) {
  return {
    aciklama: null,
    tur: 'normal',
    yerlesik: null,
    yonetici: false,
    duzenlenebilir: true,
    silinebilir: true,
    kullanici_sayisi: 0,
    kullanicilar: [],
    tum_firmalar: true,
    firmalar: [],
    tum_siparis_tipleri: true,
    siparis_tipleri: [],
    kurallar: [],
    ekranlar: ['ozet'],
    ozel_anahtarlar: [],
    ekran_sayisi: 1,
    ekran_toplam: 12,
    olusturma: '2026-10-01 10:00:00',
    ...o,
  }
}
const PROFILLER = {
  ekran_toplam: 12,
  profiller: [
    profil({ id: 1, ad: 'Yönetici', tur: 'yerlesik', yerlesik: 'yonetici', yonetici: true, duzenlenebilir: false, silinebilir: false, kullanici_sayisi: 1, kullanicilar: ['admin'], ekranlar: TUM_EKRAN, ekran_sayisi: 12 }),
    profil({ id: 2, ad: 'İzleyici', tur: 'yerlesik', yerlesik: 'izleyici', duzenlenebilir: false, silinebilir: false, ekranlar: TUM_EKRAN.slice(0, 10), ekran_sayisi: 10 }),
    profil({
      id: 4,
      ad: 'Deneme satınalma',
      silinebilir: false,
      kullanici_sayisi: 2,
      kullanicilar: ['deneme', 'ornek'],
      tum_firmalar: false,
      firmalar: [{ id: 3, ad: 'Üç A.Ş.' }],
      tum_siparis_tipleri: false,
      siparis_tipleri: ['PO001'],
      kurallar: [
        { field: 'evrak_tipi', label: 'Evrak tipi', values: [{ value: 'PO001', label: 'PO001' }] },
        { field: 'urun_grubu', label: 'Ürün grubu', values: [{ value: 'AMB', label: 'Ambalaj' }] },
      ],
      ekranlar: ['ozet', 'siparisler'],
      ekran_sayisi: 2,
    }),
    profil({ id: 6, ad: 'Boş profil' }),
    profil({ id: 9, ad: 'veli için özel', tur: 'ozel', yerlesik: 'ozel', silinebilir: false, kullanici_sayisi: 1, kullanicilar: ['veli'], tum_firmalar: false, firmalar: [{ id: 5, ad: 'Beş Ltd.' }] }),
  ],
}
const ONIZLEME_SONUC = {
  siparis_sayisi: 42,
  tum_siparis: 100,
  firmalar: 'tum',
  siparis_tipleri: 'tum',
  tip_sayilari: [
    { value: 'PO001', label: 'Yurt içi', count: 3412 },
    { value: 'PO002', label: 'İthalat', count: 812 },
  ],
  ek_kurallar: [],
  ekran_sayisi: 0,
  ekran_toplam: 12,
  basis: {},
}
// Tur 49-Y2: `etki` = kuralın etkilediği ekranlar (sunucu filters.kural_etki_metni — tek kaynak)
const TIP_ETKI = 'Sipariş tipi kuralı: Siparişler, Açık siparişler, raporlar — teklifleri ve talepleri etkilemez; cari bakiyeler bu kuralla gösterilmez'
const ALANLAR = {
  total: 100,
  fields: [
    { field: 'evrak_tipi', label: 'Sipariş tipi', empty: 0, etki: TIP_ETKI, values: [{ value: 'PO001', label: 'PO001', count: 10 }] },
    { field: 'urun_grubu', label: 'Ürün grubu', empty: 0, etki: 'Ürün grubu kuralı: Siparişler, Açık siparişler, raporlar — teklifleri ve talepleri etkilemez', values: [{ value: 'AMB', label: 'Ambalaj', count: 10 }] },
  ],
}
const USERS = [
  { id: 1, username: 'admin', role: 'admin', is_active: 1, created_at: '2026-01-01 00:00:00', all_companies: true, firmalar: [], profil: { id: 1, ad: 'Yönetici', tur: 'yerlesik', yonetici: true } },
  { id: 2, username: 'veli', role: 'viewer', is_active: 1, created_at: '2026-01-02 00:00:00', all_companies: false, firmalar: [5], profil: { id: 9, ad: 'veli için özel', tur: 'ozel', yonetici: false } },
]

function ayarSunucu(ek?: Handler) {
  return sunucu(YONETICI_ME, (url, init) => {
    const r = ek?.(url, init)
    if (r) return r
    const p = url.pathname
    if (p === '/api/auth/profiller' && init.method === 'GET') return { status: 200, body: PROFILLER }
    if (p === '/api/auth/ekranlar') return { status: 200, body: KATALOG }
    if (p === '/api/auth/profiller/kapsam-onizleme') return { status: 200, body: ONIZLEME_SONUC }
    if (p === '/api/auth/veri-yetkisi/alanlar') return { status: 200, body: ALANLAR }
    if (p === '/api/auth/users') return { status: 200, body: USERS }
    return undefined
  })
}

describe('Ayarlar › Yetki profilleri', () => {
  // Tur 53 P0a (Mesaj 38): menü 5 grup akordeonu (sıklık sırası); Erişim = Kullanıcılar · Roller (eski "Yetki profilleri")
  it('menü (mesaj38): 5 grup sıklık sırasıyla, Erişim açık: Kullanıcılar · Roller; "Veri yetkisi" yok', async () => {
    ayarSunucu()
    renderApp('/ayarlar/erisim/kullanicilar')
    const nav = await screen.findByRole('navigation', { name: 'Ayarlar bölümleri' })
    const gruplar = within(nav)
      .getAllByRole('button')
      .map((b) => b.textContent?.replace(/\d+$/, '').trim())
    expect(gruplar).toEqual(['Veri bakımı', 'Tanımlar', 'Erişim', 'Hesap kuralları', 'Sistem'])
    const adlar = within(nav)
      .getAllByRole('link')
      .map((b) => b.textContent?.replace(/\d+$/, '').trim())
    expect(adlar).toEqual(['Ayarlar', 'Kullanıcılar', 'Roller'])
    expect(within(nav).queryByText('Veri yetkisi')).not.toBeInTheDocument()
    expect(within(nav).getByText('Veri düzeltme')).toBeInTheDocument() // kapalı grupta da DOM'da (gizli)
  })

  it('liste: ad, yerleşik kilidi, kullanıcı sayısı, kapsam çipleri, "N / 12"', async () => {
    ayarSunucu()
    renderApp('/ayarlar?bolum=yetki-profilleri')
    const t = await screen.findByRole('grid', { name: 'Roller' })
    const satir = (ad: string) => within(t).getByRole('button', { name: ad }).closest('[role="row"]') as HTMLElement
    expect(satir('Yönetici')).toHaveTextContent('yerleşik')
    expect(satir('Yönetici')).toHaveTextContent('12 / 12')
    expect(satir('Deneme satınalma')).toHaveTextContent('Firma UC')
    expect(satir('Deneme satınalma')).toHaveTextContent('PO001')
    expect(satir('Deneme satınalma')).toHaveTextContent('+1 kural')
    expect(satir('Deneme satınalma')).toHaveTextContent('2 / 12')
    expect(satir('Boş profil')).toHaveTextContent('Tüm firmalar')
    expect(satir('Boş profil')).toHaveTextContent('Tüm tipler')
  })

  // Tur 47-O: Siparişler'den bölünen ekranlar (Açık siparişler, Talepler) "Yalnız özet ve siparişler"de birlikte açılır;
  // "Yalnız KPI ekranları" onları Siparişler gibi açmaz (Kayıtlar grubu)
  it('hazır seçim: "Yalnız özet ve siparişler" Açık siparişler ve Talepler’i de açar; KPI seçimi Siparişler’le tutarlı', async () => {
    const user = userEvent.setup()
    const ek = [
      { anahtar: 'acik_siparisler', ad: 'Açık siparişler', grup: 'Kayıtlar', yalniz_yonetici: false },
      { anahtar: 'talepler', ad: 'Talepler', grup: 'Kayıtlar', yalniz_yonetici: false },
    ]
    const kat = { ...KATALOG, ekranlar: [...KATALOG.ekranlar.slice(0, 4), ...ek, ...KATALOG.ekranlar.slice(4)], ekran_toplam: 14 }
    ayarSunucu((url) => (url.pathname === '/api/auth/ekranlar' ? { status: 200, body: kat } : undefined))
    renderApp('/ayarlar?bolum=yetki-profilleri')
    await user.click(await screen.findByRole('button', { name: 'Rol ekle' }))
    const d = await screen.findByTestId('profil-duzenleyici')
    await user.click(within(d).getByRole('button', { name: 'Yalnız özet ve siparişler' }))
    for (const ad of [/^Özet/, /^Siparişler/, /^Açık siparişler/, /^Talepler/]) expect(within(d).getByRole('checkbox', { name: ad })).toBeChecked()
    expect(within(d).getByRole('checkbox', { name: /^Tedarikçiler/ })).not.toBeChecked()
    await user.click(within(d).getByRole('button', { name: 'Yalnız KPI ekranları' }))
    for (const ad of [/^Siparişler/, /^Açık siparişler/, /^Talepler/]) expect(within(d).getByRole('checkbox', { name: ad })).not.toBeChecked()
  })

  it('düzenleyici: Ekip kapalıyken "Kişi bazlı veri" kapalı; Ayarlar yalnız Yönetici; hazır ayarlar; kayıt tam gövdeyle', async () => {
    const user = userEvent.setup()
    const { calls } = ayarSunucu((url, init) => (url.pathname === '/api/auth/profiller' && init.method === 'POST' ? { status: 200, body: profil({ id: 77, ad: 'Yeni deneme' }) } : undefined))
    renderApp('/ayarlar?bolum=yetki-profilleri')
    await user.click(await screen.findByRole('button', { name: 'Rol ekle' }))
    const d = await screen.findByTestId('profil-duzenleyici')
    expect(within(d).getByTestId('ekran-sayaci')).toHaveTextContent('0 / 12 ekran')
    const kisi = within(d).getByRole('checkbox', { name: 'Kişi bazlı veriyi görebilir' })
    expect(kisi).toBeDisabled()
    expect(within(d).getByRole('checkbox', { name: /^Ayarlar/ })).toBeDisabled()
    expect(within(d).getByRole('checkbox', { name: /^İçeri aktar/ })).toBeDisabled()
    await user.click(within(d).getByRole('checkbox', { name: 'Ekip' }))
    expect(kisi).toBeEnabled()
    await user.click(kisi)
    expect(kisi).toBeChecked()
    // Ekip kapanınca kişi izni de kapanır
    await user.click(within(d).getByRole('checkbox', { name: 'Ekip' }))
    expect(kisi).not.toBeChecked()
    expect(kisi).toBeDisabled()
    await user.click(within(d).getByRole('button', { name: 'Tümünü aç' }))
    expect(within(d).getByTestId('ekran-sayaci')).toHaveTextContent('10 / 12 ekran')
    await user.click(within(d).getByRole('button', { name: 'Yalnız KPI ekranları' }))
    expect(within(d).getByTestId('ekran-sayaci')).toHaveTextContent('6 / 12 ekran')
    await user.click(within(d).getByRole('button', { name: 'Yalnız özet ve siparişler' }))
    expect(within(d).getByTestId('ekran-sayaci')).toHaveTextContent('2 / 12 ekran')
    await user.selectOptions(within(d).getByRole('combobox', { name: 'Başka rolden kopyala' }), '4')
    expect(within(d).getByTestId('ekran-sayaci')).toHaveTextContent('2 / 12 ekran')
    await user.click(within(d).getByRole('checkbox', { name: /^Excel indirir/ }))
    // kapsam: firma seçili (Beş) + sipariş tipi seçili (PO001, kayıt adediyle)
    await user.type(within(d).getByRole('textbox', { name: 'Rol adı' }), 'Yeni deneme')
    await user.click(within(within(d).getByRole('radiogroup', { name: 'Firma' })).getByRole('radio', { name: 'Seçili' }))
    await user.click(await within(d).findByRole('checkbox', { name: /Beş Ltd\./ }))
    const tipGrubu = within(d).getByRole('radiogroup', { name: 'Sipariş tipi' })
    expect(within(d).queryByText(TIP_ETKI)).toBeNull()                      // tüm tipler: kural yok → ipucu yok
    await user.click(within(tipGrubu).getByRole('radio', { name: 'Seçili' }))
    expect(within(d).getByText(TIP_ETKI)).toBeInTheDocument()              // Tur 49-Y2: hangi ekranları etkilediği tek satır
    const po1 = await within(d).findByRole('checkbox', { name: /PO001/ })
    expect(po1.closest('label')).toHaveTextContent('3.412')
    await user.click(po1)
    await waitFor(() => expect(within(d).getByTestId('profil-onizleme')).toHaveTextContent('PO001 siparişleri'))
    expect(calls.some((c) => c.path === '/api/auth/profiller/kapsam-onizleme' && c.method === 'POST')).toBe(true)
    await user.click(within(d).getByRole('button', { name: /^Kaydet/ }))
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.path === '/api/auth/profiller')).toBe(true))
    expect(calls.find((c) => c.method === 'POST' && c.path === '/api/auth/profiller')!.body).toEqual({
      ad: 'Yeni deneme',
      aciklama: null,
      tum_firmalar: false,
      firmalar: [5],
      kurallar: [{ field: 'evrak_tipi', values: ['PO001'] }],
      ekranlar: ['export.excel', 'ozet', 'siparisler'],
    })
  })

  it('Tur 38: ekran kataloğu gelmezse "Yeni profil" / satır tıklaması SESSİZ kalmaz — neden + Yeniden dene; katalog gelince düzenleyici açılır', async () => {
    const user = userEvent.setup()
    let katalogVar = false
    const { calls } = ayarSunucu((url) => (url.pathname === '/api/auth/ekranlar' && !katalogVar ? { status: 500, body: { detail: 'katalog bozuk' } } : undefined))
    renderApp('/ayarlar?bolum=yetki-profilleri')
    const t = await screen.findByRole('grid', { name: 'Roller' })
    await waitFor(() => expect(calls.some((c) => c.path === '/api/auth/ekranlar')).toBe(true))
    // düğme kapalı değil: tıklanır ve bir şey olur
    await user.click(screen.getAllByRole('button', { name: 'Rol ekle' })[0]!)
    const not = await screen.findByTestId('katalog-yok')
    expect(not).toHaveTextContent('Ekran kataloğu alınamadı')
    expect(screen.queryByTestId('profil-duzenleyici')).toBeNull()
    // geri → listede mevcut profile tıklama da aynı nedeni gösterir
    await user.click(within(not).getByRole('button', { name: 'Roller' }))
    await user.click(within(await screen.findByRole('grid', { name: 'Roller' })).getByRole('button', { name: 'Deneme satınalma' }))
    expect(await screen.findByTestId('katalog-yok')).toBeInTheDocument()
    katalogVar = true
    await user.click(within(screen.getByTestId('katalog-yok')).getByRole('button', { name: 'Tekrar dene' }))
    const d = await screen.findByTestId('profil-duzenleyici')
    expect(within(d).getByRole('textbox', { name: 'Rol adı' })).toHaveValue('Deneme satınalma')
    void t
  })

  it('yerleşik profil: düzenlenmez, silinmez, kopyalanır', async () => {
    const user = userEvent.setup()
    const { calls } = ayarSunucu((url, init) => (url.pathname === '/api/auth/profiller/2/kopyala' && init.method === 'POST' ? { status: 200, body: profil({ id: 88, ad: 'İzleyici kopyası' }) } : undefined))
    renderApp('/ayarlar?bolum=yetki-profilleri')
    await user.click(within(await screen.findByRole('grid', { name: 'Roller' })).getByRole('button', { name: 'İzleyici' }))
    const d = await screen.findByTestId('profil-duzenleyici')
    expect(within(d).queryByRole('button', { name: /^Kaydet/ })).toBeNull()
    expect(within(d).queryByTestId('profil-sil')).toBeNull()
    expect(within(d).queryByRole('textbox', { name: 'Rol adı' })).toBeNull()
    expect(within(d).getByRole('checkbox', { name: 'Özet' })).toBeDisabled()
    await user.click(within(d).getByRole('button', { name: 'Kopyala' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.path === '/api/auth/profiller/2/kopyala')).toBe(true))
  })

  it('silme: kullanımdaki profilde düğme kapalı + (i) kullanıcı adları; kullanıcısız profil onayla silinir', async () => {
    const user = userEvent.setup()
    const { calls } = ayarSunucu((url, init) => (url.pathname === '/api/auth/profiller/6' && init.method === 'DELETE' ? { status: 200, body: { ok: true } } : undefined))
    renderApp('/ayarlar?bolum=yetki-profilleri')
    const t = await screen.findByRole('grid', { name: 'Roller' })
    await user.click(within(t).getByRole('button', { name: 'Deneme satınalma' }))
    let d = await screen.findByTestId('profil-duzenleyici')
    expect(within(d).getByTestId('profil-sil')).toBeDisabled()
    expect(bilgiMetni(d.querySelector('.dui-toolbar')!)).toContain('deneme, ornek')
    await user.click(within(d).getByRole('button', { name: 'Roller' }))
    await user.click(within(await screen.findByRole('grid', { name: 'Roller' })).getByRole('button', { name: 'Boş profil' }))
    d = await screen.findByTestId('profil-duzenleyici')
    await user.click(within(d).getByTestId('profil-sil'))
    const dlg = await screen.findByRole('dialog')
    expect(dlg).toHaveTextContent('Boş profil silinsin mi?')
    expect(dlg).toHaveTextContent('Bu rolde kişi yok.')
    expect(calls.some((c) => c.method === 'DELETE')).toBe(false)
    await user.click(within(dlg).getByRole('button', { name: 'Sil' }))
    await waitFor(() => expect(calls.filter((c) => c.method === 'DELETE').map((c) => c.path)).toEqual(['/api/auth/profiller/6']))
  })

  it('"Bu profille önizle" önizleme ucunu çağırır', async () => {
    const user = userEvent.setup()
    const { calls } = ayarSunucu((url, init) => (url.pathname === '/api/auth/profil-onizle' && init.method === 'POST' ? { status: 200, body: { ok: true } } : undefined))
    renderApp('/ayarlar?bolum=yetki-profilleri')
    await user.click(within(await screen.findByRole('grid', { name: 'Roller' })).getByRole('button', { name: 'Deneme satınalma' }))
    await user.click(await screen.findByTestId('profille-onizle'))
    await waitFor(() => expect(calls.find((c) => c.path === '/api/auth/profil-onizle')?.body).toEqual({ profile_id: 4 }))
  })
})

describe('Ayarlar › Kullanıcılar · profil', () => {
  it('Profil sütunu + "neden tek profil" (i); özel kapsam → Profil olarak kaydet', async () => {
    const user = userEvent.setup()
    const { calls } = ayarSunucu((url, init) => (url.pathname === '/api/auth/users/2/ozel-kapsam/profil-yap' && init.method === 'POST' ? { status: 200, body: { ok: true } } : undefined))
    renderApp('/ayarlar/erisim/kullanicilar')
    const t = await screen.findByRole('grid', { name: 'Kullanıcılar' })
    expect(bilgiMetni(within(t).getByRole('columnheader', { name: /Profil/ }))).toContain('Kullanıcının ne gördüğü tek yerden okunur.')
    await waitFor(() => expect(within(t).getAllByTestId('profil-hucre')[0]).toHaveTextContent('Yönetici'))
    expect(within(t).getAllByTestId('profil-hucre')[1]).toHaveTextContent('Özel kapsam')
    await user.click(within(t).getByRole('button', { name: 'Profil olarak kaydet' }))
    const dlg = await screen.findByRole('dialog')
    expect(dlg).toHaveTextContent('veli bu profile geçer.')
    await user.type(within(dlg).getByRole('textbox', { name: 'Profil adı' }), 'Beş ithalat')
    await user.click(within(dlg).getByRole('button', { name: 'Kaydet' }))
    await waitFor(() => expect(calls.find((c) => c.path === '/api/auth/users/2/ozel-kapsam/profil-yap')?.body).toEqual({ ad: 'Beş ithalat' }))
  })

  it('son yönetici: seçicide diğer profiller kapalı + tek satır neden', async () => {
    const user = userEvent.setup()
    ayarSunucu()
    renderApp('/ayarlar/erisim/kullanicilar')
    const t = await screen.findByRole('grid', { name: 'Kullanıcılar' })
    await user.click(within(t).getByRole('button', { name: 'admin' }))
    const secici = await screen.findByRole('combobox', { name: 'Profil' })
    await waitFor(() => expect(within(secici).getAllByRole('option').length).toBeGreaterThan(1))
    for (const o of within(secici).getAllByRole('option')) expect((o as HTMLOptionElement).disabled).toBe(o.textContent?.startsWith('Yönetici') ? false : true)
    expect(screen.getByTestId('son-yonetici')).toHaveTextContent('Son yönetici. En az bir kullanıcı Yönetici kalmalı.')
    // başkasının özel kapsamı seçeneklerde yok
    expect(within(secici).queryByRole('option', { name: /Özel kapsam/ })).toBeNull()
  })
})

// ── 31-C arayüz ekleri ─────────────────────────────────────────────────────────────────────────────────────────
describe('31-C: Ekip / Kişi eşleme ekleri', () => {
  // Tur 53 P4: öneri kartları (ve belirsiz rozeti) Kişi eşleme'den Veri düzeltme › Benzer adlar'a taşındı (P3,
  // veri/KisiTekrarlari); rozet testi orada. Burada: öneri verisi gelse de Kişi eşleme öneri kartı çizmez.
  it('kişi önerisi (belirsiz dahil) Kişi eşleme ekranında çizilmez — Benzer adlar işi', async () => {
    ayarSunucu((url) =>
      url.pathname === '/api/ekip/kisi-esleme'
        ? {
            status: 200,
            body: {
              oneriler: [
                { tur: 'bas_harf_soyad', otomatik: false, guven: 0.5, anahtarlar: ['A KURT', 'AHMET KURT'], yazimlar: ['A. Kurt', 'Deneme Kurt'], kayit: 12, neden: 'baş harf + soyad; kısa biçim birden çok kişiye uyuyor', belirsiz: true },
                { tur: 'harf_katlama', otomatik: true, guven: 0.95, anahtarlar: ['DENEME BIR'], yazimlar: ['Deneme Bir', 'DENEME BIR'], kayit: 9, neden: 'büyük/küçük harf', belirsiz: false },
              ],
              olasi_tekrar: 2,
              gruplar: [],
              kodlar: {},
              kisiler: [],
            },
          }
        : undefined,
    )
    renderApp('/ayarlar?bolum=kisi-esleme')
    expect(await screen.findByText('Kişi yok')).toBeInTheDocument()
    expect(screen.queryAllByTestId('esleme-oneri')).toHaveLength(0)
    expect(screen.queryByText('belirsiz eşleşme')).toBeNull()
  })

  it('talepçi: suzgec_uygulanmadi → tek satır not + (i); kapsam eski_alandan → (i) içinde "N kayıt eski satınalmacı alanından"', async () => {
    const OZET = {
      rol: 'talepci',
      rol_etiket: 'Talepçi',
      veri_var: true,
      bos_durum: null,
      kapsam: { alan: 'Talepçi', birim: 'talep', toplam: 10, dolu: 10, oran_pct: 100, tutar_oran_pct: null, eski_alandan: 4 },
      kapsam_uyari: null,
      kapsam_esik_pct: 95,
      ekip: { kisi_sayisi: 0, hacim_adet: 10, hacim_tutar_tl: null, medyanlar: {}, medyan_cizgisi: false, medyan_kisi: 0, hacim_tanimi: 'Talep adedi' },
      kpi_tanimlari: [],
      esikler: { az_veri_esik: 20, ekip_esik: 5, portfoy_fark_pct: 50, toplu_onay_adet: 5, yavas_gun: 7, yavas_tutar_mn_tl: 10, mukerrer_gun: 7 },
      olasi_tekrar: 0,
      sparkline_aylari: [],
      kisi_izni: false,
      kisiler: [],
      kilit_notu: null,
      goodhart: 'Tek göstergeyle değerlendirmeyin.',
      varsayilan_siralama: 'hacim',
      suzgec_uygulanmadi: ['f'],
      suzgec_notu: 'Talep dökümünde sipariş alanları yok; alan süzgeci talepçi rolüne uygulanmadı.',
    }
    sunucu(YONETICI_ME, (url) => (url.pathname === '/api/ekip/ozet' ? { status: 200, body: OZET } : undefined))
    renderApp('/ekip?rol=talepci&f=urun_grubu:AMB')
    const not = await screen.findByTestId('suzgec-notu')
    expect(not).toHaveTextContent('Süzgeç bu rolde uygulanmadı')
    expect(bilgiMetni(not)).toContain('alan süzgeci talepçi rolüne uygulanmadı')
    const kapsam = await screen.findByTestId('kapsam-orani')
    expect(bilgiMetni(kapsam)).toContain('4 kayıt eski satınalmacı alanından')
  })
})
