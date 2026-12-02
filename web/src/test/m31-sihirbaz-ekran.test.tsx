// Tur 41 — Mesaj 31 rapor sihirbazı (ekran): yasak kelime taraması (6 adım + Gelişmiş görünüm), raporun cümlesi,
// Atla varsayılanı, canlı sayı, eski kayıtlı rapor adım 6 + gelişmiş ayar (silinmez, geri yazılır), katalog-dinamik
// sayı kartları, telefon (kart seçimi ilerler; Gelişmiş görünüm "masaüstünde açın"). Uydurma fixture.
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler } from './harness'
import { yasakBul } from '../pages/raporlar/sihirbaz'

const ok = (body: unknown) => ({ status: 200, body })

const KATALOG = {
  tabanlar: [
    { key: 'kalem', title: 'Kalem', kilitli: null },
    { key: 'siparis', title: 'Sipariş', kilitli: null },
    { key: 'tedarikci', title: 'Tedarikçi', kilitli: null },
    { key: 'firma', title: 'Firma', kilitli: null },
    { key: 'teklif', title: 'Teklif', kilitli: null },
    { key: 'talep', title: 'Talep kalemi', kilitli: null },
  ],
  boyutlar: [
    { dim: 'firma', title: 'Firma', source: 'standart' },
    { dim: 'ay', title: 'Ay', source: 'standart' },
    { dim: 'alan:proje', title: 'Proje Kodu', source: 'excel' },
  ],
  olculer: [
    { key: 'harcama', title: 'Harcama (TRY, kur çevrimli)', additive: true, bicim: 'para', kilitli: null },
    { key: 'siparis_sayisi', title: 'Sipariş sayısı', additive: true, bicim: 'sayi', kilitli: null },
    { key: 'otif', title: 'Tam teslim %', additive: false, bicim: 'yuzde', kilitli: null },
    { key: 'miktar', title: 'Miktar', additive: false, bicim: 'miktar', kilitli: null },
    { key: 'kazanim', title: 'Kazanım oranı', additive: false, bicim: null, kilitli: 'Kazanım oranı — sonraki tur' },
  ],
  teklif: { boyutlar: [{ dim: 'firma', title: 'Firma', source: 'standart' }], olculer: [{ key: 'teklif_sayisi', title: 'Teklif sayısı', kilitli: null, bicim: 'sayi', additive: true }], kur_kurali: 'teklifin kendi kuru' },
  talep: { boyutlar: [{ dim: 'durum', title: 'Durum', source: 'standart' }], olculer: [{ key: 'talep_kalem_sayisi', title: 'Talep kalemi', kilitli: null, bicim: 'sayi', additive: true }], kural: 'Satır = talep kalemi.' },
  yetki_notu: 'alıcının veri yetkisiyle',
  konular: [
    {
      anahtar: 'harcama',
      ad: 'Harcama ve tedarikçi',
      raporlar: [
        { id: 'tedarikci-harcama', konu: 'harcama', soru: 'Hangi tedarikçiye ne kadar sipariş verdik?', aciklama: 'Tedarikçi başına harcama.', kilit: null, motor_tanimi: { taban: 'tedarikci', olculer: ['harcama', 'siparis_sayisi'] } },
        { id: 'abc', konu: 'harcama', soru: 'Harcamanın %80’i kaç tedarikçide?', aciklama: 'ABC eğrisi ve tablo', kilit: null, motor_tanimi: null },
      ],
    },
    {
      anahtar: 'fatura',
      ad: 'Fatura ve ödeme',
      raporlar: [{ id: 'fatura-yok', konu: 'fatura', soru: 'Faturası gelmeyen teslimler', aciklama: 'liste', kilit: 'Bu soru için Fatura Tarihi sütunu gerekli', motor_tanimi: null }],
    },
  ],
}

