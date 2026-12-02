/**
 * Tur 53 P1 (Mesaj 38 m38-hesap-kurallari) — Hesap kuralları: tek satır düzeni, konu süzgeci, varsayılan (null →
 * "varsayılan bilinmiyor" + düğme kapalı), Varsayılana dön onayı, satır altı düzenleme onayı, firma istisnası, birleşik
 * seri onay (iki anahtara aynı değer; farklıysa uyarı + iki değer), "kural değişti" BİLGİ şeridi (sahte "hesaplanıyor"
 * yok), ?vurgu=. Sahte sunucu; tüm firma/kişi adları UYDURMA. Sayılar fikstürden, tasarımın fikstürü (250.000, Elif…) yok.
 */
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { kurallarCoz, degerMetni } from '../pages/ayarlar/kurallar/kuralVeri'
import { happyHandler, mockServer, renderApp, type Handler } from './harness'

const ok = (body: unknown) => ({ status: 200, body })
const konum = () => screen.getByTestId('location').textContent
const KAYIT_YOK = { durum: 'kayit_yok', kayit_baslangic: '2026-10-01 08:00:00' }

function kural(o: Record<string, unknown>) {
  const anahtar = o.anahtar as string
  return {
    konu_adi: null, aciklama: null, birim: null, tur: 'tamsayi', min: 0, maks: null, kullanan: [],
    varsayilandan_farkli: false, degerler_farkli: false, okuma_hatasi: null, firma_istisnasi: null,
    son_degisiklik: KAYIT_YOK,
    anahtarlar: [{ anahtar, depo: 'settings', deger: o.deger, varsayilan: o.varsayilan, kayitli: false }],
    ...o,
  }
}

const KURALLAR = {
  toplam: 7,
  denetim_baslangic: '2026-10-01 08:00:00',
  konular: [
    { anahtar: 'teslim', ad: 'Teslim', kural_sayisi: 2 },
    { anahtar: 'teklif', ad: 'Teklif', kural_sayisi: 1 },
    { anahtar: 'ekip', ad: 'Ekip', kural_sayisi: 3 },
    { anahtar: 'nakliye', ad: 'Nakliye', kural_sayisi: 1 },
  ],
  kurallar: [
    kural({
      anahtar: 'analiz_gecikme_esik_gun', konu: 'teslim', konu_adi: 'Teslim', ad: 'Gecikme sınırı', birim: 'gün', deger: 120, varsayilan: 90,
      varsayilandan_farkli: true, aciklama: 'sunucu metni: sipariş tarihinden (yoksa onaydan) bu yana gün',
      kullanan: ['Risk', 'Açık siparişler'],
      son_degisiklik: { durum: 'var', ts: '2026-10-10 09:30:00', kullanici: 'uyd_admin', eylem: 'ayar_degistir', eski: null, yeni: '120' },
    }),
    kural({ anahtar: 'miktar_toleransi_yuzde', konu: 'teslim', ad: 'Miktar toleransı', birim: '%', tur: 'sayi', maks: 100, deger: 20, varsayilan: 20 }),
    kural({ anahtar: 'teklif_analizi_evrak_tipleri', konu: 'teklif', ad: 'Teklif analizi evrak tipleri', tur: 'kod_listesi', min: null, deger: ['PO001'], varsayilan: ['PO001'], kullanan: ['Teklifler'] }),
    kural({
      anahtar: 'onay_siniri', konu: 'ekip', ad: 'Onay sınırı', birim: 'TL', tur: 'sayi', deger: 400000, varsayilan: null, varsayilandan_farkli: null,
      kullanan: ['Analizler › Süreç ve uyum'],
      firma_istisnasi: [
        { firma_id: 901, firma_kodu: 'UYD1', firma_adi: 'Uydurma Firma A', anahtar: 'onay_siniri:901', deger: 750000,
          son_degisiklik: { durum: 'var', ts: '2026-10-12 07:00:00', kullanici: 'uyd_mudur', eylem: 'ayar_degistir', eski: null, yeni: null } },
      ],
    }),
    kural({
      anahtar: 'yavas_gun', konu: 'ekip', ad: 'Uzun onay bekleme', birim: 'gün', deger: 12, varsayilan: 7, varsayilandan_farkli: true,
      anahtarlar: [{ anahtar: 'yavas_gun', depo: 'ekip_ayar', deger: 12, varsayilan: 7, kayitli: true }],
      son_degisiklik: { durum: 'var', ts: '2026-10-11 10:00:00', kullanici: 'uyd_admin', eylem: 'ekip_ayar', eski: 7, yeni: 12 },
    }),
    kural({
      anahtar: 'seri_onay_adet', konu: 'ekip', ad: 'Seri onay adedi', birim: 'onay', min: 1, deger: null, varsayilan: 5,
      varsayilandan_farkli: null, degerler_farkli: true, kullanan: ['Ekip', 'Yönetici Göstergeleri'],
      anahtarlar: [
        { anahtar: 'toplu_onay_adet', depo: 'ekip_ayar', deger: 7, varsayilan: 5, kayitli: true },
        { anahtar: 'yonetici_seri_onay_min_onay', depo: 'settings', deger: 5, varsayilan: 5, kayitli: false },
      ],
    }),
    kural({ anahtar: 'nakliye_kalem_kurali', konu: 'nakliye', ad: 'Nakliye kalemi kuralı', tur: 'kural_listesi', min: null, deger: [{ tur: 'kod', deger: '*-HZM-403' }], varsayilan: [], varsayilandan_farkli: true }),
  ],
}

