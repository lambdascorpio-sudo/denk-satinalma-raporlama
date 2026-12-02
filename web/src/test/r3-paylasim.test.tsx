/** Raporlar 3/3 (Mesaj 28 karar 7–8): alıcı satırı metni · Zamanla penceresi · Gelen raporlar kutusu · kabuk bağlantısı. */
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ADMIN, COMPANIES, excelOgesi, mockServer, renderApp, type Handler } from './harness'
import { aliciGorunumuOku, aliciMetni, gelenOzetOku, sonGonderimMetni, zamanMetni, zamanlamaOku } from '../pages/raporlar/paylasim'

const ok = (body: unknown) => ({ status: 200, body })

const HAZIR = {
  id: 'tedarikci-harcama',
  konu: 'harcama',
  soru: 'Hangi tedarikçiye ne kadar sipariş verdik?',
  aciklama: '',
  cevap: '2 tedarikçiye 3,3 Mn TRY sipariş verdik.',
  sayilar: [{ anahtar: 'harcama', ad: 'Harcama', deger: 3_300_000, birim: 'TRY', kural: 'k', n: 12, neden: null, kaynak: { uc: '/api/x' } }],
  tablo: null,
  grafik: null,
  dayanak: { kayit: 12, kur_yok: 0, veri_yok: [], kapsam_notu: null, notlar: [], uygulanmayan_suzgecler: [] },
  kapsam: { yil: null, firma: null, f: [] },
  motor_tanimi: null,
  kilit: null,
}

const ALICILAR = {
  kullanicilar: [
    { id: 1, ad: 'admin', profil: 'Yönetici', ben: true },
    { id: 5, ad: 'ayse', profil: 'Firma A satınalma', ben: false },
  ],
  profiller: [{ id: 9, ad: 'Firma A satınalma', kisi: 2 }],
  tum_kullanicilar: { tur: 'profil', id: 0, ad: 'Tüm kullanıcılar', profil: null, kisi: 3 },
}

const GELEN = {
  id: 41,
  baslik: 'Hangi <b>tedarikçiye</b> ne kadar sipariş verdik?',
  olusma: '2026-10-05 08:00',
  okundu: false,
  tur: 'hazir',
  kurulan: 'admin',
  veri_yok: false,
  kapsam: { yil: 2026, firma: null, f: [], donem: 'Yılbaşından bugüne', siklik: 'her Pzt 08:00' },
  dosya: true,
  hazir_id: 'tedarikci-harcama',
  rapor_id: null,
  cevap: '2 tedarikçiye 3,3 Mn TRY sipariş verdik.',
  ozet: {
    tur: 'hazir',
    soru: 'Hangi tedarikçiye ne kadar sipariş verdik?',
    cevap: '2 tedarikçiye 3,3 Mn TRY sipariş verdik.',
    sayilar: [
      { ad: 'Harcama', deger: 3_300_000, birim: 'TRY', n: 12, neden: null },
      { ad: 'Zamanında teslim', deger: null, birim: '%', n: null, neden: 'teslim tarihi yok' },
    ],
    sutunlar: [
      { anahtar: 'tedarikci', baslik: 'Tedarikçi', tur: 'text' },
      { anahtar: 'harcama', baslik: 'Harcama (TL)', tur: 'money' },
    ],
    satirlar: [1, 2, 3, 4, 5].map((i) => ({ tedarikci: `Ted ${i}`, harcama: i * 1000 })),
    satir_sayisi: 9,
    dayanak: { kayit: 12, kur_yok: 2, veri_yok: ['Zamanında teslim: teslim tarihi yok'], kapsam_notu: null, notlar: [] },
    veri_yok: false,
  },
}

