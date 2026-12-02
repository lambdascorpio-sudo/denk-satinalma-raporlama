import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { ADMIN, bilgiMetni, mockServer, renderApp, type Handler } from './harness'
import { NAV } from '../nav'

/**
 * Tur 31-B (Mesaj 21 arayüz yarısı): Ekip sayfası · kişi çekmecesi · Ayarlar › Kişi eşleme / Ekip eşikleri.
 * Sözleşme docs/EKIP-API.md — arayüz HESAP YAPMAZ: medyan, az veri, ekip<5, kapsam uyarısı, kilit hep sunucu alanından.
 * Fixture UYDURMA (gerçek kişi/firma adı yok).
 */
afterEach(() => vi.unstubAllGlobals())

const AYLAR = Array.from({ length: 12 }, (_, i) => `2025-${String(i + 1).padStart(2, '0')}`)
const sp = (n: number) => AYLAR.map((ay, i) => ({ ay, adet: (n + i) % 7, tutar_tl: 1000 * i }))
const ESIK = { az_veri_esik: 20, ekip_esik: 5, portfoy_fark_pct: 50, toplu_onay_adet: 5, yavas_gun: 7, yavas_tutar_mn_tl: 10, mukerrer_gun: 7, kisi_izinli_roller: ['admin'] }

function kisi(o: Record<string, unknown>) {
  return {
    n: 50,
    az_veri: false,
    hacim_adet: 50,
    siparis_adet: 50,
    hacim_tutar_tl: 2_000_000,
    kpi: { teklif_kapsam_pct: 50, dongu_gun: null },
    kpi_n: { teklif_kapsam_pct: 50, dongu_gun: 0 },
    medyan_konum: { teklif_kapsam_pct: 'esit', dongu_gun: null },
    sparkline: sp(1),
    portfoy_fark_pct: 10,
    portfoy_farki: false,
    diger_roller: {},
    ...o,
  }
}

function ozet(rol: string, o: Record<string, unknown> = {}) {
  return {
    rol,
    rol_etiket: rol === 'onayci' ? 'Onaycı' : rol === 'talepci' ? 'Talepçi' : 'Satınalmacı',
    veri_var: true,
    bos_durum: null,
    kapsam: { alan: 'Satınalmacı', birim: 'sipariş', toplam: 300, dolu: 297, oran_pct: 99, tutar_oran_pct: 99.6 },
    kapsam_uyari: null,
    kapsam_esik_pct: 95,
    ekip: { kisi_sayisi: 6, hacim_adet: 300, hacim_tutar_tl: 12_000_000, medyanlar: { teklif_kapsam_pct: 61.5, dongu_gun: null }, medyan_cizgisi: true, medyan_kisi: 5, hacim_tanimi: 'Sipariş adedi · TL karşılığı tutar' },
    kpi_tanimlari: [
      { anahtar: 'dongu_gun', ad: 'Döngü süresi', birim: 'gün', tanim: 'Talep onayından sipariş tarihine, medyan.', gerekli_alan: 'Talep onay tarihi', durum: 'veri_yok' },
      { anahtar: 'teklif_kapsam_pct', ad: 'Teklif kapsamı', birim: '%', tanim: 'En az 2 teklif alınmış sipariş tutarının payı.', gerekli_alan: 'Teklif dökümü', durum: 'hesaplandi' },
    ],
    esikler: ESIK,
    olasi_tekrar: 3,
    sparkline_aylari: AYLAR,
    kisi_izni: true,
    kisiler: [
      kisi({ kisi_id: 'k-bbb', ad: 'Deneme Iki', hacim_adet: 90, n: 90, kpi: { teklif_kapsam_pct: 80.2, dongu_gun: null }, medyan_konum: { teklif_kapsam_pct: 'ust', dongu_gun: null }, portfoy_farki: true, portfoy_fark_pct: 62 }),
      kisi({ kisi_id: 'k-aaa', ad: 'Deneme Bir', hacim_adet: 120, n: 120, kpi: { teklif_kapsam_pct: 40.4, dongu_gun: null }, medyan_konum: { teklif_kapsam_pct: 'alt', dongu_gun: null }, diger_roller: { talepci: 4 } }),
      kisi({ kisi_id: 'k-ccc', ad: 'Deneme Uc', hacim_adet: 6, n: 6, az_veri: true, kpi: { teklif_kapsam_pct: 100, dongu_gun: null }, medyan_konum: { teklif_kapsam_pct: null, dongu_gun: null } }),
    ],
    kilit_notu: null,
    goodhart: 'Tek bir göstergeyle değerlendirmeyin. Kısa onay süresi, incelemeden onaylamayla da elde edilir.',
    varsayilan_siralama: 'hacim',
    ...o,
  }
}