function sonuc(taban: string, olculer: string[], ek: Record<string, unknown> = {}) {
  const deg = Object.fromEntries(olculer.map((o) => [o, o === 'otif' ? null : o === 'miktar' ? 2.5 : 1000]))
  const birim = olculer.includes('miktar') ? { miktar: { birim: 'kg', para_birimi: null, neden: null } } : {}
  return {
    ad: 'Rapor',
    taban: { key: taban, title: taban },
    kayit_birimi: taban === 'teklif' ? 'teklif' : taban === 'talep' ? 'talep' : 'kalem',
    sutunlar: [{ key: 'ad', title: 'Ad', tur: 'text' }],
    gruplar: [],
    olculer: olculer.map((o) => ({ key: o, title: o === 'harcama' ? 'Harcama (TRY, kur çevrimli)' : o, additive: true, bicim: o === 'harcama' ? 'para' : o === 'miktar' ? 'miktar' : 'sayi' })),
    satirlar: [{ tur: 'satir', hucreler: { ad: 'Ted A' }, degerler: deg, n: deg, kalem: 3, olcu_birimleri: birim }],
    toplam: { degerler: deg, n: Object.fromEntries(olculer.map((o) => [o, o === 'otif' ? null : 3])), kalem: 9870, siparis: 2241, satir: 627 },
    para_birimleri: [],
    dayanak: { satir: 627, kesilen_satir: 0, gosterilen_satir: 627, kalem: 9870, siparis: 2241, kur_yok: 0, tutar_bos: 0, kalemsiz_siparis: 0, teslim_durumu_yok: 2245, suzgec: {}, yetki: 'alıcının veri yetkisiyle' },
    uyarilar: [],
    ...ek,
  }
}

const ESKI = {
  taban: 'tedarikci',
  gruplar: [],
  olculer: ['harcama'],
  siralama: { alan: 'olcu:harcama', yon: 'azalan' },
  pivot: { satir: 'firma', sutun: 'ay', deger: 'harcama' },
  karsilastirma: { c1: { bas: '2025-01-01', bit: '2025-07-31' }, c2: { bas: '2026-01-01', bit: '2026-07-31' } },
  donem: { bas: '2026-01-01', bit: '2026-07-31' },
  limit: 200,
}
const HAZIR_ABC = {
  id: 'abc',
  konu: 'talep',
  soru: 'Harcamanın %80’i kaç tedarikçide?',
  aciklama: 'ABC eğrisi ve tablo',
  cevap: 'Harcamanın %80’i 12 tedarikçide.',
  sayilar: [],
  tablo: null,
  grafik: null,
  dayanak: { kayit: 12, kur_yok: 0, veri_yok: [], kapsam_notu: null, notlar: [], uygulanmayan_suzgecler: [] },
  kapsam: { yil: null, firma: null, f: [] },
  motor_tanimi: null,
  kilit: null,
}
const KAYITLI = [{ id: 7, name: 'Tedarikçiler 2025–2026', taban: 'tedarikci', owner: 'admin', mine: true, shared: false, last_run_at: null, dropped: 0, tanim: ESKI }]