function handler(calls: { method: string; path: string; body?: unknown }[] = [], ekstra?: Handler): Handler {
  return (url, init) => {
    const e = ekstra?.(url, init)
    if (e) return e
    calls.push({ method: String(init.method), path: url.pathname, body: typeof init.body === 'string' ? JSON.parse(init.body) : undefined })
    switch (url.pathname) {
      case '/api/auth/me':
        return ok(ADMIN)
      case '/api/analytics/companies':
        return ok(COMPANIES)
      case '/api/raporlar/katalog':
        return ok({ tabanlar: [], boyutlar: [], olculer: [], konular: [] })
      case '/api/raporlar/hazir/tedarikci-harcama':
        return ok(HAZIR)
      case '/api/raporlar/alicilar':
        return ok(ALICILAR)
      case '/api/raporlar/alici-gorunumu':
        return ok({
          hedef: { tur: url.searchParams.get('hedef_tur'), id: Number(url.searchParams.get('hedef_id')), ad: 'x', profil: null, kisi: 2 },
          ayni: false,
          kapsam: 'yalnız A01',
          bos: null,
          sayilar: [{ ad: 'Harcama', deger: 1_200_000, birim: 'TRY' }],
          rapor: null,
          ozet: null,
        })
      case '/api/raporlar/zamanlamalar':
        return ok({ id: 3, ad: HAZIR.soru, siklik: 'haftalik', gun: 0, saat: '08:00', siklik_metni: 'her Pzt 08:00', sonraki: '2026-10-12 08:00', alici_sayisi: 2, aktif: true, alicilar: [] })
      case '/api/raporlar/gelen':
        return ok({ okunmamis: 1, kayitlar: [GELEN] })
      case '/api/raporlar/gelen/sayi':
        return ok({ okunmamis: 3 })
      case '/api/raporlar/gelen/41':
        return ok(GELEN)
      case '/api/raporlar/gelen/41/okundu':
        return ok({ ok: true, id: 41 })
    }
    return undefined
  }
}

function ekran(telefon: boolean) {
  vi.stubGlobal('matchMedia', (q: string) => ({
    matches: telefon && /max-width/.test(q),
    media: q,
    onchange: null,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    addListener: () => undefined,
    removeListener: () => undefined,
    dispatchEvent: () => false,
  }))
}

beforeEach(() => {
  window.localStorage.clear()
  ekran(false)
})
afterEach(() => {
  vi.unstubAllGlobals()
})

describe('Saf mantık', () => {
  it('alıcı satırı: sizinle aynı / yalnız …: sayı / boş yetki / herkes', () => {
    const s = [{ ad: 'Harcama', deger: 3_300_000, birim: 'TRY' }]
    expect(aliciMetni({ ayni: true, kapsam: null, bos: null, sayilar: s })).toBe('sizinle aynı: Harcama 3,3 Mn TL')
    expect(aliciMetni({ ayni: false, kapsam: 'yalnız A01', bos: null, sayilar: [{ ad: 'Harcama', deger: null, birim: 'TRY' }] })).toBe('yalnız A01: Harcama veri yok')
    expect(aliciMetni({ ayni: false, kapsam: null, bos: 'Bu alıcının yetkisiyle rapor boş — görmez', sayilar: [] })).toContain('görmez')
    expect(aliciMetni(aliciGorunumuOku({ ayni: null, kapsam: 'herkes kendi yetkisiyle görür', sayilar: [] })!)).toBe('herkes kendi yetkisiyle görür')
  })

  it('zamanlama son gönderim: "N / M gitti" + boş yetki notu (0 yazılmaz)', () => {
    const z = zamanlamaOku({ id: 1, son_sonuc: { gonderilen: 3, alici: 4, bos_yetki: 1, gonderilmeyen_veri_yok: 0, hata: 0 } })!
    expect(sonGonderimMetni(z)).toBe('3 / 4 gitti · 1 kişiye boş olduğu için gitmedi')
    expect(sonGonderimMetni(zamanlamaOku({ id: 2 })!)).toBe('henüz gönderilmedi')
    expect(zamanMetni('2026-10-05 08:00')).toBe('05.10.2026 08:00')
  })

  it('gelen özeti: dayanak satırları; veri yok nedeni korunur', () => {
    const oz = gelenOzetOku(GELEN)!
    expect(oz.sayilar[1]?.deger).toBeNull()
    expect(oz.dayanak).toEqual(['12 kayıttan', 'kur yok 2 · toplamda yok', 'veri yok: Zamanında teslim: teslim tarihi yok'])
    expect(gelenOzetOku({})).toBeNull()
  })
})