const FIRMALAR = [
  { id: 901, code: 'UYD1', name: 'Uydurma Firma A' },
  { id: 902, code: 'UYD2', name: 'Uydurma Firma B' },
]

function sunucu(ek?: Handler) {
  return mockServer((url, init) => {
    const e = ek?.(url, init)
    if (e) return e
    if (url.pathname === '/api/ayarlar/kurallar') return ok(KURALLAR)
    if (url.pathname === '/api/analytics/companies') return ok(FIRMALAR)
    if (init.method === 'PUT' && url.pathname.startsWith('/api/settings/')) return ok({ ok: true })
    if (init.method === 'POST' && url.pathname === '/api/ekip/ayar') return ok({ ayar: {}, aciklama: {} })
    return happyHandler(url, init)
  })
}

const satir = async (anahtar: string) => screen.findByTestId(`kural-${anahtar}`)
const yazimlar = (calls: { method: string; path: string; body: unknown }[]) => calls.filter((c) => c.method !== 'GET').map((c) => [c.method, decodeURIComponent(c.path), c.body]) // ':' yolda %3A, sunucu çözer

describe('M38 Hesap kuralları — liste', () => {
  it('Tümü: konu başlıkları ve sayılar SUNUCUDAN; satır = ad + sunucu açıklaması · değer · varsayılan · kullanıldığı yer · son değişiklik', async () => {
    sunucu()
    renderApp('/ayarlar/kurallar/tumu')
    const g = await satir('analiz_gecikme_esik_gun')
    expect(g).toHaveTextContent('Gecikme sınırı')
    expect(g).toHaveTextContent('sunucu metni: sipariş tarihinden (yoksa onaydan) bu yana gün') // etki cümlesi uçtan
    expect(within(g).getByTestId('kural-deger')).toHaveTextContent('120 gün')
    expect(within(g).getByTestId('kural-varsayilan')).toHaveTextContent('90 gün')
    expect(g).toHaveTextContent('Risk · Açık siparişler')
    expect(within(g).getByTestId('kural-son')).toHaveTextContent(/uyd_admin · 10\.10\.2026/)
    expect(within(g).getByTestId('kural-farkli')).toBeInTheDocument() // turuncu nokta
    // varsayılanla aynı satırda nokta ve Varsayılana dön yok
    const m = await satir('miktar_toleransi_yuzde')
    expect(within(m).queryByTestId('kural-farkli')).toBeNull()
    expect(within(m).queryByRole('button', { name: 'Varsayılana dön' })).toBeNull()
    expect(within(m).getByTestId('kural-son')).toHaveTextContent('kayıt yok')
    // konu başlıkları ve süzgeç sayıları kayıttan (fikstür 30/6/4 değil)
    for (const [ad, n] of [['Teslim', 2], ['Teklif', 1], ['Ekip', 3], ['Nakliye', 1]] as const)
      expect(screen.getByRole('heading', { name: `${ad} ${n}`, level: 3 })).toBeInTheDocument()
    expect(screen.getByTestId('kural-konu-tumu')).toHaveTextContent('Tümü 7')
    expect(screen.getByTestId('kural-denetim-baslangic')).toHaveTextContent('01.10.2026')
    expect(document.body.textContent).not.toMatch(/hesaplanıyor/i)
    // eski bölüm başlıkları ve eski tablolar yok (çerçeve başlığı tek)
    expect(screen.queryByRole('table', { name: 'Analiz eşikleri' })).toBeNull()
    expect(screen.queryByRole('table', { name: 'Süreç eşikleri' })).toBeNull()
    expect(screen.getAllByRole('heading', { name: 'Tümü' })).toHaveLength(1)
  })

  it('konu süzgeci ?konu= yalnız o konuyu gösterir', async () => {
    sunucu()
    renderApp('/ayarlar/kurallar/tumu')
    fireEvent.click(await screen.findByTestId('kural-konu-ekip'))
    await waitFor(() => expect(konum()).toBe('/ayarlar/kurallar/tumu?konu=ekip'))
    expect(await screen.findByRole('table', { name: 'Hesap kuralları · Ekip' })).toBeInTheDocument()
    expect(screen.queryByTestId('kural-analiz_gecikme_esik_gun')).toBeNull()
    expect(screen.getByTestId('kural-konu-ekip')).toHaveAttribute('aria-current', 'page')
  })

  it('uç 500 → hata durumu; satır ve 0 uydurulmaz', async () => {
    sunucu((url) => (url.pathname === '/api/ayarlar/kurallar' ? { status: 500, body: { detail: 'patladı' } } : undefined))
    renderApp('/ayarlar/kurallar/tumu')
    expect(await screen.findByText(/Hesap kuralları alınamadı/)).toBeInTheDocument()
    expect(screen.queryByTestId(/^kural-analiz/)).toBeNull()
  })

  it('kurallarCoz: tanınmayan gövde null; liste değerleri öğe sayısıyla', () => {
    expect(kurallarCoz({ kurallar: 'x' })).toBeNull()
    expect(kurallarCoz(KURALLAR)?.kurallar).toHaveLength(7)
    expect(degerMetni({ tur: 'kod_listesi', birim: null }, [])).toBe('tüm tipler')
    expect(degerMetni({ tur: 'kural_listesi', birim: null }, [{}, {}, {}])).toBe('3 kural')
    expect(degerMetni({ tur: 'tamsayi', birim: 'gün' }, null)).toBeNull() // asla 0
  })
})

