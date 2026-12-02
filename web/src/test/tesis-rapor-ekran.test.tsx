/**
 * Tur 77: hazır rapordaki "Tesise göre" geçişinin kararı, tesis türünün okunması ve kalan yüzeylerin kırılım okuması.
 * Saf hesapların yanında düğmenin ekrandaki davranışı da sınanır: segment, adres anahtarı, Kendin kur adresi, gizlenen
 * eylemler, kapı kapalıyken geçişin yokluğu; gelen raporda kısıtlı okuyana ham tesis kimliği gitmemesi.
 */
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler } from './harness'
import { hazirOku, konularOku, tesisGecisi, type Konu } from '../pages/raporlar/hazir'
import { canliSayi, tesisSayimi } from '../pages/raporlar/RaporSihirbazi'
import { secilemeyenler, TABAN_KART, TABAN_SIRASI, YASAK_KELIMELER } from '../pages/raporlar/sihirbaz'
import { katalogOku, tanimJson, tanimOku, BOS_TANIM, type Katalog } from '../pages/raporlar/veri'
import { parseRiskData } from '../pages/satinalma/veri'
import { parseRiskTurleri } from '../pages/satinalma/yapisal'

const ozet = (id: string, ek: Record<string, unknown> = {}) => ({ id, konu: 'k', soru: id, aciklama: '', kilit: null, motor: null, ...ek })
const konular = (...r: ReturnType<typeof ozet>[]): Konu[] => [{ anahtar: 'k', ad: 'K', raporlar: r }]
const katalog = (ek: Record<string, unknown> = {}): Katalog =>
  katalogOku({
    tabanlar: [{ key: 'tesis', title: 'Tesis', kilitli: null }, { key: 'firma', title: 'Firma', kilitli: null }],
    boyutlar: [{ dim: 'tesis', title: 'Tesis', source: 'standart' }, { dim: 'tedarikci', title: 'Tedarikçi', source: 'standart' }],
    olculer: [{ key: 'harcama', title: 'Harcama', additive: true, bicim: null, kilitli: null }],
    teklif: null,
    talep: null,
    gorunmeyen: [],
    ...ek,
  }) as Katalog
const yanit = (ek: Record<string, unknown>) => hazirOku({ id: 'r1', soru: 'S', dayanak: {}, ...ek })

describe('tesisGecisi', () => {
  const varyant = { taban: 'tesis', olculer: ['harcama'], gruplar: ['tedarikci'] }

  it('kapı kapalı: alanlar yok, geçiş yok', () => {
    expect(tesisGecisi('r1', yanit({}), konular(ozet('r1')), katalog())).toBeNull()
  })

  it('ikiz: ikiz okuyanın kataloğundaysa ona gider; değilse çizilmez', () => {
    expect(tesisGecisi('r1', yanit({ ikiz: 'r2' }), konular(ozet('r1'), ozet('r2')), katalog())).toEqual({ tur: 'ikiz', genelId: 'r1', tesisId: 'r2', secili: false })
    expect(tesisGecisi('r1', yanit({ ikiz: 'r2' }), konular(ozet('r1')), katalog())).toBeNull()
  })

  it('ikizin sayfasında geri dönüş kataloğun ters bağından', () => {
    expect(tesisGecisi('r2', yanit({ id: 'r2' }), konular(ozet('r1', { ikiz: 'r2' }), ozet('r2')), katalog())).toEqual({ tur: 'ikiz', genelId: 'r1', tesisId: 'r2', secili: true })
  })

  it('motor varyantı: tanım ve not döner', () => {
    const g = tesisGecisi('r1', yanit({ motor_varyant: varyant, motor_varyant_notu: 'Ölçü farklı' }), konular(ozet('r1')), katalog())
    expect(g?.tur).toBe('motor')
    expect(g?.tur === 'motor' && g.tanim.taban).toBe('tesis')
    expect(g?.tur === 'motor' && g.not).toBe('Ölçü farklı')
  })

  it('kısıtlı kullanıcı: varyantın türü ya da ayırımı kataloğunda yoksa geçiş yok', () => {
    const v = yanit({ motor_varyant: varyant })
    expect(tesisGecisi('r1', v, konular(ozet('r1')), katalog({ tabanlar: [{ key: 'firma', title: 'Firma', kilitli: null }] }))).toBeNull()
    expect(tesisGecisi('r1', v, konular(ozet('r1')), katalog({ boyutlar: [{ dim: 'tesis', title: 'Tesis', source: 'standart' }] }))).toBeNull()
  })
})