function handler(calls: URL[] = [], gecikme?: { bekle: boolean }): Handler {
  return (url) => {
    calls.push(url)
    switch (url.pathname) {
      case '/api/auth/me':
        return ok(ADMIN)
      case '/api/analytics/companies':
        return ok(COMPANIES)
      case '/api/raporlar/katalog':
        return ok(KATALOG)
      case '/api/raporlar':
        return ok(KAYITLI)
      case '/api/raporlar/7':
        return ok({ id: 7 })
      case '/api/raporlar/hazir/abc':
        return ok(HAZIR_ABC)
      case '/api/raporlar/calistir': {
        if (gecikme?.bekle) return { status: 500, body: { detail: 'sunucu yanıt vermedi' } }
        const t = JSON.parse(url.searchParams.get('tanim') ?? '{}') as { taban?: string; olculer?: string[] }
        return ok(sonuc(t.taban ?? 'firma', t.olculer ?? ['harcama']))
      }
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
beforeEach(() => ekran(false))
afterEach(() => vi.unstubAllGlobals())

const sihirbaz = () => screen.getByTestId('rapor-sihirbazi')
const ileri = () => fireEvent.click(within(sihirbaz()).getByRole('button', { name: 'İleri' }))
async function bekleAdim(soru: string) {
  await waitFor(() => expect(screen.getByTestId('sihirbaz-soru')).toHaveTextContent(soru))
}

describe('Mesaj 31 sihirbaz — ekran', () => {
  it('altı adımda ve Gelişmiş görünümde yasak kelime YOK (taban, ölçü, pivot, Ç1/Ç2, alan süzgeci, tanım …)', async () => {
    mockServer(handler())
    renderApp('/raporlar/yeni')
    await screen.findByTestId('rapor-sihirbazi')
    const bulgu: Record<string, string[]> = {}
    const tara = (ad: string) => {
      const y = yasakBul(sihirbaz().textContent ?? '')
      if (y.length) bulgu[ad] = y
    }
    tara('1')
    fireEvent.click(screen.getByTestId('sihirbaz-kendim'))
    await bekleAdim('Neyin raporu?')
    await waitFor(() => expect(screen.getByTestId('sihirbaz-tur-talep')).toHaveTextContent('Talepler'))
    tara('2')
    ileri()
    await bekleAdim('Hangi dönem?')
    fireEvent.click(screen.getByRole('radio', { name: 'Yılbaşından bugüne' }))
    fireEvent.click(screen.getByRole('radio', { name: 'Açık' }))
    tara('3')
    ileri()
    await bekleAdim('Ne görmek istiyorsun?')
    tara('4')
    ileri()
    await bekleAdim('Nasıl gösterelim?')
    fireEvent.click(screen.getByTestId('sihirbaz-gorunum-capraz'))
    tara('5')
    ileri()
    await bekleAdim('Önizleme ve kaydet')
    await screen.findByRole('table', { name: 'Rapor tablosu' })
    tara('6')
    // Gelişmiş görünüm de sade kelimelerle (karar 11)
    fireEvent.click(screen.getByRole('radio', { name: 'Gelişmiş görünüm' }))
    await screen.findByRole('complementary', { name: 'Kaynak ve dönem' })
    const gel = [screen.getByRole('complementary', { name: 'Kaynak ve dönem' }), screen.getByRole('complementary', { name: 'Sayılar ve gösterim' })]
    const y = yasakBul(gel.map((e) => e.textContent).join(' '))
    if (y.length) bulgu.gelismis = y
    expect(bulgu).toEqual({})
  })

  it('raporun cümlesi her cevapla büyür; parçaya dokununca o adıma dönülür; Atla varsayılanı cümleyle söyler, rayda "Atlandı"', async () => {
    mockServer(handler())
    renderApp('/raporlar/yeni')
    fireEvent.click(await screen.findByTestId('sihirbaz-kendim'))
    await bekleAdim('Neyin raporu?')
    expect(screen.getByTestId('rapor-cumlesi')).toHaveTextContent('Cevap verdikçe raporun cümlesi burada büyür.')
    fireEvent.click(screen.getByTestId('sihirbaz-tur-tedarikci'))
    expect(screen.getByTestId('rapor-cumlesi')).toHaveTextContent(/^Tedarikçilere göre$/)
    ileri()
    await bekleAdim('Hangi dönem?')
    const atla = screen.getByRole('button', { name: 'Atla · Yılbaşından bugüne · karşılaştırma yok' })
    fireEvent.click(atla)
    await bekleAdim('Ne görmek istiyorsun?')
    expect(screen.getByRole('navigation', { name: 'Adımlar' })).toHaveTextContent(/Atlandı · \d{2}\.\d{2}\.\d{4} – \d{2}\.\d{2}\.\d{4}/)
    expect(screen.getByTestId('rapor-cumlesi')).toHaveTextContent(/^Tedarikçilere göre · 01\.01\.\d{4}–/)
    // cümle parçasına dokun → o adım
    fireEvent.click(within(screen.getByTestId('rapor-cumlesi')).getByRole('button', { name: /Neyin raporu\? adımına dön/ }))
    await bekleAdim('Neyin raporu?')
  })

  it('sayı kartları katalogdan: başka işin ekleyeceği "Miktar" katalogdaysa kart çıkar, kilitli sayı "Henüz hesaplanmıyor" + neden; en çok 4', async () => {
    mockServer(handler())
    renderApp('/raporlar/yeni?adim=4')
    await bekleAdim('Ne görmek istiyorsun?')
    expect(screen.getByTestId('sihirbaz-sayi-miktar')).toHaveTextContent('aynı birimde; ürüne göre ayırınca')
    expect(screen.queryByTestId('sihirbaz-sayi-ortalama_birim_fiyat')).toBeNull()       // katalogda yok → kart yok
    expect(screen.getByRole('region', { name: 'Henüz hesaplanmıyor' })).toHaveTextContent('Kazanım oranı')
    expect(screen.getByRole('region', { name: 'Henüz hesaplanmıyor' })).toHaveTextContent('teklif sonucu dökümde yok')
    for (const k of ['siparis_sayisi', 'otif', 'miktar']) fireEvent.click(screen.getByTestId(`sihirbaz-sayi-${k}`))
    // 4 seçildi: seçilmeyen yok (hepsi seçili); bir tane bırakınca yine 3
    expect(screen.getAllByRole('checkbox', { checked: true })).toHaveLength(4)
  })

  it('canlı sayı: tanım değişince eski sayı gösterilmez ("hesaplanıyor"), sonra yeni sayı', async () => {
    mockServer(handler())
    renderApp('/raporlar/yeni?adim=2')
    await waitFor(() => expect(screen.getByTestId('sihirbaz-canli-sayi')).toHaveTextContent('Bu seçimle 627'))
    fireEvent.click(screen.getByTestId('sihirbaz-tur-tedarikci'))
    expect(screen.queryByTestId('sihirbaz-canli-sayi')).toBeNull()
    expect(within(sihirbaz()).getByRole('status')).toHaveTextContent('hesaplanıyor')
    await waitFor(() => expect(screen.getByTestId('sihirbaz-canli-sayi')).toHaveTextContent('Bu seçimle 627 tedarikçi · 9.870 kalem · 2.241 sipariş'))
  })

  it('hata: "Önizleme alınamadı", seçimler korunur, Tekrar dene', async () => {
    mockServer(handler([], { bekle: true }))
    renderApp('/raporlar/yeni?adim=6')
    expect(await screen.findByText('Önizleme alınamadı')).toBeInTheDocument()
    expect(screen.getByText(/Seçimlerin duruyor; hiçbir şey kaybolmadı/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Tekrar dene' })).toBeInTheDocument()
  })

  it('sunucunun reddetme metni sade kelimeyle (karar 11/12): "Pivot sütunu …" ekrana teknik adla düşmez', async () => {
    const h = handler()
    mockServer((url, init) =>
      url.pathname === '/api/raporlar/calistir' ? { status: 400, body: { detail: 'Pivot sütunu en çok 60 değer (72 var) — süzgeç ekleyin' } } : h(url, init),
    )
    renderApp('/raporlar/yeni?adim=6')
    expect(await screen.findByText('Önizleme alınamadı')).toBeInTheDocument()
    expect(sihirbaz()).toHaveTextContent('Çapraz tablonun sütununda en çok 60 değer olabilir (72 var) — dönemi ya da firmayı daraltın')
    expect(yasakBul(sihirbaz().textContent ?? '')).toEqual([])
  })

  it('telefon: geniş çapraz tablo yana kaydırılır, ilk sütun sabit ve kaç sütun olduğu yazılır (durum "çapraz tablo kesildi · telefon")', async () => {
    ekran(true)
    const h = handler()
    const ay = ['Oca', 'Şub', 'Mar', 'Nis', 'May', 'Haz']
    const pivot = {
      satir: { dim: 'firma', title: 'Firma' },
      sutun: { dim: 'ay', title: 'Ay' },
      deger: { key: 'harcama', title: 'Harcama', additive: true, bicim: 'para' },
      sutunlar: ay.map((a) => ({ etiket: a, toplam: 10 })),
      satirlar: [{ etiket: 'Firma A', toplam: 60, hucreler: ay.map(() => 10) }],
      toplam: 60,
      kesilen_satir: 0,
      para_birimleri: [],
    }
    mockServer((url, init) => (url.pathname === '/api/raporlar/calistir' ? ok(sonuc('tedarikci', ['harcama'], { pivot })) : h(url, init)))
    renderApp('/raporlar/7?adim=6')
    expect(await screen.findByTestId('capraz-kaydir')).toHaveTextContent('6 sütun · yana kaydırın. İlk sütun sabit.')
    const tablo = screen.getByRole('table', { name: 'Çapraz tablo' })
    expect(tablo.closest('.dui-gtable--ilk-sabit')).not.toBeNull()
  })

  it('eski kayıtlı rapor adım 6’da, rayda 6 cevap dolu; sihirbazın söyleyemediği ayarlar silinmez (rayda sayı, adım 5 kutusu) ve kayıtta aynen yazılır', async () => {
    const { calls } = mockServer(handler())
    renderApp('/raporlar/7')
    await bekleAdim('Önizleme ve kaydet')
    const ray = screen.getByRole('navigation', { name: 'Adımlar' })
    expect(ray).toHaveTextContent('gelişmiş ayar açık · 2')
    expect(ray).toHaveTextContent('Tedarikçiler')
    fireEvent.click(within(ray).getByRole('button', { name: /Nasıl gösterelim\?/ }))
    await bekleAdim('Nasıl gösterelim?')
    expect(screen.getByTestId('sihirbaz-gelismis-ayar')).toHaveTextContent('Çapraz tablo ve karşılaştırma birlikte · Satır sınırı 200')
    // sunucuya giden çalıştırma tanımı da satır sınırını ve çapraz tabloyu taşır
    await waitFor(() => {
      const t = calls.filter((c) => c.path === '/api/raporlar/calistir').map((c) => JSON.parse(new URLSearchParams(c.search).get('tanim') ?? '{}') as Record<string, unknown>)
      expect(t.some((x) => x.limit === 200 && x.pivot !== undefined && x.karsilastirma !== undefined)).toBe(true)
    })
    fireEvent.click(within(ray).getByRole('button', { name: /Önizleme ve kaydet/ }))
    fireEvent.click(await screen.findByRole('button', { name: /^Kaydedildi$|^Kaydet$/ }))
    fireEvent.click(await screen.findByRole('button', { name: 'Üzerine kaydet' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true))
    const put = calls.find((c) => c.method === 'PUT')
    const govde = (put?.body ?? {}) as { tanim?: Record<string, unknown> }
    expect(govde.tanim).toMatchObject({ taban: 'tedarikci', limit: 200, pivot: ESKI.pivot, karsilastirma: ESKI.karsilastirma, donem: ESKI.donem })
  })

  it('Gelişmiş görünümden dönünce açık ayarlar bildirimle söylenir (karar 10)', async () => {
    mockServer(handler())
    renderApp('/raporlar/7?gorunum=gelismis')
    await screen.findByRole('complementary', { name: 'Kaynak ve dönem' })
    fireEvent.click(screen.getByRole('radio', { name: 'Sihirbaz' }))
    expect(await screen.findByText(/Gelişmiş görünümde açık ayarlar duruyor: Çapraz tablo ve karşılaştırma birlikte · Satır sınırı 200/)).toBeInTheDocument()
  })

  it('telefon: kart seçimi sonraki adıma geçer (karar 6); Gelişmiş görünüm yok, "masaüstünde açın" (karar 5)', async () => {
    ekran(true)
    mockServer(handler())
    renderApp('/raporlar/yeni?adim=2')
    await bekleAdim('Neyin raporu?')
    expect(screen.getByRole('group', { name: 'Adım 2 / 6' })).toBeInTheDocument()
    expect(screen.queryByRole('radio', { name: 'Gelişmiş görünüm' })).toBeNull()
    fireEvent.click(screen.getByTestId('sihirbaz-tur-firma'))
    await bekleAdim('Hangi dönem?')
    expect(screen.getByTestId('rapor-cumlesi')).toHaveTextContent('Firmalara göre')
    renderApp('/raporlar/yeni?gorunum=gelismis')
    expect(await screen.findByText('Gelişmiş görünüm masaüstünde açın')).toBeInTheDocument()
  })

  it('adım 1: tarifli soru yeşil satırla (adım adım değişir), hazır sayfa gri; sütun eksik soru nedenini yazar', async () => {
    mockServer(handler())
    renderApp('/raporlar/yeni')
    await screen.findByTestId('rapor-sihirbazi')
    const tum = screen.getByRole('region', { name: 'Tüm sorular' })
    expect(within(tum).getByRole('button', { name: /Hangi tedarikçiye ne kadar sipariş verdik\?/ })).toHaveTextContent('Tedarikçiler · harcama, sipariş sayısı')
    expect(within(tum).getByRole('link', { name: /Harcamanın %80’i/ })).toHaveTextContent('Hazır sayfa · ABC eğrisi ve tablo')
    expect(within(tum).getByRole('link', { name: /Faturası gelmeyen/ })).toHaveTextContent('Fatura Tarihi sütunu gerekli')
    fireEvent.click(within(tum).getByRole('button', { name: /Hangi tedarikçiye/ }))
    await bekleAdim('Neyin raporu?')
    expect(screen.getByTestId('rapor-cumlesi')).toHaveTextContent('Tedarikçilere göre · harcama ve sipariş sayısı')
  })

  it('hazır sayfa: "Bu soru hazır rapordur; adım adım değiştirilemez." + "Benzerini kendim kurayım" → sihirbaz adım 2, en yakın tür', async () => {
    mockServer(handler())
    renderApp('/raporlar/hazir/abc')
    expect(await screen.findByTestId('hazir-sayfa-notu')).toHaveTextContent('Bu soru hazır rapordur; adım adım değiştirilemez.')
    fireEvent.click(screen.getByRole('button', { name: 'Benzerini kur' }))
    await bekleAdim('Neyin raporu?')
    await waitFor(() => expect(screen.getByTestId('sihirbaz-tur-talep')).toHaveAttribute('aria-checked', 'true'))
  })

  it('birimli sayı (Miktar): yuvarlanmadan birimiyle yazılır; seçiliyken karşılaştırma ve çapraz tablo "bu sayılarla yapılamaz"', async () => {
    mockServer(handler())
    renderApp('/raporlar/yeni?adim=4')
    await bekleAdim('Ne görmek istiyorsun?')
    fireEvent.click(screen.getByTestId('sihirbaz-sayi-miktar'))
    fireEvent.click(within(screen.getByRole('navigation', { name: 'Adımlar' })).getByRole('button', { name: /Hangi dönem\?/ }))
    await bekleAdim('Hangi dönem?')
    expect(screen.getByTestId('sihirbaz-kars-kapali')).toHaveTextContent('Bu sayılarla karşılaştırma yapılamaz: Miktar')
    expect(screen.queryByRole('radio', { name: 'Açık' })).toBeNull()
    fireEvent.click(within(screen.getByRole('navigation', { name: 'Adımlar' })).getByRole('button', { name: /Nasıl gösterelim\?/ }))
    await bekleAdim('Nasıl gösterelim?')
    expect(screen.getByTestId('sihirbaz-gorunum-capraz')).toBeDisabled()
    expect(screen.getByTestId('sihirbaz-gorunum-capraz')).toHaveTextContent('Bu sayılarla çapraz tablo yapılamaz: Miktar')
    fireEvent.click(screen.getByRole('button', { name: 'Önizle' }))
    await waitFor(() => expect(within(screen.getByRole('table', { name: 'Rapor tablosu' })).getAllByText('2,5 kg').length).toBeGreaterThan(0))
  })
})
