/** Tur 5 E2b — Süreç ve uyum, Geniş analizler, Veri yol haritası, Süreç eşikleri. Uydurma veri. */
import { describe, expect, it } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { ADMIN, COMPANIES, KPIS, mockServer, renderApp, type Handler } from './harness'
import { parseUyum } from '../pages/UyumPage'
import { parseKatalog, siralaEksik } from '../pages/satinalma/katalog'
import { buildGenisSentence } from '../pages/GenisAnalizlerPage'

const VIEWER = { id: 2, username: 'izleyici', role: 'viewer', must_change_password: false }
const bant = (label: string, siparis: number, h: number | null, t: number | null, pct: number | null, teklifli = 0) => ({
  label,
  siparis,
  harcama_try: h,
  teklifsiz_try: t,
  baglanamaz_try: 0,
  teklifsiz_pct: pct,
  teklifli_siparis: teklifli,
})
const UYUM = {
  cumle: 'Teklifsiz harcama payı %49; en büyük bantta (5 Mn+) %25. 3 sipariş 500 bin TRY üstünde ve onay kaydı boş.',
  bantlar: {
    rows: [
      bant('0–50 bin', 10, 200_000, 100_000, 50, 4),
      bant('50–250 bin', 0, 0, 0, null),
      bant('250 bin–1 Mn', 2, 1_300_000, 700_000, 53.8, 1),
      bant('1–5 Mn', 0, 0, 0, null),
      bant('5 Mn+', 1, 6_000_000, 1_500_000, 25, 1),
    ],
    toplam: bant('Toplam', 13, 7_500_000, 2_300_000, 30.7, 6),
    basis: { kapsama: { n: 5, total: 20, pct: 25 }, kur_yok_siparis: 2 },
  },
  onaysiz: {
    esik_metin: '500 bin TRY',
    siparis: 3,
    toplam_try: 2_100_000,
    en_kucuk_try: 520_000,
    rows: [
      { order_id: 11, order_no: 'S-11', supplier_name: 'Ted Bir', company_name: 'Üç A.Ş.', tutar_try: 1_000_000 },
      { order_id: 12, order_no: 'S-12', supplier_name: 'Ted İki', company_name: 'Üç A.Ş.', tutar_try: 580_000 },
      { order_id: 13, order_no: 'S-13', supplier_name: 'Ted Üç', company_name: 'Beş Ltd.', tutar_try: 520_000 },
    ],
    basis: { kur_yok_siparis: 1 },
  },
  yer_tutucu: { siparis: 2, yalniz_yer_tutucu: 1, kismi: 1, toplam_try: 30_000, rows: [{ order_id: 21, order_no: 'S-21', company_name: 'Üç A.Ş.', gercek_adim: 0, yer_tutucu_adim: 2, tutar_try: 10_000 }] },
  bolunmus: { status: 'kilitli', reason: 'Onay sınırı ayarlanmamış — Ayarlar › Süreç eşikleri’nden sınır girin', cift: null, rows: [] },
  onay_hizi: { rows: [{ etiket: 'ALİ · Üç A.Ş.', medyan_gun: 3.75, siparis: 6, adim: 6 }], az_ornek: [{ etiket: 'VELİ · Beş Ltd.', medyan_gun: 71.4, siparis: 2, adim: 2 }], min_siparis: 5, basis: { text: 'medyan' } },
  talep_eden: { rows: [{ etiket: 'ali · Üç A.Ş.', siparis: 6, harcama_try: 913_000 }], basis: { bos_alan_siparis: 3 } },
  talep_dokumu: { status: 'kilitli', column: 'Talep dökümü', reason: 'talep tablosu gerekli; bugün boş.' },
}
const sutun = (key: string, label: string, over: Record<string, unknown> = {}) => ({
  key,
  label,
  adim: 'fiyat_guveni',
  zorluk: 1,
  durum: 'yok',
  pct: null,
  ozet: `${label} özeti`,
  erp: { logo: 'LOGO_ALAN', mikro: null, canias: null },
  analiz: 2,
  analizler: ['a1', 'a2'],
  ekranlar: ['Fiyat'],
  ekran: 1,
  oncelik: null,
  oncelikli: false,
  ...over,
})
const KATALOG = {
  adimlar: [
    { key: 'temel', no: 1, baslik: 'Temel', ozet: 'sipariş', durum: 'tamam', eksik_sutun: 0 },
    { key: 'fiyat_guveni', no: 2, baslik: 'Fiyat güveni', ozet: 'birim', durum: 'siradaki', eksik_sutun: 2 },
  ],
  sutunlar: [
    sutun('siparis_temel', 'Sipariş', { durum: 'var', pct: 100, adim: 'temel', analiz: 0 }),
    sutun('birim', 'Kalem ölçü birimi', { oncelik: 1, oncelikli: true, analiz: 6, ekran: 5, zorluk: 2, ekranlar: ['Fiyat', 'Ürünler', 'Bulgular', 'Çekmece', 'Kalem'] }),
    sutun('soz', 'Söz verilen teslim tarihi', { oncelik: 2, oncelikli: true, analiz: 5, ekran: 4, zorluk: 1 }),
    sutun('yil', 'Önceki yıllar', { oncelik: 3, oncelikli: true, analiz: 4, ekran: 6, zorluk: 3 }),
  ],
  analizler: [],
  ozet: { toplam: 30, acik: 15, kismi: 0, kilitli: 15, olgunluk_pct: 50, eksik_sutun: 3, acilacak_analiz: 15, sonraki: 'birim' },
  ornekler: [{ key: 'ppv', sutun: 'birim', baslik: 'Örnek: birim gelince PPV', tur: 'cubuk', satirlar: [{ etiket: 'Örnek ürün A', yuzde: 49.2, tutar_mn: 0.7 }], not: 'örnek' }],
  basis: { erp_alan_adlari: 'örnek — ERP yöneticinizle teyit edin' },
}
const SETTINGS = { onay_siniri: '1000000', 'onay_siniri:3': '500000' }