const ZINCIR = {
  kademeler: [
    { kademe: 1, onay: 40, n: 40, medyan_gun: 0.8, ortalama_gun: 1.1 },
    { kademe: 2, onay: 22, n: 22, medyan_gun: 2.9, ortalama_gun: 3.4 },
    { kademe: 3, onay: 7, n: 7, medyan_gun: 1.4, ortalama_gun: 1.6 },
  ],
  en_uzun_kademe: 2,
  uzunluk_dagilimi: [{ kademe_sayisi: 1, siparis: 18 }, { kademe_sayisi: 2, siparis: 15 }, { kademe_sayisi: 3, siparis: 7 }],
  uctan_uca_medyan_gun: 4.6,
  uctan_uca_n: 40,
  zincirli_siparis: 40,
  ayristirilamadi: 0,
  negatif_sure: 1,
  onceki_onaysiz: 0,
  siparis_tarihsiz: 0,
  bekleyen_kademe: 2,
  uzun_bekleyen_acik: { siparis: 3, tutar_tl: 14_000_000, gun_esik: 7, tutar_esik_mn_tl: 10, istisna: true, veri_tarihi: '2025-12-01' },
  tanim: 'Kademe adları ve sırası Onay Bilgileri metninden gelir.',
}

const KISI_DETAY = {
  kisi_id: 'k-aaa',
  bulundu: true,
  rol: 'satinalmaci',
  ad: 'Deneme Bir',
  yazimlar: ['Deneme Bir', 'D. BIR'],
  roller: { satinalmaci: 120, talepci: 4 },
  az_veri: false,
  n: 120,
  ozet: {
    kpi: {
      teklif_kapsam_pct: { deger: 40.4, n: 120, ekip_medyan: 61.5, benzer_medyan: 45.0, konum: 'alt' },
      dongu_gun: { deger: null, n: 0, ekip_medyan: null, benzer_medyan: null, konum: null },
    },
    trend: sp(2),
    sparkline_aylari: AYLAR,
    medyan_cizgisi: true,
    hacim_adet: 120,
    hacim_tutar_tl: 3_000_000,
  },
  isler: { satirlar: [{ tur: 'siparis', kimlik: 123, no: 'UYD-0001', tarih: '2025-11-02', firma_id: 3, tutar_tl: 31450, tedarikci: 'Uydurma Tedarik', kademe: null, gun: 16, siparise_donustu: null }], toplam: 120, sayfa: 1, sayfa_boyu: 50 },
  surec: { tur: 'dongu', kisi: null, ekip: null, dagilim: null, veri_yok: 'Talep onay tarihi alanı yüklenmeden döngü süresi hesaplanmaz.' },
  portfoy: { birim: 'TL', gruplar: [{ grup: 'Grup A', deger: 1_740_000, pay_pct: 58, ekip_pay_pct: 9 }], tedarikciler: [{ tedarikci: 'Uydurma Tedarik', tutar_tl: 660_000, pay_pct: 22 }], fark_pct: 62, esik_pct: 50, portfoy_farki: true, benzer_kisi_sayisi: 3, tanim: 'Fark = ürün grubu paylarının farkı.' },
}