describe('M38 Hesap kuralları — varsayılan ve düzenleme', () => {
  it('varsayılan null → "varsayılan bilinmiyor" ve Varsayılana dön KAPALI', async () => {
    sunucu()
    renderApp('/ayarlar/kurallar/tumu')
    const o = await satir('onay_siniri')
    expect(within(o).getByTestId('kural-varsayilan')).toHaveTextContent('varsayılan bilinmiyor')
    expect(within(o).getByRole('button', { name: 'Varsayılana dön' })).toBeDisabled()
    expect(within(o).getByTestId('kural-varsayilan').textContent).not.toMatch(/\b0\b/)
  })

  it('Varsayılana dön: satır altında eski → varsayılan + etkilenen ekranlar; onayla PUT boş değer; BİLGİ şeridi', async () => {
    const s = sunucu()
    renderApp('/ayarlar/kurallar/tumu')
    fireEvent.click(within(await satir('analiz_gecikme_esik_gun')).getByRole('button', { name: 'Varsayılana dön' }))
    const onay = screen.getByTestId('kural-onay-analiz_gecikme_esik_gun')
    expect(onay).toHaveTextContent(/120 gün\s*→\s*90 gün/)
    expect(onay).toHaveTextContent('Etkilenen ekranlar: Risk · Açık siparişler')
    expect(yazimlar(s.calls)).toEqual([]) // onaysız yazım yok
    fireEvent.click(within(onay).getByRole('button', { name: 'Varsayılana dön' }))
    await waitFor(() => expect(yazimlar(s.calls)).toEqual([['PUT', '/api/settings/analiz_gecikme_esik_gun', { value: '' }]]))
    const serit = await screen.findByTestId('kural-degisti-seridi')
    expect(serit).toHaveTextContent('Kural değişti · ekranlar yeni kuralla hesaplanır')
    expect(serit.textContent).not.toMatch(/hesaplanıyor/i)
  })

  it('ekip deposunda varsayılana dön = anahtarın varsayılanı POST /api/ekip/ayar', async () => {
    const s = sunucu()
    renderApp('/ayarlar/kurallar/tumu?konu=ekip')
    fireEvent.click(within(await satir('yavas_gun')).getByRole('button', { name: 'Varsayılana dön' }))
    fireEvent.click(within(screen.getByTestId('kural-onay-yavas_gun')).getByRole('button', { name: 'Varsayılana dön' }))
    await waitFor(() => expect(yazimlar(s.calls)).toEqual([['POST', '/api/ekip/ayar', { yavas_gun: 7 }]]))
    // ekip son değişikliği eski → yeni (P1 sunucu ekledi)
    expect(within(await satir('yavas_gun')).getByTestId('kural-son')).toHaveTextContent(/7 gün\s*→\s*12 gün/)
  })

  it('Değiştir: sınır dışı değer kaydetmez; geçerli değerde eski → yeni + Kaydet → PUT', async () => {
    const s = sunucu()
    renderApp('/ayarlar/kurallar/tumu')
    fireEvent.click(within(await satir('miktar_toleransi_yuzde')).getByRole('button', { name: 'Değiştir' }))
    const giris = screen.getByRole('textbox', { name: 'Miktar toleransı yeni değer' })
    const onay = screen.getByTestId('kural-onay-miktar_toleransi_yuzde')
    fireEvent.change(giris, { target: { value: '150' } })
    expect(within(onay).getByRole('alert')).toHaveTextContent('En çok %100')
    expect(within(onay).getByRole('button', { name: 'Kaydet' })).toBeDisabled()
    fireEvent.change(giris, { target: { value: '20' } })
    expect(within(onay).getByRole('button', { name: 'Kaydet' })).toBeDisabled() // aynı değer
    fireEvent.change(giris, { target: { value: '12,5' } })
    expect(onay).toHaveTextContent(/%20\s*→\s*%12,5/)
    fireEvent.click(within(onay).getByRole('button', { name: 'Kaydet' }))
    await waitFor(() => expect(yazimlar(s.calls)).toEqual([['PUT', '/api/settings/miktar_toleransi_yuzde', { value: '12.5' }]]))
    expect(await screen.findByTestId('kural-degisti-seridi')).toBeInTheDocument()
  })
})