describe('tesis türü', () => {
  it('kayıtlı tesis tanımı okunur (eskiden tanımOku null döndürüp raporu boş açardı)', () => {
    expect(tanimOku({ taban: 'tesis', olculer: ['harcama'], gruplar: [] })?.taban).toBe('tesis')
  })

  it('sihirbaz kartı var, metinde yasak kelime yok', () => {
    expect(TABAN_SIRASI).toContain('tesis')
    for (const y of YASAK_KELIMELER) expect(JSON.stringify(TABAN_KART.tesis)).not.toContain(y)
  })

  it('teklif ve talepte alan çipi gitmez, tesis süzgeci gider', () => {
    const j = JSON.parse(tanimJson({ ...BOS_TANIM, taban: 'talep' }, { firma: null, yil: null, f: ['durum:x', 'tesis:5'] })) as { suzgec: { f: string[] } }
    expect(j.suzgec.f).toEqual(['tesis:5'])
  })

  it('canlı sayı: ayırım seçiliyken satır "tesis" diye yazılmaz', () => {
    const s = { kapsamDisi: null, kayitBirimi: 'kalem', satirlar: [{ tur: 'satir', anahtar: 1 }], toplam: { satir: 1, kalem: 21787, siparis: 13863 } } as unknown as Parameters<typeof canliSayi>[0]
    const gruplu = { ...s, toplam: { satir: 5056, kalem: 21787, siparis: 13863 } } as Parameters<typeof canliSayi>[0]
    expect(canliSayi(gruplu, 'tesis', 2, true)).toContain('Bu seçimle 5.056 satır')
    expect(canliSayi(s, 'tesis', 2, false)).toContain('Bu seçimle 1 tesis')
  })

  it('firma kovası tesis sayısına girmez, ayrı söylenir; sayfalı sonuçta "tesis" denmez', () => {
    const anahtarlar = [5, 6, -1, -2, -3]
    const s = { kapsamDisi: null, kayitBirimi: 'kalem', satirlar: anahtarlar.map((anahtar) => ({ tur: 'satir', anahtar })), toplam: { satir: 5, kalem: 9, siparis: 4 } } as unknown as NonNullable<Parameters<typeof canliSayi>[0]>
    expect(tesisSayimi(s)).toEqual({ tesis: 2, kova: 3 })
    expect(canliSayi(s, 'tesis', 2, false)).toBe('Bu seçimle 2 tesis · 3 firmada tesis atanmamış · 9 kalem · 4 sipariş')
    const parca = { ...s, toplam: { ...s.toplam, satir: 50 } }
    expect(tesisSayimi(parca)).toBeNull()
    expect(canliSayi(parca, 'tesis', 2, false)).toContain('Bu seçimle 50 satır')
  })

  it('kapı kapalıyken tesis "seçilemeyen" listesinde adıyla görünmez', () => {
    const gorunmeyen = [{ tur: 'boyut', key: 'tesis', title: 'Tesis', grup: 'hepsi', neden: 'ekran kapalı' }]
    const kapali = katalog({ boyutlar: [{ dim: 'tedarikci', title: 'Tedarikçi', source: 'standart' }], tabanlar: [{ key: 'firma', title: 'Firma', kilitli: null }], gorunmeyen })
    expect(secilemeyenler(kapali, 'firma', 'boyut').map((x) => x.key)).not.toContain('tesis')
  })
})