function handler(me: unknown = ADMIN, uyum: unknown = UYUM, settings: unknown = SETTINGS): Handler {
  return (url) => {
    const ok = (body: unknown) => ({ status: 200, body })
    switch (url.pathname) {
      case '/api/auth/me':
        return ok(me)
      case '/api/analytics/companies':
        return ok(COMPANIES)
      case '/api/analytics/kpis':
        return ok(KPIS)
      case '/api/analytics/uyum':
        return ok(uyum)
      case '/api/capabilities/katalog':
        return ok(KATALOG)
      case '/api/capabilities':
        return ok({ analyses: [], summary: {}, fields: [], breakdown_dims: [], basis: {} })
      case '/api/settings/':
        return ok(settings)
      case '/api/auth/users':
      case '/api/settings/backups':
        return ok([])
    }
    return undefined
  }
}

describe('Süreç ve uyum', () => {
  it('parseUyum: bantlar, eşik metni, kilitler sunucudan; boş bant yüzdesi null kalır', () => {
    const u = parseUyum(UYUM)
    expect(u).not.toBeNull()
    expect(u?.bantlar.map((b) => b.label)).toEqual(['0–50 bin', '50–250 bin', '250 bin–1 Mn', '1–5 Mn', '5 Mn+'])
    expect(u?.bantlar[1]?.pct).toBeNull()
    expect(u?.kapsamaPct).toBe(25)
    expect(u?.bolunmus.kilitli).toBe(true)
    expect(u?.talepDokumu.kilitli).toBe(true)
    expect(u?.onaysiz.rows.map((r) => r.orderNo)).toEqual(['S-11', 'S-12', 'S-13'])
    expect(u?.onayHizi.azOrnek.map((r) => r.etiket)).toEqual(['VELİ · Beş Ltd.'])
  })

  it('ekran: sunucu cümlesi, bant tablosu, onaysız liste, yer tutucu notu, kilitli kartlar', async () => {
    mockServer(handler())
    renderApp('/analizler/surec-uyum')
    expect(await screen.findByText(/Teklifsiz harcama payı %49/)).toBeInTheDocument()
    const t = await screen.findByRole('table', { name: 'Teklifsiz harcama bantları' })
    expect(within(t).getAllByRole('row')).toHaveLength(7) // başlık + 5 bant + toplam
    expect(within(t).getAllByText('bantta sipariş yok')).toHaveLength(2) // boş bant %0 çizilmez
    expect(screen.getByText(/kalemlerin %25,0’i bağlı/)).toBeInTheDocument()
    expect(screen.getByText(/Kur yok: 2 sipariş bantlara girmedi/)).toBeInTheDocument()
    expect(screen.getByText('500 bin TRY üstü, onay kaydı boş')).toBeInTheDocument()
    expect(screen.getByText('S-11')).toBeInTheDocument()
    expect(screen.getByText(/Onay tarihi 01\.01\.2100 olan \(ERP yer tutucusu\) ya da onaylayanı boş adım/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '2 siparişi aç' }))
    expect(await screen.findByText('S-21')).toBeInTheDocument()
    expect(screen.getByText('onay sınırı')).toBeInTheDocument() // bölünmüş: kilit
    // Tur 53 P1: onay sınırı Hesap kuralları › Ekip'te; bağlantı satırı doğrudan vurgular
    expect(screen.getByRole('link', { name: 'Ayarlar’dan sınır girin' })).toHaveAttribute('href', '/ayarlar/kurallar/ekip?vurgu=onay_siniri')
    expect(screen.getByText('3,8 gün · 6')).toBeInTheDocument()
    expect(screen.queryByText('VELİ · Beş Ltd.')).toBeNull() // az örnek sıralamaya girmez
    expect(screen.getByTestId('az-ornek')).toHaveTextContent('az örnek (5 siparişten az): 1 onaylayan')
    fireEvent.click(within(screen.getByTestId('az-ornek')).getByRole('button', { name: 'göster' }))
    expect(await screen.findByText('VELİ · Beş Ltd.')).toBeInTheDocument()
    expect(screen.getByText(/talep eden alanı boş: 3 sipariş/)).toBeInTheDocument()
    expect(screen.getByText('Talep dökümü')).toBeInTheDocument()
  })

  it('düzeltme turu: tutar boş ve eksi tutar (iade) sayaçları ekranda (O4, Y1)', async () => {
    const ek = { ...UYUM, bantlar: { ...UYUM.bantlar, basis: { ...UYUM.bantlar.basis, tutar_bos_siparis: 1, eksi_tutar_siparis: 2, eksi_tutar_try: -150_000 } } }
    const u = parseUyum(ek)
    expect(u?.tutarBosSiparis).toBe(1)
    expect(u?.eksi).toEqual({ siparis: 2, toplam: -150_000 })
    expect(u?.bantKilit).toBeNull()
    mockServer(handler(ADMIN, { ...ek, onaysiz: { ...UYUM.onaysiz, basis: { kur_yok_siparis: 0, eksi_tutar_siparis: 2 } } }))
    renderApp('/analizler/surec-uyum')
    expect(await screen.findByText(/Tutar boş: 1 sipariş bantlara girmedi/)).toBeInTheDocument()
    expect(screen.getByText(/Eksi tutar \(iade\): 2 sipariş/)).toBeInTheDocument()
    expect(screen.getByText(/eksi tutar \(iade\) 2 sipariş listeye girmez/)).toBeInTheDocument()
    expect(screen.getByText('Onay sınırı altı bölünmüş sipariş')).toBeInTheDocument()
  })

  it('düzeltme turu: teklif dökümü yoksa bant kartı kilitli, "teklifsiz" yüzdesi çizilmez', async () => {
    const nul = (label: string, siparis: number, h: number) => ({ ...bant(label, siparis, h, null, null), baglanamaz_try: null, teklifli_siparis: null })
    const kilitli = {
      ...UYUM,
      cumle: '3 sipariş 500 bin TRY üstünde ve onay kaydı boş.',
      bantlar: {
        status: 'kilitli',
        reason: 'Teklif dökümü yüklenmedi — teklif alınıp alınmadığı bilinemez; teklifsiz payı hesaplanmaz.',
        column: 'Teklif dökümü',
        rows: [nul('0–50 bin', 10, 200_000), nul('50–250 bin', 0, 0), nul('250 bin–1 Mn', 2, 1_300_000), nul('1–5 Mn', 0, 0), nul('5 Mn+', 1, 6_000_000)],
        toplam: nul('Toplam', 13, 7_500_000),
        basis: { kapsama: { n: 0, total: 20, pct: 0 }, kur_yok_siparis: 0, teklif_satir: 0 },
      },
    }
    expect(parseUyum(kilitli)?.bantKilit?.column).toBe('Teklif dökümü')
    mockServer(handler(ADMIN, kilitli))
    renderApp('/analizler/surec-uyum')
    expect(await screen.findByText(/Teklif dökümü yüklenmedi/)).toBeInTheDocument()
    expect(screen.queryByRole('table', { name: 'Teklifsiz harcama bantları' })).toBeNull()
    expect(screen.queryByText(/%100/)).toBeNull()
    expect(screen.getByTestId('bant-disi')).toHaveTextContent('13 sipariş · 7,5 Mn bantlarda.')
  })

  it('izleyici: sınır kilidi Ayarlar bağlantısı vermez', async () => {
    mockServer(handler(VIEWER))
    renderApp('/analizler/surec-uyum')
    expect(await screen.findByText('Yönetici Ayarlar’dan sınır girer.')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Ayarlar’dan sınır girin' })).toBeNull()
  })
})