describe('Gelen raporlar', () => {
  it('kutu listesi + ayrıntı: cevap, sayılar, ilk 5 satır, Excel; açınca okundu; DB metni kaçışlı', async () => {
    const calls: { method: string; path: string }[] = []
    mockServer(handler(calls))
    renderApp('/raporlar/gelen?g=41')
    expect(await screen.findByTestId('gelen-cevap')).toHaveTextContent('2 tedarikçiye 3,3 Mn TRY')
    expect(screen.getByText('İlk 5 / 9 satır')).toBeInTheDocument()
    expect(screen.getByRole('table', { name: 'Rapor tablosu' }).querySelectorAll('tbody tr')).toHaveLength(5)
    expect(screen.getByTestId('gelen-dayanak')).toHaveTextContent('kur yok 2')
    expect([...document.querySelectorAll('b')].some((b) => b.textContent === 'tedarikçiye')).toBe(false)
    expect(screen.getAllByText(/Hangi <b>tedarikçiye<\/b>/).length).toBeGreaterThan(0)
    expect(excelOgesi()).toHaveAttribute('data-url', '/api/raporlar/gelen/41/dosya')
    expect(screen.getByRole('link', { name: 'Denk’te aç' })).toHaveAttribute('href', '/raporlar/hazir/tedarikci-harcama')
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.path === '/api/raporlar/gelen/41/okundu')).toBe(true))
  })

  it('yetki daraldıysa eski kayıt içerik göstermez: "Yetkiniz değişti", sayı/tablo/Excel yok', async () => {
    const degisti = {
      id: 41, baslik: 'Eski rapor', olusma: '2026-10-01 08:00', okundu: true, tur: 'hazir', kurulan: 'admin',
      veri_yok: false, kapsam: null, dosya: false, hazir_id: 'tedarikci-harcama', rapor_id: null, cevap: null,
      yetki_degisti: true, yetki_mesaji: 'Yetkiniz değişti — bu rapor artık sizin yetkinizle görülemiyor; içerik gösterilmez',
      ozet: null,
    }
    mockServer(handler([], (url) => (url.pathname === '/api/raporlar/gelen/41' ? ok(degisti) : undefined)))
    renderApp('/raporlar/gelen?g=41')
    expect(await screen.findByText(/artık sizin yetkinizle görülemiyor/)).toBeInTheDocument()
    expect(screen.queryByTestId('gelen-cevap')).toBeNull()
    expect(screen.queryByRole('table', { name: 'Rapor tablosu' })).toBeNull()
    // Tur 50-M: tek çerçeve (karar 3–4) — Excel gizlenmez, kilitli + neden; indirme yok
    expect(excelOgesi()).toHaveAttribute('data-kilitli', 'true')
    expect(excelOgesi()).toHaveAttribute('title', 'Excel kilitli: Yetkiniz değişti')
    expect(screen.queryByText(/Sayılar sizin yetkinizle hesaplandı/)).toBeNull()
  })

  it('Tur 60-B (B5): paylaşım kaldırıldıysa "Denk’te aç" yok, durum ve neden yazılır', async () => {
    const kaldirildi = { ...GELEN, hazir_id: null, rapor_id: 77, tur: 'kayitli', rapor_erisim: 'paylasim_kaldirildi', rapor_erisim_mesaji: 'Paylaşım kaldırıldı — rapor artık sizinle paylaşılmıyor; bu kayıt gönderim anının görüntüsü' }
    mockServer(handler([], (url) => (url.pathname === '/api/raporlar/gelen/41' ? ok(kaldirildi) : undefined)))
    renderApp('/raporlar/gelen?g=41')
    expect(await screen.findByTestId('gelen-rapor-kapali')).toHaveTextContent('Paylaşım kaldırıldı')
    expect(screen.queryByRole('link', { name: 'Denk’te aç' })).toBeNull()
    expect(screen.getByTestId('gelen-not')).toHaveTextContent('rapor artık sizinle paylaşılmıyor')
  })

  it('Tur 60-B2: hedefte değilse / silindiyse rozet NEDENİ söyler, bağlantı yok', async () => {
    for (const [durum, rozet, mesaj] of [
      ['hedef_disi', 'Hedefte değilsiniz', 'Artık paylaşım hedefinde değilsiniz — paylaşım hedefleri ya da rolünüz değişti'],
      ['paylasilmiyor', 'Paylaşılmıyor', 'Rapor sizinle paylaşılmıyor — bu kayıt zamanlanmış gönderimin görüntüsü'],
      ['silindi', 'Rapor silindi', 'Rapor silindi — bu kayıt gönderim anının görüntüsü'],
    ] as const) {
      const g = { ...GELEN, hazir_id: null, rapor_id: durum === 'silindi' ? null : 77, tur: 'kayitli', rapor_erisim: durum, rapor_erisim_mesaji: mesaj }
      mockServer(handler([], (url) => (url.pathname === '/api/raporlar/gelen/41' ? ok(g) : undefined)))
      const { unmount } = renderApp('/raporlar/gelen?g=41')
      expect(await screen.findByTestId('gelen-rapor-kapali')).toHaveTextContent(rozet)
      expect(screen.queryByRole('link', { name: 'Denk’te aç' })).toBeNull()
      expect(screen.getByTestId('gelen-not')).toHaveTextContent(mesaj.split(' — ')[0] ?? mesaj)
      unmount()
      vi.unstubAllGlobals()
    }
  })

  it('Tur 60-B (B5): rapor açıksa kayıtlı raporun bağlantısı kalır', async () => {
    const acik = { ...GELEN, hazir_id: null, rapor_id: 77, tur: 'kayitli', rapor_erisim: 'acik', rapor_erisim_mesaji: null }
    mockServer(handler([], (url) => (url.pathname === '/api/raporlar/gelen/41' ? ok(acik) : undefined)))
    renderApp('/raporlar/gelen?g=41')
    expect(await screen.findByRole('link', { name: 'Denk’te aç' })).toHaveAttribute('href', '/raporlar/77')
    expect(screen.queryByTestId('gelen-rapor-kapali')).toBeNull()
  })

  it('telefonda okunur ve indirilir; Yazdır yok', async () => {
    ekran(true)
    mockServer(handler())
    renderApp('/raporlar/gelen?g=41')
    expect(await screen.findByTestId('gelen-cevap')).toBeInTheDocument()
    // Tur 50-M: telefonda tek "Eylemler" düğmesi → alt sayfada aynı 7 eylem (karar 4)
    fireEvent.click(screen.getByTestId('rapor-eylemler-dugmesi'))
    const menu = await screen.findByTestId('rapor-eylemler-menusu')
    expect(within(menu).getByRole('button', { name: 'Excel' })).not.toHaveAttribute('data-kilitli')
    expect(screen.queryByRole('button', { name: /Yazdır/ })).toBeNull()
  })

  it('kabukta "Gelen raporlar" okunmamış sayısıyla; Raporlar ekranı kapalı profilde bağlantı ve istek yok', async () => {
    const calls: { method: string; path: string }[] = []
    mockServer(handler(calls))
    renderApp('/raporlar/gelen')
    await waitFor(() => expect(screen.getByTestId('gelen-raporlar')).toHaveAccessibleName('Gelen raporlar · 3 okunmamış'))
  })

  it('Raporlar ekranı kapalı: kabuk sayacı istenmez', async () => {
    const calls: { method: string; path: string }[] = []
    const kapali = { ...ADMIN, role: 'viewer', ekranlar: ['ozet'] }
    mockServer(handler(calls, (url) => (url.pathname === '/api/auth/me' ? ok(kapali) : undefined)))
    renderApp('/ozet')
    await screen.findByRole('main')
    await new Promise((r) => setTimeout(r, 50))
    expect(screen.queryByTestId('gelen-raporlar')).toBeNull()
    expect(calls.some((c) => c.path.startsWith('/api/raporlar/gelen'))).toBe(false)
  })
})