describe('kalan yüzeylerin kırılım okuması', () => {
  it('katalog ve yanıt alanları okunur; yoksa boş', () => {
    expect(konularOku({ konular: [{ anahtar: 'k', raporlar: [ozet('r1', { ikiz: 'r2' })] }] })[0]?.raporlar[0]?.ikiz).toBe('r2')
    expect(yanit({})?.motorVaryant).toBeNull()
  })

  it('gecikmiş sipariş satırı kırılımı taşır', () => {
    const d = parseRiskData({ old_pending_orders: [{ order_id: 1, tesis_kirilimi: [{ tesis: 'A', total_spend: 5 }] }, { order_id: 2 }] })
    expect(d?.old[0]?.tesisKirilimi).toHaveLength(1)
    expect(d?.old[1]?.tesisKirilimi).toEqual([])
  })

  it('dövizli taahhüt: satır yalnız kendi para biriminin tesislerini alır, veri olmayan tesis 0 yazılmaz', () => {
    const t = parseRiskTurleri({
      turler: {
        dovizli_taahhut: {
          para_birimleri: [{ currency: 'USD' }, { currency: 'EUR' }],
          tesis_kirilimi: [{ tesis: 'A', siparis: 1, tutarlar: { USD: 10 } }, { tesis: 'B', siparis: 2, tutarlar: { USD: 20, EUR: 30 } }],
        },
        kilit_kisi: { satirlar: [{ company_name: 'F', rol: 'onaylayan', tesis_kirilimi: [{ tesis: 'A', pay_pct: null }] }] },
      },
    })
    expect(t?.doviz[0]?.tesisKirilimi.map((k) => k.tesis)).toEqual(['A', 'B'])
    expect(t?.doviz[1]?.tesisKirilimi).toEqual([{ tesis: 'B', siparis: 2, tutarlar: { USD: 20, EUR: 30 }, tutar: 30, pb: 'EUR' }])
    expect(t?.kisi[0]?.tesisKirilimi).toHaveLength(1)
  })
})

const ok = (body: unknown) => ({ status: 200, body })
const RAPOR_ID = 'tedarikci-harcama'
const RAPOR_YOLU = `/raporlar/hazir/${RAPOR_ID}`
const VARYANT = { taban: 'tesis', olculer: ['harcama'], gruplar: ['tedarikci'] }
const KATALOG_ACIK = {
  tabanlar: [{ key: 'tesis', title: 'Tesis', kilitli: null }, { key: 'tedarikci', title: 'Tedarikçi', kilitli: null }],
  boyutlar: [{ dim: 'tesis', title: 'Tesis', source: 'standart' }, { dim: 'tedarikci', title: 'Tedarikçi', source: 'standart' }],
  olculer: [{ key: 'harcama', title: 'Harcama', additive: true, bicim: 'para', kilitli: null }],
  konular: [{ anahtar: 'k', ad: 'K', raporlar: [{ id: RAPOR_ID, konu: 'k', soru: 'Hangi tedarikçiye ne kadar?', aciklama: '', kilit: null, motor_tanimi: null }] }],
}
const KATALOG_KAPALI = {
  ...KATALOG_ACIK,
  tabanlar: [{ key: 'tedarikci', title: 'Tedarikçi', kilitli: null }],
  boyutlar: [{ dim: 'tedarikci', title: 'Tedarikçi', source: 'standart' }],
}
const HAZIR_TESIS = {
  id: RAPOR_ID,
  konu: 'k',
  soru: 'Hangi tedarikçiye ne kadar?',
  aciklama: '',
  cevap: '2 tedarikçiye sipariş verdik.',
  sayilar: [{ anahtar: 'harcama', ad: 'Harcama', deger: 100, birim: 'TRY', kural: 'k', n: 2, neden: null, kaynak: { uc: '/api/x' } }],
  tablo: null,
  grafik: null,
  dayanak: { kayit: 2, kur_yok: 0, veri_yok: [], kapsam_notu: null, notlar: [], uygulanmayan_suzgecler: [] },
  kapsam: { yil: null, firma: null, f: [] },
  motor_tanimi: null,
  motor_varyant: VARYANT,
  motor_varyant_notu: 'Ölçü tesis kırılımına göre hesaplanır',
  kilit: null,
}
const SONUC_TESIS = {
  ad: 'Rapor',
  taban: { key: 'tesis', title: 'Tesis' },
  sutunlar: [{ key: 'tedarikci', title: 'Tedarikçi', tur: 'text' }],
  gruplar: [],
  olculer: [{ key: 'harcama', title: 'Harcama', additive: true, bicim: 'para' }],
  satirlar: [{ tur: 'satir', hucreler: { tedarikci: 'Ted Tesis' }, degerler: { harcama: 100 }, kalem: 1 }],
  toplam: { degerler: { harcama: 100 }, kalem: 1, siparis: 1, satir: 1 },
  para_birimleri: [],
  dayanak: { satir: 1, kesilen_satir: 0, kalem: 1, siparis: 1, kur_yok: 0, tutar_bos: 0, kalemsiz_siparis: 0, suzgec: {}, yetki: 'alıcının veri yetkisiyle' },
  uyarilar: [],
}