// ── Denetim düzeltmesi (Tur 7 t7a B5/B6): Uyum kilitleri — izleyicide eylem YOK; bant kilidi katalogun `teklif` sütununa bağlı
const UYUM_KILITLI = {
  ...UYUM,
  bantlar: { status: 'kilitli', reason: 'Teklif dökümü yüklenmedi.', column: 'Teklif dökümü', rows: [], toplam: null, basis: {} },
}
const KATALOG_KILIT = {
  ...KATALOG,
  sutunlar: [
    { key: 'teklif', label: 'Teklif', adim: 'temel', durum: 'yok', pct: null, erp: { logo: 'ORNEK.TEKLIF_ALANI', mikro: null, canias: null }, analizler: [], ekranlar: [] },
    { key: 'talep_dokumu', label: 'Talep dökümü', adim: 'uyum_butce', durum: 'yok', pct: null, erp: { logo: 'ORNEK.TALEP_ALANI', mikro: null, canias: null }, analizler: [], ekranlar: [] },
  ],
}
const kilitHandler = (me: unknown): Handler => {
  const h = handler(me, UYUM_KILITLI)
  return (url, init) => (url.pathname === '/api/capabilities/katalog' ? { status: 200, body: KATALOG_KILIT } : h(url, init))
}

describe('Süreç ve uyum · kilitler (M12)', () => {
  it('yönetici: teklif ve talep dökümü kilidi katalogdan ERP örnek adı + Veri yol haritası', async () => {
    mockServer(kilitHandler(ADMIN))
    renderApp('/analizler/surec-uyum')
    expect(await screen.findByText('ORNEK.TEKLIF_ALANI')).toBeInTheDocument()
    expect(screen.getByText('ORNEK.TALEP_ALANI')).toBeInTheDocument()
    expect(screen.getAllByRole('link', { name: /Veri yol haritası/ })).toHaveLength(2)
  })
  it('izleyici: kilitlerde Veri yol haritası da "Nasıl içeri aktarılır" da yok (eylem yok)', async () => {
    mockServer(kilitHandler(VIEWER))
    renderApp('/analizler/surec-uyum')
    expect(await screen.findByText('ORNEK.TEKLIF_ALANI')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /Veri yol haritası/ })).toBeNull()
    expect(screen.queryByRole('link', { name: 'Nasıl içeri aktarılır' })).toBeNull()
  })
})