describe('M38 Hesap kuralları — seri onay birleşik satır', () => {
  it('değerler farklı: uyarı + iki değer; kaydet İKİ anahtara aynı değeri yazar', async () => {
    const s = sunucu()
    renderApp('/ayarlar/kurallar/tumu')
    const r = await satir('seri_onay_adet')
    const d = within(r).getByTestId('kural-deger')
    expect(d).toHaveTextContent('iki değer farklı')
    expect(d).toHaveTextContent('Ekip: 7 onay')
    expect(d).toHaveTextContent('Yönetici Göstergeleri: 5 onay')
    expect(r).toHaveTextContent('birleşti')
    fireEvent.click(within(r).getByRole('button', { name: 'Değiştir' }))
    fireEvent.change(screen.getByRole('textbox', { name: 'Seri onay adedi yeni değer' }), { target: { value: '6' } })
    const onay = screen.getByTestId('kural-onay-seri_onay_adet')
    expect(onay).toHaveTextContent('toplu_onay_adet')
    expect(onay).toHaveTextContent('yonetici_seri_onay_min_onay')
    fireEvent.click(within(onay).getByRole('button', { name: 'Kaydet' }))
    await waitFor(() =>
      expect(yazimlar(s.calls)).toEqual([
        ['POST', '/api/ekip/ayar', { toplu_onay_adet: 6 }],
        ['PUT', '/api/settings/yonetici_seri_onay_min_onay', { value: '6' }],
      ]),
    )
  })

  it('ikinci anahtar yazılamazsa kısmi sonuç açıkça söylenir', async () => {
    sunucu((url, init) => (init.method === 'PUT' && url.pathname === '/api/settings/yonetici_seri_onay_min_onay' ? { status: 500, body: { detail: 'disk dolu' } } : undefined))
    renderApp('/ayarlar/kurallar/tumu')
    fireEvent.click(within(await satir('seri_onay_adet')).getByRole('button', { name: 'Değiştir' }))
    fireEvent.change(screen.getByRole('textbox', { name: 'Seri onay adedi yeni değer' }), { target: { value: '6' } })
    fireEvent.click(within(screen.getByTestId('kural-onay-seri_onay_adet')).getByRole('button', { name: 'Kaydet' }))
    expect(await screen.findByText(/toplu_onay_adet yazıldı; yonetici_seri_onay_min_onay yazılamadı/)).toBeInTheDocument()
  })
})