function raporHandler(katalogYaniti: unknown = KATALOG_ACIK, hazirYaniti: unknown = HAZIR_TESIS): Handler {
  return (url) => {
    switch (url.pathname) {
      case '/api/auth/me':
        return ok(ADMIN)
      case '/api/analytics/companies':
        return ok(COMPANIES)
      case '/api/raporlar/katalog':
        return ok(katalogYaniti)
      case '/api/raporlar':
        return ok([])
      case '/api/raporlar/calistir':
        return ok(SONUC_TESIS)
      case `/api/raporlar/hazir/${RAPOR_ID}`:
        return ok(hazirYaniti)
    }
    return undefined
  }
}

function masaustuEkran() {
  vi.stubGlobal('matchMedia', (q: string) => ({
    matches: false,
    media: q,
    onchange: null,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    addListener: () => undefined,
    removeListener: () => undefined,
    dispatchEvent: () => false,
  }))
}

const adres = () => screen.getByTestId('location').textContent
const eylemAdlari = () => [...screen.getByTestId('rapor-eylem-cubugu').querySelectorAll<HTMLElement>('[data-eylem]')].map((b) => b.dataset.eylem)
const segment = () => screen.findByRole('radiogroup', { name: 'Rapor görünümü' })
const secenek = async (ad: string) => within(await segment()).getByRole('radio', { name: ad })