describe('Geniş analizler + Veri yol haritası', () => {
  it('katalog: öncelik sırası sunucudan; ekran ve zorluk sıralaması', () => {
    const k = parseKatalog(KATALOG)
    expect(k?.eksik.map((c) => c.key)).toEqual(['birim', 'soz', 'yil'])
    expect(siralaEksik(k?.eksik ?? [], 'ekran').map((c) => c.key)).toEqual(['yil', 'birim', 'soz'])
    expect(siralaEksik(k?.eksik ?? [], 'zorluk').map((c) => c.key)).toEqual(['soz', 'birim', 'yil'])
    const cumle = buildGenisSentence(k!).map((p) => (typeof p === 'string' ? p : p.text)).join('')
    expect(cumle).toBe('3 sütun eklenirse 15 yeni analiz açılır. En hızlı kazanç: Kalem ölçü birimi ve Söz verilen teslim tarihi.')
  })

  it('Geniş analizler ekranı: kartlar, sıralama sekmesi, örnek damgası', async () => {
    mockServer(handler())
    renderApp('/analizler/genis-analizler')
    const kartlar = await screen.findByTestId('genis-kartlar')
    expect(within(kartlar).getAllByRole('heading').map((h) => h.textContent)).toEqual(['Kalem ölçü birimi', 'Söz verilen teslim tarihi', 'Önceki yıllar'])
    fireEvent.click(screen.getByRole('radio', { name: 'Zorluğa göre' }))
    await waitFor(() =>
      expect(within(screen.getByTestId('genis-kartlar')).getAllByRole('heading').map((h) => h.textContent)).toEqual(['Söz verilen teslim tarihi', 'Kalem ölçü birimi', 'Önceki yıllar']),
    )
    expect(screen.getByText('örnek · gerçek veri değil')).toBeInTheDocument()
    expect(screen.getByText(/15 \/ 30 analiz açık/)).toBeInTheDocument()
  })

  it('Veri yol haritası (Ayarlar, yönetici): olgunluk katalogdan, ERP adları örnek etiketli', async () => {
    mockServer(handler())
    renderApp('/ayarlar?bolum=veri-yol-haritasi')
    expect(await screen.findByTestId('olgunluk')).toHaveTextContent('15 / 30 analiz açık')
    expect(screen.getByText('Logo (örnek)')).toBeInTheDocument()
    expect(screen.getAllByText('Kalem ölçü birimi').length).toBeGreaterThan(0)
    expect(screen.getAllByText('öncelikli')).toHaveLength(3)
    expect(screen.getByText('Alan adları örnektir')).toBeInTheDocument()
  })

  // Tur 53 P1 (Mesaj 38): Süreç eşikleri emekli → Hesap kuralları (kayıt GET /api/ayarlar/kurallar). Eski adres kalıcı
  // (?bolum=surec-esikleri → /ayarlar/kurallar/tumu); aynı kurallar artık tek satır düzeninde, istisna kuralın altında.
  const sk = (o: Record<string, unknown>) => ({
    konu: 'ekip', konu_adi: 'Ekip', aciklama: null, birim: 'TL', tur: 'sayi', min: 0, maks: null, kullanan: [], varsayilandan_farkli: false,
    degerler_farkli: false, okuma_hatasi: null, firma_istisnasi: null, son_degisiklik: { durum: 'kayit_yok', kayit_baslangic: null },
    anahtarlar: [{ anahtar: o.anahtar, depo: 'settings', deger: o.deger, varsayilan: o.varsayilan, kayitli: true }], ...o,
  })
  const kurallarHandler = (genel: number | null): Handler => (url, init) =>
    url.pathname === '/api/ayarlar/kurallar'
      ? {
          status: 200,
          body: {
            toplam: 4, denetim_baslangic: null, konular: [{ anahtar: 'teklif', ad: 'Teklif', kural_sayisi: 1 }, { anahtar: 'risk', ad: 'Risk', kural_sayisi: 1 }, { anahtar: 'ekip', ad: 'Ekip', kural_sayisi: 2 }],
            kurallar: [
              sk({ anahtar: 'analiz_tasarruf_pencere_gun', konu: 'teklif', ad: 'Tasarruf teklif penceresi', birim: 'gün', tur: 'tamsayi', deger: 365, varsayilan: 365 }),
              sk({ anahtar: 'uyum_onaysiz_esik_tl', konu: 'risk', ad: 'Onaysız sipariş tutarı', deger: 500000, varsayilan: 500000 }),
              sk({ anahtar: 'onay_siniri', ad: 'Onay sınırı', deger: genel, varsayilan: null, varsayilandan_farkli: null,
                   firma_istisnasi: [{ firma_id: 3, firma_kodu: 'U3', firma_adi: 'Üç A.Ş.', anahtar: 'onay_siniri:3', deger: 500000, son_degisiklik: { durum: 'kayit_yok', kayit_baslangic: null } }] }),
              sk({ anahtar: 'uyum_onay_hizi_min_siparis', ad: 'Onay hızı en az sipariş', birim: 'sipariş', tur: 'tamsayi', deger: 5, varsayilan: 5 }),
            ],
          },
        }
      : handler()(url, init)

  it('Süreç eşikleri → Hesap kuralları: genel onay sınırı + firma istisnası altında, 500 bin eşiği, teklif penceresi', async () => {
    mockServer(kurallarHandler(1000000))
    renderApp('/ayarlar?bolum=surec-esikleri')
    const o = await screen.findByTestId('kural-onay_siniri')
    expect(within(o).getByTestId('kural-deger')).toHaveTextContent('1.000.000 TL')
    expect(within(o).getByTestId('kural-varsayilan')).toHaveTextContent('varsayılan bilinmiyor')
    expect(screen.getByTestId('kural-uyum_onaysiz_esik_tl')).toHaveTextContent('500.000 TL')
    expect(screen.getByTestId('kural-analiz_tasarruf_pencere_gun')).toHaveTextContent('365 gün')
    expect(screen.getByTestId('kural-uyum_onay_hizi_min_siparis')).toHaveTextContent('Onay hızı en az sipariş')
    const ist = screen.getByTestId('istisna-3')
    expect(ist).toHaveTextContent('Üç A.Ş.')
    expect(ist).toHaveTextContent('500.000 TL')
    expect(within(ist).getByRole('button', { name: 'Kaldır' })).toBeInTheDocument()
    expect(screen.queryByRole('table', { name: 'Süreç eşikleri' })).toBeNull()
  })

  it('Süreç eşikleri: genel sınır yokken istisna kaldırma sorusu "genel sınır yok, kart kilitli" der (O3)', async () => {
    mockServer(kurallarHandler(null))
    renderApp('/ayarlar?bolum=surec-esikleri')
    const o = await screen.findByTestId('kural-onay_siniri')
    expect(within(o).getByTestId('kural-deger')).toHaveTextContent('ayarlanmamış')
    fireEvent.click(within(screen.getByTestId('istisna-3')).getByRole('button', { name: 'Kaldır' }))
    expect(screen.getByTestId('istisna-onay-3')).toHaveTextContent('genel sınır yok, kart kilitli kalır')
    expect(screen.getByTestId('istisna-3')).toHaveTextContent('genel: ayarlanmamış')
  })
})

describe('Geniş analizler: sütun kuralı altında kapsam dışı sütun "yok" okunmaz (Tur 5 entegrasyon)', () => {
  it('parseKatalog kapsam_disi durumunu korur; bilinmeyen durum yok olur', () => {
    const k = parseKatalog({ sutunlar: [{ key: 'a', label: 'A', durum: 'kapsam_disi' }, { key: 'b', label: 'B', durum: 'tuhaf' }] })
    expect(k?.sutunlar.map((c) => c.durum)).toEqual(['kapsam_disi', 'yok'])
  })
})
