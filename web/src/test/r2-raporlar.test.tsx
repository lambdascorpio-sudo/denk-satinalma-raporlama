/** Raporlar 2/3 (Mesaj 28 arayüz): kütüphane · hazır rapor sayfası · kendin kur cümlesi · eski adres yönlendirmesi. */
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ADMIN, COMPANIES, excelOgesi, mockServer, renderApp, type Handler } from './harness'
import { dayanakSatiri, hazirOku, kayitHedefi, konularOku, kutuphaneAra, motorTanimi, sayiMetni, tanimCumlesi, SON_ANAHTAR, YILDIZ_ANAHTAR } from '../pages/raporlar/hazir'
import { katalogOku } from '../pages/raporlar/veri'

const ok = (body: unknown) => ({ status: 200, body })

const MOTOR = { taban: 'tedarikci', olculer: ['harcama', 'siparis_sayisi'] }
const KATALOG = {
  tabanlar: [
    { key: 'tedarikci', title: 'Tedarikçi', kilitli: null },
    { key: 'firma', title: 'Firma', kilitli: null },
  ],
  boyutlar: [
    { dim: 'firma', title: 'Firma', source: 'standart' },
    { dim: 'ay', title: 'Ay (sipariş onay)', source: 'standart' },
  ],
  olculer: [
    { key: 'harcama', title: 'Harcama', additive: true, bicim: 'para', kilitli: null },
    { key: 'siparis_sayisi', title: 'Sipariş sayısı', additive: true, bicim: null, kilitli: null },
  ],
  konular: [
    {
      anahtar: 'harcama',
      ad: 'Harcama ve tedarikçi',
      raporlar: [
        { id: 'tedarikci-harcama', konu: 'harcama', soru: 'Hangi tedarikçiye ne kadar sipariş verdik?', aciklama: 'Tedarikçi başına harcama.', kilit: null, motor_tanimi: MOTOR },
        { id: 'tek-kaynak', konu: 'harcama', soru: 'Hangi ürünleri tek kaynaktan alıyoruz?', aciklama: 'Tek tedarikçiden alınan ürünler.', kilit: null, motor_tanimi: null },
      ],
    },
    {
      anahtar: 'teslim',
      ad: 'Teslim ve karne',
      raporlar: [
        { id: 'geciken', konu: 'teslim', soru: 'Geciken açık satırlar hangileri?', aciklama: 'Termini geçmiş kalemler.', kilit: 'Şu sütunu yükle: Termin tarihi', motor_tanimi: null },
      ],
    },
    { anahtar: 'bos', ad: 'Boş konu', raporlar: [] },
  ],
}

const HAZIR = {
  id: 'tedarikci-harcama',
  konu: 'harcama',
  soru: 'Hangi tedarikçiye ne kadar sipariş verdik?',
  aciklama: 'Tedarikçi başına harcama.',
  cevap: '2025’te 2 tedarikçiye 3,3 Mn TRY sipariş verdik.',
  sayilar: [
    { anahtar: 'harcama', ad: 'Harcama', deger: 3_300_000, birim: 'TRY', kural: 'Sipariş tutarı, sipariş günü kuruyla TRY', n: 12, neden: null, kaynak: { uc: '/api/x' } },
    { anahtar: 'tedarikci', ad: 'Tedarikçi', deger: 2, birim: 'adet', kural: 'İptal dışı tedarikçi', n: 12, neden: null, kaynak: { uc: '/api/x' } },
    { anahtar: 'otif', ad: 'Zamanında teslim', deger: null, birim: '%', kural: 'Termin içinde tam teslim', n: null, neden: 'teslim tarihi yok', kaynak: { uc: '/api/x' } },
  ],
  tablo: {
    sutunlar: [
      { anahtar: 'tedarikci', baslik: 'Tedarikçi', tur: 'text' },
      { anahtar: 'harcama', baslik: 'Harcama (TL)', tur: 'money' },
    ],
    satirlar: [
      { tedarikci: 'Ted <b>A</b>', harcama: 3_000_000 },
      { tedarikci: 'Ted B', harcama: 300_000 },
    ],
    toplam: { harcama: 3_300_000 },
    satir_sayisi: 2,
    kesildi: false,
  },
  grafik: { tur: 'cubuk', seri: [{ etiket: 'Ted A', deger: 3_000_000 }, { etiket: 'Ted B', deger: 300_000 }] },
  dayanak: { kayit: 12, kur_yok: 1, veri_yok: [{ anahtar: 'otif', ad: 'Zamanında teslim', neden: 'teslim tarihi yok' }], kapsam_notu: null, notlar: [], uygulanmayan_suzgecler: [] },
  kapsam: { yil: 2025, firma: null, f: [] },
  motor_tanimi: MOTOR,
  kilit: null,
}

const KAYITLI = [
  { id: 7, name: 'Benim raporum', taban: 'firma', owner: 'admin', mine: true, shared: false, last_run_at: '2026-09-25 14:20:00', dropped: 0, tanim: { taban: 'firma', gruplar: [], olculer: ['harcama'], siralama: { alan: 'olcu:harcama', yon: 'azalan' }, pivot: null, karsilastirma: null } },
  { id: 8, name: 'Paylaşılan rapor', taban: 'kalem', owner: 'elif', mine: false, shared: true, last_run_at: null, dropped: 0, tanim: null },
]