describe('"Tesise göre" ekranda', () => {
  beforeEach(() => {
    window.localStorage.clear()
    masaustuEkran()
  })
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('segment görünür; seçilince tesise_gore=1 adrese yazılır, motor tanımı çalışır; Genel anahtarı siler', async () => {
    const { calls } = mockServer(raporHandler())
    renderApp(RAPOR_YOLU)
    expect(await secenek('Genel')).toHaveAttribute('aria-checked', 'true')
    fireEvent.click(await secenek('Tesise göre'))
    await waitFor(() => expect(adres()).toBe(`${RAPOR_YOLU}?tesise_gore=1`))
    expect(await screen.findByTestId('rapor-varyant-sonuc')).toHaveTextContent('Ted Tesis')
    expect(screen.getByTestId('rapor-varyant-notu')).toHaveTextContent('Ölçü tesis kırılımına göre')
    const calistir = calls.find((c) => c.path === '/api/raporlar/calistir')
    expect(JSON.parse(new URLSearchParams(calistir?.search).get('tanim') ?? '{}').taban).toBe('tesis')
    fireEvent.click(await secenek('Genel'))
    await waitFor(() => expect(adres()).toBe(RAPOR_YOLU))
    expect(screen.queryByTestId('rapor-varyant-sonuc')).toBeNull()
  })

  it('anahtar teslim raporunun kirilim seçimiyle çakışmaz: geçiş kirilim=urun değerini silmez', async () => {
    mockServer(raporHandler())
    renderApp(`${RAPOR_YOLU}?kirilim=urun`)
    fireEvent.click(await secenek('Tesise göre'))
    await waitFor(() => expect(new URLSearchParams(adres()?.split('?')[1]).get('tesise_gore')).toBe('1'))
    expect(new URLSearchParams(adres()?.split('?')[1]).get('kirilim')).toBe('urun')
    fireEvent.click(await secenek('Genel'))
    await waitFor(() => expect(adres()).toBe(`${RAPOR_YOLU}?kirilim=urun`))
  })

  it('eski kirilim=tesis adresi Tesise göre açmaz (anahtar yalnız tesise_gore)', async () => {
    mockServer(raporHandler())
    renderApp(`${RAPOR_YOLU}?kirilim=tesis`)
    expect(await secenek('Genel')).toHaveAttribute('aria-checked', 'true')
    expect(screen.queryByTestId('rapor-varyant-sonuc')).toBeNull()
  })

  it('Tesise göre: Paylaş, Zamanla, Kaydet gizli, Kendin kur adresi varyantı taşır ve seçimi taşımaz', async () => {
    mockServer(raporHandler())
    renderApp(`${RAPOR_YOLU}?tesise_gore=1`)
    await screen.findByTestId('rapor-varyant-sonuc')
    expect(await secenek('Tesise göre')).toHaveAttribute('aria-checked', 'true')
    const liste = eylemAdlari()
    for (const e of ['paylas', 'zamanla', 'kaydet']) expect(liste).not.toContain(e)
    const kur = screen.getByTestId('rapor-eylem-cubugu').querySelector<HTMLElement>('[data-eylem="duzenle"]')!
    expect(kur).toHaveTextContent('Kendin kur’da aç')
    await waitFor(() => expect(kur.dataset.kilitli).toBeUndefined())
    fireEvent.click(kur)
    await waitFor(() => expect(adres()).toBe(`/raporlar/yeni?hazir=${RAPOR_ID}&varyant=tesis`))
  })

  it('Genel: Paylaş, Zamanla, Kaydet var', async () => {
    mockServer(raporHandler())
    renderApp(RAPOR_YOLU)
    await segment()
    const liste = eylemAdlari()
    for (const e of ['paylas', 'zamanla', 'kaydet']) expect(liste).toContain(e)
  })

  it('kapı kapalı: segment yok, tesise_gore=1 adreste olsa da motor çalışmaz, eylemler Genel gibi', async () => {
    const { calls } = mockServer(raporHandler(KATALOG_KAPALI, { ...HAZIR_TESIS, motor_varyant: null, motor_varyant_notu: null }))
    renderApp(`${RAPOR_YOLU}?tesise_gore=1`)
    expect(await screen.findByTestId('rapor-cevap')).toHaveTextContent('2 tedarikçiye')
    expect(screen.queryByTestId('rapor-tesis-gecis')).toBeNull()
    expect(screen.queryByRole('radiogroup', { name: 'Rapor görünümü' })).toBeNull()
    expect(screen.queryByTestId('rapor-varyant-sonuc')).toBeNull()
    expect(calls.some((c) => c.path === '/api/raporlar/calistir')).toBe(false)
    for (const e of ['paylas', 'zamanla', 'kaydet']) expect(eylemAdlari()).toContain(e)
  })

  it('kurucudan dönüş bağlantısı aynı görünüme döner', async () => {
    const rapor = { ...KATALOG_ACIK.konular[0]!.raporlar[0]!, motor_varyant: VARYANT }
    mockServer(raporHandler({ ...KATALOG_ACIK, konular: [{ anahtar: 'k', ad: 'K', raporlar: [rapor] }] }))
    renderApp(`/raporlar/yeni?hazir=${RAPOR_ID}&varyant=tesis&gorunum=gelismis`)
    const baglanti = await screen.findByRole('link', { name: 'hazır rapora dön' })
    const q = new URLSearchParams(baglanti.getAttribute('href')?.split('?')[1])
    expect(baglanti.getAttribute('href')?.split('?')[0]).toBe(RAPOR_YOLU)
    expect(q.get('tesise_gore')).toBe('1')
    expect(q.get('varyant')).toBeNull()
    expect(q.get('hazir')).toBeNull()
  })

  it('motor tanımı olmayan hazır rapor kurucuda Firma/Harcama ile "kopya" diye açılmaz: konunun türünden başlar', async () => {
    const rapor = { ...KATALOG_ACIK.konular[0]!.raporlar[0]!, konu: 'talep', motor_tanimi: null }
    const katalog = { ...KATALOG_ACIK, tabanlar: [...KATALOG_ACIK.tabanlar, { key: 'talep', title: 'Talep', kilitli: null }], konular: [{ anahtar: 'talep', ad: 'K', raporlar: [rapor] }] }
    const { calls } = mockServer(raporHandler(katalog))
    renderApp(`/raporlar/yeni?hazir=${RAPOR_ID}&gorunum=gelismis`)
    await waitFor(() => {
      const tanimlar = calls.filter((c) => c.path === '/api/raporlar/calistir').map((c) => JSON.parse(new URLSearchParams(c.search).get('tanim') ?? '{}').taban)
      expect(tanimlar).toContain('talep')
    })
    expect(screen.queryByText(/Başlangıç:/)).toBeNull()
    expect(screen.queryByText(/\(kopyam\)/)).toBeNull()
  })

  it('sihirbazın 2. adımında yol satırı aynı görünüme döner; gelişmişteki bağla çift olmaz', async () => {
    const rapor = { ...KATALOG_ACIK.konular[0]!.raporlar[0]!, motor_varyant: VARYANT }
    mockServer(raporHandler({ ...KATALOG_ACIK, konular: [{ anahtar: 'k', ad: 'K', raporlar: [rapor] }] }))
    renderApp(`/raporlar/yeni?hazir=${RAPOR_ID}&varyant=tesis&adim=2`)
    const baglanti = await screen.findByTestId('yol-hazir-rapora-don')
    expect(baglanti.getAttribute('href')?.split('?')[0]).toBe(RAPOR_YOLU)
    expect(new URLSearchParams(baglanti.getAttribute('href')?.split('?')[1]).get('tesise_gore')).toBe('1')
    expect(screen.queryByRole('link', { name: 'hazır rapora dön' })).toBeNull()
  })
})