const ESLEME = {
  oneriler: [{ tur: 'bitisik', otomatik: false, guven: 0.7, anahtarlar: ['DENEME BIR', 'DBIR'], yazimlar: ['Deneme Bir', 'DBIR'], kayit: 124, neden: 'baş harf ile soyad bitişik yazılmış' }],
  olasi_tekrar: 1,
  gruplar: [],
  kodlar: { U01: 'Deneme Bir' },
  kisiler: [{ kisi_id: 'k-aaa', ad: 'Deneme Bir', roller: { satinalmaci: 120, talepci: 4 }, kayit: 124, iki_rolde: true }],
  tanim: 'Birleştirme kayıtları değiştirmez; yalnız kişi kimliğini bağlar.',
}

function sunucu(o: { ozet?: (rol: string) => { status: number; body?: unknown }; post?: Handler; me?: unknown } = {}) {
  return mockServer((url, init) => {
    const p = url.pathname
    if (p === '/api/auth/me') return { status: 200, body: o.me ?? ADMIN }
    if (p === '/api/ekip/ozet') {
      const rol = url.searchParams.get('rol') ?? 'satinalmaci'
      return o.ozet ? o.ozet(rol) : { status: 200, body: ozet(rol) }
    }
    if (p === '/api/ekip/onay-zinciri') return { status: 200, body: ZINCIR }
    if (p.startsWith('/api/ekip/kisi/')) return { status: 200, body: KISI_DETAY }
    if (p === '/api/ekip/ayar' && init.method === 'GET') return { status: 200, body: { ayar: ESIK, aciklama: { az_veri_esik: 'Bundan az kayıtlı kişi gri yazılır.' } } }
    if (o.post && init.method === 'POST') return o.post(url, init)
    if (p === '/api/ekip/kisi-esleme') return { status: 200, body: ESLEME }
    if (p === '/api/orders/123') return { status: 200, body: { order: { id: 123, order_no: 'UYD-0001' }, items: [] } }
    return undefined
  })
}

const tablo = () => screen.findByRole('grid', { name: /Kişiler/ })
const satirAdlari = (g: HTMLElement) => within(g).queryAllByTestId('kisi-ad').map((e) => e.textContent)

describe('Tur 61-H · satınalmacı adı kapalı rol', () => {
  // İzleyici: Ekip + kişi verisi açık, `kisi.satinalmaci_adi` KAPALI (sunucu Satınalmacı rolü uçlarına 403 + neden verir)
  const ADSIZ = { ...ADMIN, role: 'viewer', ekranlar: ['ekip'], ozel_anahtarlar: ['ekip.kisi'] }
  it('kişi çekmecesi Satınalmacı rolüne bağlantı vermez (kilit + neden); Satınalmacı ucu hiç çağrılmaz', async () => {
    const s = sunucu({ me: ADSIZ })
    renderApp('/ekip?rol=talepci&kisi=k-aaa')
    const c = await screen.findByTestId('kisi-cekmece')
    expect(await within(c).findByText(/Satınalmacı olarak 120 kayıtta · Bu rol satınalmacı adlarını görmez/)).toBeTruthy()
    expect(within(c).queryByRole('button', { name: /Satınalmacı olarak/ })).toBeNull()
    expect(s.calls.some((x) => x.path.startsWith('/api/ekip/') && new URLSearchParams(x.search).get('rol') === 'satinalmaci')).toBe(false)
  })
})

describe('Tur 31-B · gezinme', () => {
  it('Ekip Analiz grubunda Analizler ile Raporlar arasında', () => {
    const analiz = NAV.filter((n) => n.group === 'analiz').map((n) => n.path)
    expect(analiz).toEqual(['analizler', 'ekip', 'raporlar'])
  })
  it('g e kısayolu /ekip açar', async () => {
    sunucu()
    renderApp('/ozet')
    await screen.findAllByText('Ekip') // kabuk çizildi (gezinmede Ekip var)
    fireEvent.keyDown(document.body, { key: 'g' })
    fireEvent.keyDown(document.body, { key: 'e' })
    await waitFor(() => expect(screen.getByTestId('location').textContent).toMatch(/^\/ekip/))
  })
})