describe('M38 Hesap kuralları — firma istisnası ve liste kuralları', () => {
  it('istisna kuralın altında kim/ne zaman ile; Kaldır onaylı PUT boş; Firma ekle PUT onay_siniri:<id>', async () => {
    const s = sunucu()
    renderApp('/ayarlar/kurallar/tumu')
    const ist = await screen.findByTestId('istisna-901')
    expect(ist).toHaveTextContent('Uydurma Firma A')
    expect(ist).toHaveTextContent('750.000 TL')
    expect(ist).toHaveTextContent(/uyd_mudur · 12\.10\.2026/)
    // DOM sırası: onay sınırı satırı → istisna → firma ekle
    const o = await satir('onay_siniri')
    expect(o.compareDocumentPosition(ist) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    fireEvent.click(within(ist).getByRole('button', { name: 'Kaldır' }))
    const soru = screen.getByTestId('istisna-onay-901')
    expect(soru).toHaveTextContent(/genel sınır\s*400\.000 TL\s*geçerli olur/)
    fireEvent.click(within(soru).getByRole('button', { name: 'Kaldır' }))
    await waitFor(() => expect(yazimlar(s.calls)).toEqual([['PUT', '/api/settings/onay_siniri:901', { value: '' }]]))

    const ekle = screen.getByTestId('istisna-ekle')
    const sec = within(ekle).getByRole('combobox', { name: 'İstisna firması' })
    await waitFor(() => expect(within(sec).getAllByRole('option').map((x) => x.textContent)).toEqual(['Firma seçin', 'Uydurma Firma B'])) // var olan firma listede yok
    fireEvent.change(sec, { target: { value: '902' } })
    fireEvent.change(within(ekle).getByRole('textbox', { name: 'İstisna değeri' }), { target: { value: '500.000' } })
    expect(within(ekle).getByRole('button', { name: 'Firma ekle' })).toBeEnabled()
    fireEvent.click(within(ekle).getByRole('button', { name: 'Firma ekle' }))
    await waitFor(() => expect(yazimlar(s.calls).at(-1)).toEqual(['PUT', '/api/settings/onay_siniri:902', { value: '500000' }]))
  })

  it('kod listesi: Aç → çipler; Tüm tipler → eski → yeni onayı → PUT "[]"', async () => {
    const s = sunucu()
    renderApp('/ayarlar/kurallar/tumu')
    const r = await satir('teklif_analizi_evrak_tipleri')
    expect(within(r).getByTestId('kural-deger')).toHaveTextContent('PO001')
    fireEvent.click(within(r).getByRole('button', { name: 'Aç' }))
    const l = screen.getByTestId('liste-teklif_analizi_evrak_tipleri')
    expect(within(l).getByRole('list', { name: 'Teklif analizi evrak tipleri kodları' })).toHaveTextContent('PO001')
    fireEvent.click(within(l).getByRole('button', { name: 'Tüm tipler' }))
    expect(within(l).getByTestId('liste-onay')).toHaveTextContent(/PO001\s*→\s*tüm tipler/)
    fireEvent.click(within(l).getByRole('button', { name: 'Kaydet' }))
    await waitFor(() => expect(yazimlar(s.calls)).toEqual([['PUT', '/api/settings/teklif_analizi_evrak_tipleri', { value: '[]' }]]))
  })

  it('nakliye kalemi kuralı: çipler salt okunur, Varsayılana dön yok, düzenleme Nakliye bölümüne bağlanır', async () => {
    sunucu()
    renderApp('/ayarlar/kurallar/tumu?konu=nakliye')
    const r = await satir('nakliye_kalem_kurali')
    expect(within(r).getByTestId('kural-deger')).toHaveTextContent('1 kural')
    expect(within(r).queryByRole('button', { name: 'Varsayılana dön' })).toBeNull()
    fireEvent.click(within(r).getByRole('button', { name: 'Aç' }))
    const l = screen.getByTestId('liste-nakliye_kalem_kurali')
    expect(l).toHaveTextContent('Malzeme kodu: *-HZM-403')
    expect(within(l).getByRole('link', { name: /önizlemeyle düzenle/ })).toHaveAttribute('href', '/ayarlar/kurallar/nakliye')
  })
})

describe('M38 Hesap kuralları — ?vurgu=', () => {
  it('?vurgu=onay_siniri satırı vurgular, 2 sn sonra parametre düşer', async () => {
    sunucu()
    renderApp('/ayarlar/kurallar/tumu?vurgu=onay_siniri')
    const o = await satir('onay_siniri')
    expect(o.className).toContain('dui-ayar-kural--vurgu')
    await waitFor(() => expect(konum()).toBe('/ayarlar/kurallar/tumu'), { timeout: 4000 })
    await waitFor(() => expect((screen.getByTestId('kural-onay_siniri')).className).not.toContain('dui-ayar-kural--vurgu'))
  })
})

describe('M38 Hesap kuralları — konu sayfaları (kayıt yaması)', () => {
  it('Süreç ve uyum bağlantısı /ayarlar/kurallar/ekip?vurgu=onay_siniri: Ekip konusu, onay sınırı satırı vurgulu', async () => {
    sunucu()
    renderApp('/ayarlar/kurallar/ekip?vurgu=onay_siniri')
    expect(await screen.findByRole('table', { name: 'Hesap kuralları · Ekip' })).toBeInTheDocument()
    expect((await satir('onay_siniri')).className).toContain('dui-ayar-kural--vurgu')
    expect(screen.queryByTestId('kural-analiz_gecikme_esik_gun')).toBeNull()
    expect(screen.queryByTestId('kural-konu-tumu')).toBeNull() // konu sayfasında süzgeç yok; menü gezdirir
    await waitFor(() => expect(konum()).toBe('/ayarlar/kurallar/ekip'), { timeout: 4000 })
  })

  it('her konu menüde ve kendi sayfasında', async () => {
    sunucu()
    renderApp('/ayarlar/kurallar/teslim')
    expect(await screen.findByRole('table', { name: 'Hesap kuralları · Teslim' })).toBeInTheDocument()
    const nav = screen.getByRole('navigation', { name: 'Ayarlar bölümleri' })
    for (const ad of ['Tümü', 'Teslim', 'Fiyat', 'Teklif', 'Risk', 'Ekip', 'Nakliye']) expect(within(nav).getByRole('link', { name: ad })).toBeInTheDocument()
  })
})