describe('Gelen rapor kapsamında tesis süzgeci', () => {
  const gelen = {
    id: 41,
    baslik: 'Tesis raporu',
    olusma: '2026-10-05 08:00',
    okundu: true,
    tur: 'hazir',
    kurulan: 'admin',
    veri_yok: false,
    kapsam: { yil: 2026, firma: null, f: ['tesis:5'] },
    dosya: false,
    hazir_id: RAPOR_ID,
    rapor_id: null,
    cevap: 'Cevap metni',
    ozet: { tur: 'hazir', soru: 'S', cevap: 'Cevap metni', sayilar: [], sutunlar: [], satirlar: [], satir_sayisi: 0, dayanak: { kayit: 1, kur_yok: 0, veri_yok: [], kapsam_notu: null, notlar: [] }, veri_yok: false },
  }
  const gelenHandler = (tesisler: unknown): Handler => (url) => {
    switch (url.pathname) {
      case '/api/auth/me':
        return ok(ADMIN)
      case '/api/analytics/companies':
        return ok(COMPANIES)
      case '/api/raporlar/gelen':
        return ok({ okunmamis: 0, kayitlar: [gelen] })
      case '/api/raporlar/gelen/sayi':
        return ok({ okunmamis: 0 })
      case '/api/raporlar/gelen/41':
        return ok(gelen)
      case '/api/analytics/tesisler':
        return ok(tesisler)
    }
    return undefined
  }
  const metin = () => document.body.textContent ?? ''

  beforeEach(() => {
    window.localStorage.clear()
    masaustuEkran()
  })
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('kısıtlı okuyan: kimlik listesinde yoksa ham kimlik ve ad yazılmaz, süzgecin varlığı söylenir', async () => {
    mockServer(gelenHandler({ basis: { boyut_acik: true }, tesisler: [{ tesis_id: 7, tesis: 'KENDI-TESISI', company_id: 1, item_count: 3 }] }))
    renderApp('/raporlar/gelen?g=41')
    await screen.findByTestId('gelen-cevap')
    await waitFor(() => expect(metin()).toContain('tesis süzgeci'))
    expect(metin()).not.toContain('tesis:5')
    expect(metin()).not.toContain('KENDI-TESISI')
  })

  it('yetkili okuyan: ad kendi listesinden çözülür', async () => {
    mockServer(gelenHandler({ basis: { boyut_acik: true }, tesisler: [{ tesis_id: 5, tesis: 'ACIK-TESIS', company_id: 1, item_count: 3 }] }))
    renderApp('/raporlar/gelen?g=41')
    await screen.findByTestId('gelen-cevap')
    await waitFor(() => expect(metin()).toContain('tesis ACIK-TESIS'))
    expect(metin()).not.toContain('tesis:5')
  })

  it('kapı kapalı: tesisten hiç söz edilmez', async () => {
    mockServer(gelenHandler({ basis: { boyut_acik: false }, tesisler: [] }))
    renderApp('/raporlar/gelen?g=41')
    await screen.findByTestId('gelen-cevap')
    await waitFor(() => expect(metin()).toContain('sayılar sizin yetkinizle'))
    expect(metin()).not.toContain('tesis:5')
    expect(metin()).not.toContain('tesis süzgeci')
  })
})