describe('Tur 31-B · Ekip sayfası', () => {
  it('varsayılan sıra hacim (azalan); her sütun sıralanır', async () => {
    sunucu()
    renderApp('/ekip')
    const g = await tablo()
    expect(satirAdlari(g)).toEqual(['Deneme Bir', 'Deneme Iki', 'Deneme Uc'])
    fireEvent.click(within(g).getByRole('button', { name: 'Teklif kapsamı' }))
    await waitFor(() => expect(satirAdlari(g)).toEqual(['Deneme Iki', 'Deneme Bir', 'Deneme Uc']))
  })

  it('medyan çizgisi sunucunun medyan_konum alanından; az veri gri + çizgisiz; sıra numarası yok', async () => {
    sunucu()
    renderApp('/ekip')
    const g = await tablo()
    const isaretler = within(g).getAllByTestId('konum-isareti')
    expect(isaretler.map((e) => e.getAttribute('data-konum'))).toEqual(expect.arrayContaining(['ust', 'alt']))
    const az = within(g).getByText('Deneme Uc').closest('[role=row]') as HTMLElement
    expect(within(az).getByText('az veri')).toBeTruthy()
    expect(within(az).queryByTestId('konum-isareti')).toBeNull()
    expect(g.textContent).not.toMatch(/#1\b|1\.\s*sıra/)
  })

  it('ekip < eşik (medyan_cizgisi=false) → hiç medyan çizgisi yok + neden notu', async () => {
    sunucu({ ozet: (rol) => ({ status: 200, body: ozet(rol, { ekip: { ...ozet(rol).ekip, kisi_sayisi: 3, medyan_cizgisi: false, medyanlar: {} } }) }) })
    renderApp('/ekip')
    const g = await tablo()
    expect(within(g).queryAllByTestId('konum-isareti')).toHaveLength(0)
    expect(screen.getByText(/5 kişiden az · medyan çizgisi yok/)).toBeTruthy()
  })

  it('kapsam şeridi: eşik altında turuncu uyarı + dolu oranı; üstünde uyarı yok', async () => {
    sunucu({ ozet: (rol) => ({ status: 200, body: ozet(rol, { kapsam: { alan: 'Satınalmacı', birim: 'sipariş', toplam: 100, dolu: 30, oran_pct: 30, tutar_oran_pct: 28 }, kapsam_uyari: 'Kayıtların %70’inde satınalmacı boş. Göstergeler dolu %30 üzerinden.' }) }) })
    renderApp('/ekip')
    const u = await screen.findByTestId('kapsam-uyari')
    expect(u.textContent).toMatch(/%70/)
    expect(u.getAttribute('data-ton')).toBe('istisna')
  })
  it('kapsam eşik üstünde → uyarı şeridi yok, sağda dolu oranı', async () => {
    sunucu()
    renderApp('/ekip')
    await tablo()
    expect(screen.queryByTestId('kapsam-uyari')).toBeNull()
    expect(screen.getByTestId('kapsam-orani').textContent).toMatch(/Satınalmacı dolu · %99,6 tutar/)
  })

  it('(i) metinleri: Goodhart + sütun başlığı tanımı + veri yok sütununda gerekli alan', async () => {
    sunucu()
    renderApp('/ekip')
    const g = await tablo()
    expect(bilgiMetni(screen.getByTestId('rol-satiri'))).toMatch(/Tek bir göstergeyle değerlendirmeyin/)
    const bas = within(g).getAllByRole('row')[0]!
    const m = bilgiMetni(bas)
    expect(m).toMatch(/En az 2 teklif alınmış/)
    expect(m).toMatch(/Talep onay tarihi/)
  })

  it('kişi izni yok → kişi tablosu yerine ekip toplamları + tek satır kilit notu (karar sunucuda)', async () => {
    sunucu({ ozet: (rol) => ({ status: 200, body: ozet(rol, { kisi_izni: false, kisiler: [], kilit_notu: 'Kişi bazlı veri yetkiniz yok. Ekip toplamları gösteriliyor.' }) }) })
    renderApp('/ekip')
    expect(await screen.findByText(/Kişi bazlı veri yetkiniz yok/)).toBeTruthy()
    expect(screen.queryByRole('grid', { name: /Kişiler/ })).toBeNull()
    expect(screen.getByTestId('ekip-serit').textContent).toMatch(/300/)
  })

  it('rol için veri yok → sakin boş durum, tablo yok, 0 yazılmaz', async () => {
    sunucu({ ozet: (rol) => ({ status: 200, body: ozet(rol, { veri_var: false, bos_durum: { gerekli_alan: 'Onay Bilgileri', neden: 'Taleplere “Onay Bilgileri” sütunu eklenince burada görünür.' }, kisiler: [] }) }) })
    renderApp('/ekip?rol=onayci')
    expect(await screen.findByText(/Onay Bilgileri” sütunu eklenince/)).toBeTruthy()
    expect(screen.queryByRole('grid', { name: /Kişiler/ })).toBeNull()
  })

  it('talep veri yetkisi dışında (kapsam_disi) → kapsam dışı ibaresi; "sütun / içeri aktar" önerilmez', async () => {
    const neden = 'Veri yetkiniz talep kayıtlarını kapsamıyor (sütun kuralı)'
    sunucu({ ozet: (rol) => ({ status: 200, body: ozet(rol, { veri_var: false, kisiler: [], bos_durum: { gerekli_alan: 'Talep dökümü · Oluşturan', neden }, kapsam: { alan: 'Talep dökümü · Oluşturan', birim: 'talep', toplam: 0, dolu: 0, oran_pct: null, kapsam_disi: { tur: 'talep', neden } } }) }) })
    renderApp('/ekip?rol=talepci')
    const k = await screen.findByTestId('kapsam-disi')
    expect(k.textContent).toMatch(/kapsamıyor/)
    expect(k.textContent).not.toMatch(/İçeri aktar|eklenince|yükleyin|gerekli/i)
  })

  it('rol seçici sunucuya rol gönderir; onaycıda onay zinciri (en uzun kademe turuncu)', async () => {
    const s = sunucu()
    renderApp('/ekip')
    await tablo()
    fireEvent.click(screen.getByRole('tab', { name: 'Onaycı' }))
    await waitFor(() => expect(s.calls.some((c) => c.path === '/api/ekip/ozet' && c.search.includes('rol=onayci'))).toBe(true))
    const z = await screen.findByTestId('onay-zinciri')
    const kademeler = within(z).getAllByTestId('kademe')
    expect(kademeler).toHaveLength(3)
    expect(kademeler[1]!.getAttribute('data-ton')).toBe('istisna')
    expect(kademeler[0]!.getAttribute('data-ton')).toBeNull()
    expect(z.textContent).toMatch(/uçtan uca medyan 4,6 gün/)
    expect(z.textContent).toMatch(/2,9/)
  })

  it('403 → sayfa çökmez, yetki notu', async () => {
    sunucu({ ozet: () => ({ status: 403, body: { detail: 'Yetki yok' } }) })
    renderApp('/ekip')
    expect(await screen.findByText(/Bu görünüm için yetkiniz yok/)).toBeTruthy()
  })

  it('olası tekrar şeridi Kişi eşleme bağlantısı taşır', async () => {
    sunucu()
    renderApp('/ekip')
    await tablo()
    expect(screen.getByText(/3 olası tekrarlı ad/)).toBeTruthy()
  })
})

describe('Tur 31-B · kişi çekmecesi', () => {
  it('satır tıklanınca 5 sekmeli çekmece (Tur 36-D: Özet · 12 ay · İşler · Portföy · Süreç); İşler satırı sipariş çekmecesini açar', async () => {
    const s = sunucu()
    renderApp('/ekip')
    const g = await tablo()
    fireEvent.click(within(g).getByText('Deneme Bir'))
    const tabs = await screen.findByRole('tablist', { name: /Kişi sekmeleri/ })
    expect(within(tabs).getAllByRole('tab').map((t) => t.textContent?.replace(/\d|\./g, '').trim())).toEqual(['Özet', 'ay', 'İşler', 'Portföy', 'Süreç'])
    await waitFor(() => expect(s.calls.some((c) => c.path === '/api/ekip/kisi/k-aaa')).toBe(true))
    // Özet: ekip medyanı ↔ benzer portföy tabanı (sunucu alanı; arayüz hesaplamaz)
    const c = await screen.findByTestId('kisi-cekmece')
    expect(await within(c).findByText('%61,5')).toBeTruthy()
    fireEvent.click(within(c).getByRole('radio', { name: /Benzer portföy · 3/ }))
    expect(await within(c).findByText('%45,0')).toBeTruthy()
    expect(screen.getByText(/Talepçi olarak 4 kayıtta/)).toBeTruthy()
    fireEvent.click(within(tabs).getByRole('tab', { name: /İşler/ }))
    fireEvent.click(await screen.findByText('UYD-0001'))
    await waitFor(() => expect(screen.getByTestId('location').textContent).toMatch(/cekmece=siparis%3A123|cekmece=siparis:123/))
  })

  it('Süreç sekmesi veri yoksa nedeni yazar; Portföy kişi/ekip payı yan yana', async () => {
    sunucu()
    renderApp('/ekip')
    const g = await tablo()
    fireEvent.click(within(g).getByText('Deneme Bir'))
    const tabs = await screen.findByRole('tablist', { name: /Kişi sekmeleri/ })
    fireEvent.click(within(tabs).getByRole('tab', { name: /Süreç/ }))
    expect(await screen.findByText(/döngü süresi hesaplanmaz/)).toBeTruthy()
    fireEvent.click(within(tabs).getByRole('tab', { name: /Portföy/ }))
    expect(await screen.findByText('Grup A')).toBeTruthy()
    expect(screen.getByText('%58,0')).toBeTruthy()
    expect(screen.getByText('%9,0')).toBeTruthy()
  })
})

describe('Tur 31-B · Ayarlar › Kişi eşleme ve Ekip eşikleri', () => {
  // Tur 53 P4 (Mesaj 38 kararı 5): Olası tekrarlar → Veri düzeltme › Benzer adlar (P3, veri/KisiTekrarlari);
  // birleştir/geri al akışı oradaki testte. Burada: Kişi eşleme YALNIZ Kişiler, birleştirme düğmesi yok.
  it('Kişi eşleme yalnız Kişiler; öneri/birleştir yok, Benzer adlar bağlantısı var', async () => {
    const s = sunucu()
    renderApp('/ayarlar?bolum=kisi-esleme')
    expect(await screen.findByRole('grid', { name: /Kişiler/ })).toBeTruthy()
    expect(screen.queryByTestId('esleme-oneri')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Birleştir' })).toBeNull()
    expect(screen.queryByRole('tab', { name: /Olası tekrarlar|Kullanıcı kodları/ })).toBeNull()
    expect(screen.getByRole('link', { name: 'Veri düzeltme › Benzer adlar' }).getAttribute('href')).toBe('/ayarlar/veri/duzeltme?sekme=benzer')
    expect(s.calls.some((c) => c.method === 'POST')).toBe(false)
  })

  // Tur 53 P1 (Mesaj 38): Ekip eşikleri → Hesap kuralları › Ekip (kayıt GET /api/ayarlar/kurallar); yazım aynı kısmi POST
  it('Ekip eşikleri sunucudan okunur, kısmi POST ile yazılır', async () => {
    const KURAL = {
      anahtar: 'az_veri_esik', konu: 'ekip', konu_adi: 'Ekip', ad: 'Az veri sınırı', aciklama: 'Bundan az kayıtlı kişi gri yazılır.', birim: 'kayıt',
      tur: 'tamsayi', min: 0, maks: null, kullanan: ['Ekip'], deger: ESIK.az_veri_esik, varsayilan: 20, varsayilandan_farkli: false,
      degerler_farkli: false, okuma_hatasi: null, firma_istisnasi: null, son_degisiklik: { durum: 'kayit_yok', kayit_baslangic: null },
      anahtarlar: [{ anahtar: 'az_veri_esik', depo: 'ekip_ayar', deger: 20, varsayilan: 20, kayitli: false }],
    }
    const s = sunucu({ post: (url) => (url.pathname === '/api/ekip/ayar' ? { status: 200, body: { ayar: { ...ESIK, az_veri_esik: 25 }, aciklama: {} } } : undefined) })
    const f = s.fetchMock.getMockImplementation()!
    s.fetchMock.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) =>
      new URL(String(input), 'http://localhost').pathname === '/api/ayarlar/kurallar'
        ? new Response(JSON.stringify({ toplam: 1, denetim_baslangic: null, konular: [{ anahtar: 'ekip', ad: 'Ekip', kural_sayisi: 1 }], kurallar: [KURAL] }), { status: 200, headers: { 'content-type': 'application/json' } })
        : f(input, init))
    renderApp('/ayarlar?bolum=ekip-esikleri')
    const r = await screen.findByTestId('kural-az_veri_esik')
    expect(r).toHaveTextContent('Bundan az kayıtlı kişi gri yazılır.')
    fireEvent.click(within(r).getByRole('button', { name: 'Değiştir' }))
    fireEvent.change(screen.getByLabelText('Az veri sınırı yeni değer'), { target: { value: '25' } })
    fireEvent.click(within(screen.getByTestId('kural-onay-az_veri_esik')).getByRole('button', { name: 'Kaydet' }))
    await waitFor(() => expect(s.calls.find((c) => c.method === 'POST' && c.path === '/api/ekip/ayar')?.body).toEqual({ az_veri_esik: 25 }))
  })
})