describe('Zamanla penceresi', () => {
  it('alıcı eklenince ne göreceği sayıyla yazılır; Zamanla gövdesi sunucuya gider', async () => {
    const calls: { method: string; path: string; body?: unknown }[] = []
    mockServer(handler(calls))
    renderApp('/raporlar/hazir/tedarikci-harcama')
    // Mesaj 39: Zamanla çubukta hep görünür; rapor yüklenene dek kilitli ("Rapor yükleniyor")
    await waitFor(() => expect(screen.getByRole('button', { name: 'Zamanla' })).not.toHaveAttribute('data-kilitli'))
    fireEvent.click(screen.getByRole('button', { name: 'Zamanla' }))
    const dlg = await screen.findByRole('dialog')
    const sec = await within(dlg).findByRole('combobox', { name: 'Kişi ya da profil ekleyin' })
    await waitFor(() => expect(within(sec).getAllByRole('option').length).toBeGreaterThan(1))
    fireEvent.change(sec, { target: { value: 'profil:9' } })
    expect(await within(dlg).findByText(/yalnız A01: Harcama 1,2 Mn TL/)).toBeInTheDocument()
    expect(within(dlg).getByRole('link', { name: 'Onun gözüyle' }).getAttribute('href')).toContain('hedef_tur=profil')
    fireEvent.click(within(dlg).getAllByRole('button', { name: 'Zamanla' }).at(-1)!)
    expect(await within(dlg).findByText(/her Pzt 08:00 · sonraki gönderim 12.10.2026 08:00/)).toBeInTheDocument()
    const post = calls.find((c) => c.method === 'POST' && c.path === '/api/raporlar/zamanlamalar')
    expect(post?.body).toMatchObject({ hazir_id: 'tedarikci-harcama', siklik: 'haftalik', gun: 0, saat: '08:00', alicilar: [{ tur: 'profil', id: 9 }], veri_yoksa: 'gonder' })
  })

  it('telefonda Zamanla düğmesi yok (karar 10)', async () => {
    ekran(true)
    mockServer(handler())
    renderApp('/raporlar/hazir/tedarikci-harcama')
    expect(await screen.findByTestId('rapor-cevap')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Zamanla' })).toBeNull()
  })
})