const SONUC = {
  ad: 'Rapor',
  taban: { key: 'tedarikci', title: 'Tedarikçi' },
  sutunlar: [{ key: 'tedarikci', title: 'Tedarikçi', tur: 'text' }],
  gruplar: [],
  olculer: [{ key: 'harcama', title: 'Harcama', additive: true, bicim: 'para' }],
  satirlar: [{ tur: 'satir', hucreler: { tedarikci: 'Ted A' }, degerler: { harcama: 3_000_000 }, kalem: 3 }],
  toplam: { degerler: { harcama: 3_000_000 }, kalem: 3, siparis: 2, satir: 1 },
  para_birimleri: [],
  dayanak: { satir: 1, kesilen_satir: 0, kalem: 3, siparis: 2, kur_yok: 0, tutar_bos: 0, kalemsiz_siparis: 0, suzgec: {}, yetki: 'alıcının veri yetkisiyle' },
  uyarilar: [],
}

function handler(calls: URL[] = [], hazir: unknown = HAZIR): Handler {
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
      case '/api/raporlar/calistir':
        return ok(SONUC)
      case '/api/raporlar/hazir/tedarikci-harcama':
        return ok(hazir)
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

describe('Kütüphane — saf mantık', () => {
  it('konular gruplanır, boş konu düşer; eski sunucuda (konular yok) liste boş — uydurma yok', () => {
    const k = konularOku(KATALOG)
    expect(k.map((x) => x.ad)).toEqual(['Harcama ve tedarikçi', 'Teslim ve karne'])
    expect(k[0]?.raporlar).toHaveLength(2)
    expect(k[1]?.raporlar[0]?.kilit).toMatch(/Şu sütunu yükle/)
    expect(konularOku({ tabanlar: [] })).toEqual([])
  })

  it('arama: Türkçe harf katlamalı, her sözcük geçmeli; boşalan konu düşer', () => {
    const k = konularOku(KATALOG)
    expect(kutuphaneAra(k, 'TEDARİKÇİ').flatMap((x) => x.raporlar.map((r) => r.id))).toEqual(['tedarikci-harcama', 'tek-kaynak'])
    expect(kutuphaneAra(k, 'geciken').map((x) => x.ad)).toEqual(['Teslim ve karne'])
    expect(kutuphaneAra(k, 'karne')).toHaveLength(1) // konu adında da arar
    expect(kutuphaneAra(k, 'olmayan sözcük')).toEqual([])
    expect(kutuphaneAra(k, '  ')).toHaveLength(2)
  })

  it('Tur 48-R: yeni konular (Sipariş alışkanlığı, Açık siparişler) sunucu sırasıyla listede; arama konu adında da bulur', () => {
    const r = (id: string, konu: string, soru: string) => ({ id, konu, soru, aciklama: '', kilit: null, motor_tanimi: null })
    const k = konularOku({
      konular: [
        { anahtar: 'aliskanlik', ad: 'Sipariş alışkanlığı', raporlar: [r('siparis-aliskanligi', 'aliskanlik', 'Hangi ürünü ne sıklıkla, ne kadar sipariş ediyoruz?')] },
        { anahtar: 'acik', ad: 'Açık siparişler', raporlar: [
          r('acik-tedarikci', 'acik', 'Açık siparişlerde hangi tedarikçide ne bekliyor?'),
          r('acik-gecikme', 'acik', 'Gecikmiş açık kalemler hangi tedarikçide, kaç gün gecikmiş?'),
        ] },
        { anahtar: 'fatura', ad: 'Fatura ve ödeme', raporlar: [r('fatura-fiyat-sapmasi', 'fatura', 'Hangi kalemlerde fatura fiyatı siparişten farklı?')] },
      ],
    })
    expect(k.map((x) => x.ad)).toEqual(['Sipariş alışkanlığı', 'Açık siparişler', 'Fatura ve ödeme'])
    expect(k[1]?.raporlar.map((x) => x.id)).toEqual(['acik-tedarikci', 'acik-gecikme'])
    expect(kutuphaneAra(k, 'AÇIK SİPARİŞ').map((x) => x.ad)).toEqual(['Açık siparişler'])
    expect(kutuphaneAra(k, 'alışkan').flatMap((x) => x.raporlar.map((y) => y.id))).toEqual(['siparis-aliskanligi'])
  })
})

describe('Kütüphane — ekran', () => {
  it('9 konu yerine sunucu ne verdiyse: konular, Raporlarım, kilitli "şu sütunu yükle"; hazır raporda rozet yok', async () => {
    mockServer(handler())
    renderApp('/raporlar')
    expect(await screen.findByRole('heading', { name: 'Harcama ve tedarikçi' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Teslim ve karne' })).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Boş konu' })).toBeNull()
    expect(screen.getByRole('link', { name: 'Hangi tedarikçiye ne kadar sipariş verdik?' })).toHaveAttribute('href', '/raporlar/hazir/tedarikci-harcama')
    expect(screen.getByText('Şu sütunu yükle: Termin tarihi')).toBeInTheDocument()
    // hazır rapor satırında sahiplik rozeti yok (karar 3)
    const konu = screen.getByRole('region', { name: 'Harcama ve tedarikçi' })
    expect(within(konu).queryByText(/Benim/)).toBeNull()
    // Mesaj 39 karar 2: kayıtlılar "Raporlarım" görünümünde
    fireEvent.click(screen.getByRole('radio', { name: 'Raporlarım' }))
    const benim = await screen.findByRole('region', { name: 'Raporlarım' })
    expect(within(benim).getByRole('link', { name: 'Benim raporum' })).toHaveAttribute('href', '/raporlar/7')
    expect(within(benim).getByText(/^Benim( ·|$)/)).toBeInTheDocument()
    expect(within(benim).getByText(/elif paylaştı/)).toBeInTheDocument()
    // eski kurucu silinmedi: "Yeni rapor" (boş rapor) · Şablondan (eski Gelişmiş)
    expect(screen.getByRole('link', { name: 'Yeni rapor' })).toHaveAttribute('href', expect.stringContaining('/raporlar/yeni'))
    expect(screen.queryByText('Hazır şablonlar')).toBeNull()
  })

  it('arama süzer, sonuç yoksa söyler; son açılan/yıldızlı yalnız sunucu listesindekiler (yetki = yokluk)', async () => {
    window.localStorage.setItem(SON_ANAHTAR, JSON.stringify([{ id: 'yetkisiz-rapor', zaman: '2026-10-03T08:00:00Z' }, { id: 'tedarikci-harcama', zaman: '2026-10-03T09:00:00Z' }]))
    window.localStorage.setItem(YILDIZ_ANAHTAR, JSON.stringify(['yetkisiz-rapor', 'tek-kaynak']))
    mockServer(handler())
    renderApp('/raporlar')
    fireEvent.click(await screen.findByRole('radio', { name: 'Son açılanlar' }))
    const son = await screen.findByRole('region', { name: 'Son açtıklarınız' })
    expect(within(son).getAllByRole('link')).toHaveLength(1)
    fireEvent.click(screen.getByRole('radio', { name: 'Yıldızlılar' }))
    const yildiz = screen.getByRole('region', { name: 'Yıldızlılar' })
    expect(within(yildiz).getByRole('link', { name: 'Hangi ürünleri tek kaynaktan alıyoruz?' })).toBeInTheDocument()
    expect(within(yildiz).getAllByRole('link')).toHaveLength(1)
    fireEvent.click(screen.getByRole('radio', { name: 'Tümü' }))
    fireEvent.change(screen.getByRole('searchbox', { name: 'Rapor ara' }), { target: { value: 'geciken' } })
    expect(screen.queryByRole('region', { name: 'Harcama ve tedarikçi' })).toBeNull()
    expect(screen.getByRole('region', { name: 'Teslim ve karne' })).toBeInTheDocument()
    fireEvent.change(screen.getByRole('searchbox', { name: 'Rapor ara' }), { target: { value: 'zzzz' } })
    expect(screen.getByText(/Bu aramayla eşleşen rapor yok/)).toBeInTheDocument()
  })

  it('Mesaj 39 karar 1: satırda ikinci tıklama hedefi yok (yıldız raporun çubuğunda); yıldızlı satır rozet taşır', async () => {
    window.localStorage.setItem(YILDIZ_ANAHTAR, JSON.stringify(['tek-kaynak']))
    mockServer(handler())
    renderApp('/raporlar')
    const bag = await screen.findByRole('link', { name: 'Hangi ürünleri tek kaynaktan alıyoruz?' })
    expect(screen.queryByRole('button', { name: /yıldızla|yıldızı kaldır/ })).toBeNull()
    expect(within(bag).getByText('yıldızlı')).toBeInTheDocument()
    const diger = screen.getByRole('link', { name: 'Hangi tedarikçiye ne kadar sipariş verdik?' })
    expect(within(diger).queryByText('yıldızlı')).toBeNull()
  })
})

describe('Hazır rapor sayfası', () => {
  it('saf: sayı veri yoksa "veri yok" (0 değil); dayanak kayıt · kur yok · veri yok', () => {
    const h = hazirOku(HAZIR)
    expect(h).not.toBeNull()
    if (!h) return
    expect(sayiMetni({ deger: null, birim: 'TRY' })).toBe('veri yok')
    expect(sayiMetni({ deger: 0, birim: 'adet' })).toBe('0')
    expect(sayiMetni(h.sayilar[0]!)).toMatch(/TL/)
    expect(dayanakSatiri(h.dayanak)).toBe('12 kayıttan · kur yok 1 · toplamda yok · veri yok: Zamanında teslim (teslim tarihi yok)')
    expect(hazirOku({ ...HAZIR, sayilar: Array.from({ length: 9 }, (_, i) => ({ anahtar: `s${i}`, ad: 'x', deger: 1, birim: '' })) })?.sayilar).toHaveLength(6)
    // Tur 94-E: metin değerli sayı (en çok harcayan firma, son alım tarihi) "veri yok" olmaz
    const m = hazirOku({ ...HAZIR, sayilar: [{ anahtar: 'en_cok', ad: 'En çok harcayan firma', deger: 'Kurgu A.Ş.', birim: 'firma' }, { anahtar: 't', ad: 'Son alım', deger: '2025-07-22', birim: 'tarih' }, { anahtar: 'b', ad: 'x', deger: '  ', birim: 'firma' }] })
    expect(m?.sayilar.map((s) => sayiMetni(s))).toEqual(['Kurgu A.Ş.', '22.07.2025', 'veri yok'])
  })

  it('soru → cevap → sayılar (her biri (i) kural + n) → tablo → dayanak; Excel sunucu .xlsx aynı kapsamla; DB metni kaçışlı', async () => {
    const calls: URL[] = []
    mockServer(handler(calls))
    renderApp('/raporlar/hazir/tedarikci-harcama?yil=2025')
    expect(await screen.findByRole('heading', { level: 1, name: 'Hangi tedarikçiye ne kadar sipariş verdik?' })).toBeInTheDocument()
    expect(screen.getByText('2025’te 2 tedarikçiye 3,3 Mn TRY sipariş verdik.')).toBeInTheDocument()
    const istek = calls.find((u) => u.pathname === '/api/raporlar/hazir/tedarikci-harcama')
    expect(istek?.searchParams.get('year')).toBe('2025')
    const sayilar = screen.getByRole('group', { name: 'Raporun sayıları' })
    for (const ad of ['Harcama', 'Tedarikçi', 'Zamanında teslim']) expect(within(sayilar).getByText(ad)).toBeInTheDocument()
    expect(within(sayilar).getByText('veri yok')).toBeInTheDocument()
    fireEvent.click(within(sayilar).getByRole('button', { name: 'Harcama: tanım' }))
    expect(await screen.findByText(/Sipariş tutarı, sipariş günü kuruyla TRY · 12 kayıt/)).toBeInTheDocument()
    fireEvent.click(within(sayilar).getByRole('button', { name: 'Zamanında teslim: tanım' }))
    expect(await screen.findByText(/Termin içinde tam teslim · kayıt sayısı yok · teslim tarihi yok/)).toBeInTheDocument()
    const tablo = screen.getByRole('table', { name: 'Rapor tablosu' })
    expect(within(tablo).getByText('Ted <b>A</b>')).toBeInTheDocument()
    expect(tablo.querySelector('b')).toBeNull()
    expect(within(tablo).getAllByRole('row')).toHaveLength(4) // başlık + 2 satır + toplam
    expect(screen.getByTestId('rapor-dayanak')).toHaveTextContent(/12 kayıttan · kur yok 1/)
    expect(screen.getByTestId('rapor-baski-dayanak')).toHaveTextContent(/12 kayıttan.*kur yok 1/)
    const excel = excelOgesi()
    expect(excel).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'PDF' })).toBeInTheDocument()
    // Yazdır (karar 9): başlık satırı her sayfada (thead). Tur 78-p (karar): tam Dayanak baskıda yok, tek satır basılır.
    // Tur 46-C (Mesaj 35 karar 13): hazır rapor A4 YATAY (varsayılan @page), Sıkı %82 ölçek. Tur 84: dikey adlandırılmış
    // sayfanın son kullanıcısı (gelen rapor) da yataya geçti, kural kaldırıldı
    expect(screen.getByRole('heading', { level: 1 }).closest('section')).not.toHaveClass('dui-print-dikey')
    expect(screen.getByTestId('rapor-dayanak').closest('footer')).toHaveClass('dui-noprint')
    expect(screen.getByTestId('rapor-dayanak').closest('footer')).not.toHaveClass('dui-printbreak')
    expect(screen.getByTestId('rapor-baski-dayanak')).toHaveClass('dui-printonly')
    expect(tablo.querySelector('thead')).not.toBeNull()
    const css = readFileSync(resolve(__dirname, '../ui/print.css'), 'utf8')
    expect(css).toMatch(/@page \{\s*size: A4 landscape/)
    // Tur 88-P: grafikli/dar rapor adlandırılmış dikey sayfada (yalnız `dui-baski-dikey` işaretli gövde); eski sınıf yok
    expect(css).toMatch(/@page dikey \{\s*size: A4 portrait/)
    expect(css).toMatch(/body:has\(\.dui-baski-dikey\) \{\s*page: dikey/)
    expect(css).not.toMatch(/\.dui-print-dikey/)
    // Raporlar 3/3: hazır raporda Zamanla var (masaüstü). Tur 67-A H3 (karar): hazır raporda Paylaş açık — raporun o anki
    // hali Raporlarım'a kopya kaydedilir, paylaşım o kopyadan (izinsiz rolde kilit: 50-M vakası)
    expect(screen.getByRole('button', { name: 'Zamanla' })).not.toHaveAttribute('data-kilitli')
    expect(screen.getByRole('button', { name: /Paylaş/ })).not.toHaveAttribute('data-kilitli')
    expect(screen.queryByTestId('rapor-kilit-nedenleri')?.textContent ?? '').not.toContain('Paylaş')
  })

  it('kilitli rapor: kilit metni cevap yerinde, sayılar "veri yok"; düzenle düğmesi motor tanımı yoksa yok', async () => {
    mockServer(handler([], { ...HAZIR, kilit: 'Şu sütunu yükle: Termin tarihi', cevap: 'Şu sütunu yükle: Termin tarihi', motor_tanimi: null, sayilar: HAZIR.sayilar.map((s) => ({ ...s, deger: null, n: null, neden: 'Şu sütunu yükle: Termin tarihi' })), tablo: null, grafik: null }))
    renderApp('/raporlar/hazir/tedarikci-harcama')
    expect(await screen.findAllByText('Şu sütunu yükle: Termin tarihi')).not.toHaveLength(0)
    expect(screen.getAllByText('veri yok')).toHaveLength(3)
    // motor tanımı yok → 6. yuva "Benzerini kur" (Düzenle yok); kilitli raporda Zamanla ve Kaydet kilitli, nedeni kilit metni
    expect(screen.queryByRole('button', { name: 'Düzenle' })).toBeNull()
    expect(screen.getByRole('button', { name: /Benzerini kur/ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Zamanla/ })).toHaveAttribute('title', 'Zamanla kilitli: Rapor kilitli: Şu sütunu yükle: Termin tarihi')
  })

  it('telefonda okunur ve indirilir; düzenleme masaüstünde (karar 10)', async () => {
    ekran(true)
    mockServer(handler())
    renderApp('/raporlar/hazir/tedarikci-harcama')
    expect(await screen.findByRole('heading', { level: 1, name: 'Hangi tedarikçiye ne kadar sipariş verdik?' })).toBeInTheDocument()
    // Mesaj 39: telefonda tek "Eylemler" düğmesi → alt sayfada aynı 7 eylem; düzenleme masaüstünde (kilitli + neden)
    fireEvent.click(screen.getByRole('button', { name: 'Eylemler' }))
    const menu = screen.getByRole('dialog', { name: 'Eylemler' })
    expect(within(menu).getByRole('button', { name: 'Excel' })).not.toHaveAttribute('data-kilitli')
    expect(within(menu).getByRole('button', { name: /Yıldız/ })).toBeInTheDocument()
    expect(within(menu).getByRole('button', { name: /Düzenle/ })).toHaveTextContent('Düzenleme masaüstünde')
  })

  it('açılan rapor "son açtıklarınız"a girer', async () => {
    mockServer(handler())
    renderApp('/raporlar/hazir/tedarikci-harcama')
    await screen.findByRole('heading', { level: 1, name: 'Hangi tedarikçiye ne kadar sipariş verdik?' })
    await waitFor(() => expect(JSON.parse(window.localStorage.getItem(SON_ANAHTAR) ?? '[]')[0]?.id).toBe('tedarikci-harcama'))
  })
})

describe('Kendin kur — rapordan', () => {
  it('saf: motor tanımı → tam tanım; cümle tanımla değişir', () => {
    const k = katalogOku(KATALOG)
    const t = motorTanimi(MOTOR)
    expect(k && t).toBeTruthy()
    if (!k || !t) return
    expect(t.siralama.alan).toBe('olcu:harcama')
    expect(tanimCumlesi(t, k)).toBe('harcama, sipariş sayısı — tedarikçi başına, harcama büyükten küçüğe')
    expect(tanimCumlesi({ ...t, gruplar: ['firma'] }, k)).toMatch(/firma kırılımıyla/)
    expect(motorTanimi(null)).toBeNull()
  })

  it('"Düzenle" (Mesaj 39 çubuğu) sihirbazı raporun tarifiyle açar (Mesaj 31: adım 2–5 dolu); cümle ve önizleme değişir; kaydet = kopya', async () => {
    const calls: URL[] = []
    const { calls: istekler } = mockServer(handler(calls))
    renderApp('/raporlar/hazir/tedarikci-harcama')
    fireEvent.click(await screen.findByRole('button', { name: 'Düzenle' }))
    const cumle = await screen.findByTestId('rapor-cumlesi')
    expect(cumle).toHaveTextContent('Tedarikçilere göre · harcama ve sipariş sayısı')
    // rayda adım 1 hazır sorunun adıyla dolu; adım 2 açık
    expect(screen.getByRole('navigation', { name: 'Adımlar' })).toHaveTextContent('Hangi tedarikçiye ne kadar sipariş verdik?')
    expect(screen.getByRole('heading', { level: 2 })).toHaveTextContent('Neyin raporu?')
    const once = calls.filter((u) => u.pathname === '/api/raporlar/calistir').length
    fireEvent.click(within(screen.getByRole('navigation', { name: 'Adımlar' })).getByRole('button', { name: /Ne görmek istiyorsun\?/ }))
    fireEvent.click(await screen.findByRole('checkbox', { name: /Sipariş sayısı/ }))
    expect(screen.getByTestId('rapor-cumlesi')).toHaveTextContent(/^Tedarikçilere göre · harcama ·/)
    await waitFor(() => expect(calls.filter((u) => u.pathname === '/api/raporlar/calistir').length).toBeGreaterThan(once))
    // kaydet = yeni kayıt (POST), hazır rapor değişmez
    fireEvent.click(screen.getByRole('button', { name: 'Önizle' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Kaydet' }))
    expect(screen.queryByRole('button', { name: 'Üzerine kaydet' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Yeni kaydet' }))
    await waitFor(() => expect(istekler.some((c) => c.method === 'POST' && c.path === '/api/raporlar')).toBe(true))
    expect(istekler.some((c) => c.method === 'PUT')).toBe(false)
  })
})

describe('Eski adresler', () => {
  it('kayıtlı rapor adresi (/raporlar/7) kurucuda açılmaya devam eder', async () => {
    mockServer(handler())
    renderApp('/raporlar/7?gorunum=gelismis')
    expect(await screen.findByTitle('Benim raporum')).toBeInTheDocument()
  })

  it('hazır rapor kimliğiyle eski biçim adres (/raporlar/<kimlik>) rapor sayfasına yönlenir', async () => {
    mockServer(handler())
    renderApp('/raporlar/tedarikci-harcama?yil=2025')
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/raporlar/hazir/tedarikci-harcama?yil=2025'))
  })
})

describe('R2B — satır → çekmece · grafik biçimi', () => {
  const R2B = {
    ...HAZIR,
    tablo: {
      ...HAZIR.tablo,
      satirlar: [
        { tedarikci: 'Ted A', harcama: 6_996.5, kayit: { tur: 'tedarikci', id: 12 } },
        { tedarikci: 'Ted B', harcama: 300, kayit: null },
      ],
      kayit_sutun: 'tedarikci',
    },
    grafik: { tur: 'cubuk', seri: [{ etiket: 'Ted A', deger: 6_996.5 }], deger_turu: 'money' },
  }

  it('saf: satır kaydı okunur; hedef çekmece ya da kişi/bulgu ekranı; tanınmayan tür bağlantı vermez', () => {
    const h = hazirOku(R2B)
    expect(h?.tablo?.kayitSutun).toBe('tedarikci')
    expect(h?.tablo?.kayitlar).toEqual([{ tur: 'tedarikci', id: 12, rol: null }, null])
    expect(h?.grafik?.degerTuru).toBe('money')
    expect(kayitHedefi({ tur: 'tedarikci', id: 12, rol: null })).toEqual({ cekmece: { kind: 'tedarikci', id: 12 } })
    expect(kayitHedefi({ tur: 'kalem', id: 8, rol: null })).toEqual({ cekmece: { kind: 'kalem', id: 8 } })
    expect(kayitHedefi({ tur: 'kisi', id: 'ab12', rol: 'onayci' }, '?yil=2025&cekmece=urun:1')).toEqual({ adres: '/ekip?yil=2025&rol=onayci&kisi=ab12' })
    expect(kayitHedefi({ tur: 'bulgu', id: 'teklifsiz', rol: null })).toEqual({ adres: '/bulgular?bulgu=teklifsiz' })
    expect(kayitHedefi({ tur: 'teklif_grubu', id: 3, rol: null })).toBeNull()
    expect(kayitHedefi({ tur: 'tedarikci', id: 'x', rol: null })).toBeNull()
    expect(kayitHedefi(null)).toBeNull()
  })

  it('varlık adı hücresi Varlık bağlantısı; tıklama çekmeceyi KÖK açar; kimliksiz satır düz metin', async () => {
    mockServer(handler([], R2B))
    renderApp('/raporlar/hazir/tedarikci-harcama?yil=2025')
    const tablo = await screen.findByRole('table', { name: 'Rapor tablosu' })
    const bag = within(tablo).getByRole('button', { name: 'Ted A' })
    expect(bag).toHaveClass('dui-entity')
    expect(within(tablo).queryByRole('button', { name: 'Ted B' })).toBeNull()
    fireEvent.click(bag)
    await waitFor(() => expect(screen.getByTestId('location').textContent).toMatch(/cekmece=tedarikci(%3A|:)12/))
    expect(screen.getByTestId('location').textContent?.match(/cekmece=/g)).toHaveLength(1)
  })

  it('grafik etiketi tablo hücresiyle aynı biçim: TL tam sayı ("6.997", "6.996,5" değil)', async () => {
    mockServer(handler([], R2B))
    renderApp('/raporlar/hazir/tedarikci-harcama?yil=2025')
    // Tur 46-C (Mesaj 35 karar 5): çubuk grafik tabloyu tekrarlar → "Grafik" düğmesinin arkasında
    fireEvent.click(await screen.findByRole('button', { name: 'Grafik' }))
    const grafik = await screen.findByRole('list', { name: /Çubuk grafik/ })
    expect(grafik.textContent).toContain('6.997 TL')
    expect(grafik.textContent).not.toContain('6.996,5')
    expect(within(screen.getByRole('table', { name: 'Rapor tablosu' })).getByText('6.997 TL')).toBeInTheDocument()
  })
})

describe('Z5 · hazır rapor göreli tarih veri tarihine göre', () => {
  it('yanıt reference_date taşır → "Son 30 gün" bugüne değil veri tarihine göre süzer', async () => {
    const REF = '2024-03-31'
    const h = {
      ...HAZIR,
      reference_date: REF,
      tablo: {
        ...HAZIR.tablo,
        sutunlar: [...HAZIR.tablo.sutunlar, { anahtar: 'son', baslik: 'Son sipariş', tur: 'date' }],
        satirlar: [
          { tedarikci: 'Ted Yakin', harcama: 3_000_000, son: '2024-03-20' },
          { tedarikci: 'Ted Eski', harcama: 300_000, son: '2023-01-05' },
        ],
      },
    }
    mockServer(handler([], h))
    renderApp('/raporlar/hazir/tedarikci-harcama?yil=2025')
    await screen.findByText('Ted Yakin')
    fireEvent.click(screen.getAllByRole('button', { name: 'Son sipariş filtresi' })[0]!)
    const pen = await screen.findByRole('dialog', { name: 'Son sipariş filtresi' })
    fireEvent.click(within(pen).getByRole('button', { name: 'Son 30 gün' }))
    fireEvent.click(within(pen).getByRole('button', { name: /^Uygula/ }))
    await waitFor(() => expect(screen.queryByText('Ted Eski')).toBeNull())
    expect(screen.getByText('Ted Yakin')).toBeInTheDocument()
  })
})

/** Mesaj 39 (Tur 50-A) karar 3–5: her rapor türü AYNI eylem çubuğu — ad ve sıra sabit; türe göre değişen yalnız rozet ve
 *  kilitli eylemler; Excel yalnız çubukta (tablo çatısında yok). */
describe('Mesaj 39 · tek çerçeve, aynı eylem çubuğu', () => {
  // Tur 52 P0 (Mesaj 40 eylem sözlüğü): Kaydet grup 4'te en sağda — Excel · PDF │ Paylaş · Zamanla │ Düzenle · Yıldız │ Kaydet
  // KAPI Tur 56: Excel çubukta değil — sayfanın tek "⋯" menüsünün (kabuk üst çubuğu) ilk öğesi; çubukta 6 eylem
  const SIRA = ['pdf', 'paylas', 'zamanla', 'duzenle', 'yildiz', 'kaydet']
  const cubuk = async () => {
    const c = await screen.findByTestId('rapor-eylem-cubugu')
    await waitFor(() => expect(excelOgesi()).not.toHaveAttribute('data-kilitli'))
    return c
  }
  const eylemler = (c: HTMLElement) => [...c.querySelectorAll<HTMLElement>('[data-eylem]')]
  const adlar = (c: HTMLElement) => eylemler(c).map((b) => b.textContent)
  const kilitliler = (c: HTMLElement) => eylemler(c).filter((b) => b.dataset.kilitli === 'true').map((b) => b.dataset.eylem)

  it('hazır · kurulan · kayıtlı · paylaşılan: 7 eylem aynı sıra; kilitliler görünür + nedeni ikinci satırda', async () => {
    const turler: { adres: string; rozet: string; kilitli: string[]; altinci: string }[] = [
      // Tur 67-A H3: hazır raporda Paylaş kopya ile açık (rol izni varken)
      { adres: '/raporlar/hazir/tedarikci-harcama', rozet: 'hazır rapor', kilitli: [], altinci: 'Düzenle' },
      { adres: '/raporlar/yeni?gorunum=gelismis', rozet: 'kurulan', kilitli: ['paylas', 'zamanla', 'duzenle', 'yildiz'], altinci: 'Düzenle' },
      { adres: '/raporlar/7?gorunum=gelismis', rozet: 'kayıtlı', kilitli: ['duzenle'], altinci: 'Düzenle' },
      { adres: '/raporlar/8?gorunum=gelismis', rozet: 'paylaşılan', kilitli: ['paylas', 'zamanla', 'duzenle'], altinci: 'Benzerini kur' },
    ]
    for (const t of turler) {
      mockServer(handler())
      const { unmount } = renderApp(t.adres)
      const c = await cubuk()
      expect(eylemler(c).map((b) => b.dataset.eylem)).toEqual(SIRA)
      expect(adlar(c)).toEqual(['PDF', 'Paylaş', 'Zamanla', t.altinci, 'Yıldız', 'Kaydet'])
      await waitFor(() => expect(c).toHaveTextContent(t.rozet))
      expect(kilitliler(c)).toEqual(t.kilitli)
      // her kilitli eylemin nedeni ipucunda ve ikinci satırda
      const nedenler = screen.queryByTestId('rapor-kilit-nedenleri')?.textContent ?? ''
      for (const b of eylemler(c).filter((x) => x.dataset.kilitli)) {
        const neden = (b.getAttribute('title') ?? '').replace(/^.*? kilitli: /, '')
        expect(neden.length).toBeGreaterThan(3)
        expect(nedenler).toContain(neden)
      }
      // karar 5: Excel tablo çatısında yok
      const catilar = document.querySelectorAll('.dui-cati')
      catilar.forEach((x) => expect(within(x as HTMLElement).queryByRole('button', { name: /Excel/ })).toBeNull())
      unmount()
    }
  })

  it('kurulan rapor: "Paylaş, Zamanla, Yıldız: önce kaydedin"; kilitli eylem tıklanınca hiçbir şey açılmaz', async () => {
    mockServer(handler())
    renderApp('/raporlar/yeni?gorunum=gelismis')
    const c = await cubuk()
    const paylas = within(c).getByRole('button', { name: /Paylaş/ })
    expect(paylas).toHaveAttribute('aria-disabled', 'true')
    expect(paylas).toHaveAttribute('title', 'Paylaş kilitli: Paylaşmak için önce kaydedin')
    fireEvent.click(paylas)
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(screen.getByTestId('rapor-kilit-nedenleri')).toHaveTextContent('Yıldız: Yıldızlamak için önce kaydedin')
  })

  it('sihirbaz adım 6: eylemler adımın içinde değil, sayfanın çubuğunda', async () => {
    mockServer(handler())
    renderApp('/raporlar/7')
    const c = await cubuk()
    expect(within(c).getByRole('button', { name: 'Kaydet' })).toBeInTheDocument()
    expect(document.querySelector('.dui-wiz__eylemler')).toBeNull()
    expect(within(screen.getByTestId('rapor-sihirbazi')).queryByRole('button', { name: 'Excel' })).toBeNull()
  })

  it('Tur 50-M: /me rol izinleri (50-C) çubuğa bağlı — izinsizde Paylaş/Zamanla/Kaydet/Düzenle kilitli, neden 50-C metni', async () => {
    const h = handler()
    // kayıtlı (sahibi): sayfa kilidi yalnız Düzenle (Gelişmiş açık); geri kalan kilitler ROLDEN gelmeli
    mockServer((url, init) => (url.pathname === '/api/auth/me' ? ok({ ...ADMIN, ozel_anahtarlar: ['export.excel'] }) : h(url, init)))
    const { unmount } = renderApp('/raporlar/7')
    let c = await cubuk()
    await waitFor(() => expect(kilitliler(c)).toEqual(['paylas', 'zamanla', 'duzenle', 'kaydet']))
    expect(within(c).getByRole('button', { name: /Paylaş/ })).toHaveAttribute('title', 'Paylaş kilitli: Rolünüz paylaşmaya izin vermiyor')
    expect(within(c).getByRole('button', { name: /Zamanla/ })).toHaveAttribute('title', 'Zamanla kilitli: Rolünüz zamanlamaya izin vermiyor')
    expect(within(c).getByRole('button', { name: /Kaydet/ })).toHaveAttribute('title', 'Kaydet kilitli: Rolünüz rapor kurmaya izin vermiyor')
    unmount()
    // hazır: Zamanla ve Kaydet rolden kilitli. Tur 67-A H3: Paylaş kopya kaydeder = rapor kurmak → rapor.kur yoksa kilitli
    mockServer((url, init) => (url.pathname === '/api/auth/me' ? ok({ ...ADMIN, ozel_anahtarlar: ['export.excel', 'rapor.paylas'] }) : h(url, init)))
    const { unmount: unmount2 } = renderApp('/raporlar/hazir/tedarikci-harcama')
    c = await cubuk()
    await waitFor(() => expect(within(c).getByRole('button', { name: /Zamanla/ })).toHaveAttribute('title', 'Zamanla kilitli: Rolünüz zamanlamaya izin vermiyor'))
    expect(within(c).getByRole('button', { name: /Kaydet/ })).toHaveAttribute('title', 'Kaydet kilitli: Rolünüz rapor kurmaya izin vermiyor')
    expect(within(c).getByRole('button', { name: /Düzenle/ })).toHaveAttribute('title', 'Düzenle kilitli: Rolünüz rapor kurmaya izin vermiyor')
    expect(within(c).getByRole('button', { name: /Paylaş/ })).toHaveAttribute('title', 'Paylaş kilitli: Paylaşım için Raporlarım’a kopya gerekir — rolünüz rapor kurmaya izin vermiyor')
    unmount2()
    // hazır, rapor.kur var ama rapor.paylas yok: Paylaş rolden kilitli (kopya yolu rol kilidini açmaz)
    mockServer((url, init) => (url.pathname === '/api/auth/me' ? ok({ ...ADMIN, ozel_anahtarlar: ['export.excel', 'rapor.kur'] }) : h(url, init)))
    renderApp('/raporlar/hazir/tedarikci-harcama')
    c = await cubuk()
    await waitFor(() => expect(within(c).getByRole('button', { name: /Paylaş/ })).toHaveAttribute('title', 'Paylaş kilitli: Rolünüz paylaşmaya izin vermiyor'))
    expect(within(c).getByRole('button', { name: /Kaydet/ })).not.toHaveAttribute('data-kilitli')
  })

  it('Excel izni kapalı rolde Excel GİZLENMEZ: kilitli, nedeni yazılı (sunucu da 403)', async () => {
    const h = handler()
    mockServer((url, init) => (url.pathname === '/api/auth/me' ? ok({ ...ADMIN, ozel_anahtarlar: ['ekip.kisi'] }) : h(url, init)))
    renderApp('/raporlar/hazir/tedarikci-harcama')
    await screen.findByRole('heading', { level: 1, name: 'Hangi tedarikçiye ne kadar sipariş verdik?' })
    const c = screen.getByTestId('rapor-eylem-cubugu')
    // Tur 56: Excel çubuğun "⋯" menüsünde (ilk öğe) — açılınca sıra yine sözlük sırası
    const excel = excelOgesi()
    expect(c.contains(excel), 'Excel çubukta değil').toBe(false)
    expect(eylemler(c).map((b) => b.dataset.eylem)).toEqual(SIRA)
    expect(excel).toHaveAttribute('data-kilitli', 'true')
    expect(excel).toHaveAttribute('title', 'Excel indir kilitli: Rolünüzde Excel’e aktarma kapalı')
    expect(screen.getByTestId('rapor-kilit-nedenleri')).toHaveTextContent('Excel: Rolünüzde Excel’e aktarma kapalı')
  })
})