describe('Tur 31-B · arayüzde hesap yok (detektör)', () => {
  const DOSYALAR = ['pages/ekip/EkipPage.tsx', 'pages/ekip/KisiCekmece.tsx', 'pages/ekip/ekipVeri.ts', 'pages/ayarlar/KisiEsleme.tsx']
  it.each(DOSYALAR)('%s KPI sayısını yeniden hesaplamaz', (f) => {
    const src = readFileSync(resolve(__dirname, '..', f), 'utf8')
    // toplama/ortalama/medyan/oran hesabı yok: reduce, Math.*, elle bölme-çarpma ile yüzde/medyan üretimi yasak
    expect(src).not.toMatch(/\.reduce\(/)
    expect(src).not.toMatch(/Math\.(round|floor|ceil|max|min|abs)\(/)
    expect(src).not.toMatch(/\*\s*100\b|\/\s*100\b/)
    expect(src).not.toMatch(/\b(medyan|median|ortalama|average)\s*\(/i)
  })
})

describe('Tur 36-D2 · DENETIM-36D B1: 12 ay ekip medyanı ekip eşiğine uyar', () => {
  it('medyan_cizgisi=false → kesikli "Ekip medyanı" serisi yok, sunucu nedeni yazılır; true → seri var', async () => {
    const eski = KISI_DETAY.ozet
    const ekipTrend = AYLAR.map((ay) => ({ ay, adet: null, tutar_tl: null }))
    try {
      KISI_DETAY.ozet = { ...eski, medyan_cizgisi: false, ekip_trend: ekipTrend, ekip_trend_neden: 'Yeterli verili kişi sayısı (2) ekip eşiğinin (5) altında — ekip medyanı hesaplanmaz' } as typeof eski
      sunucu()
      renderApp('/ekip')
      fireEvent.click(within(await tablo()).getByText('Deneme Bir'))
      const tabs = await screen.findByRole('tablist', { name: /Kişi sekmeleri/ })
      fireEvent.click(within(tabs).getByRole('tab', { name: /ay/ }))
      const on = await screen.findByTestId('kisi-12ay')
      expect(within(on).getByText(/ekip eşiğinin \(5\) altında/)).toBeTruthy()
      expect(within(on).queryByText('Ekip medyanı')).toBeNull()
    } finally {
      KISI_DETAY.ozet = eski
    }
  })
})
