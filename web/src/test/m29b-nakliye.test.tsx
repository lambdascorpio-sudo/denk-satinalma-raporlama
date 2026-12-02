/** Mesaj 29 (m29b): sipariş çekmecesi Nakliye satırı · Analizler › Nakliye · Ayarlar › Nakliye ve ticari şartlar. */
import { describe, expect, it } from 'vitest'
import { fireEvent, render, screen, within } from '@testing-library/react'
import { SiparisNakliye, gunMetni, parseSiparisNakliye } from '../drawer/SiparisNakliye'
import { bagMetni, nakliyeCumlesi } from '../pages/NakliyePage'
import { degisimPct, parseNakliyeAnalizi, teklifOzeti } from '../pages/satinalma/nakliye'
import { kuralListesi } from '../pages/ayarlar/NakliyeAyar'
import { ADMIN, happyHandler, mockServer, renderApp, type Handler } from './harness'

const ok = (body: unknown) => ({ status: 200, body })
const noop = () => {}

const KESIN = {
  nakliye: {
    kural_tanimli: true, neden: null, durum: 'kesin',
    ayri_nakliye: { var: true, tutar_try: 4250, kalem: 1, kur_yok: 0, kaynak: [{ order_id: 7, order_no: 'S-7', bag: 'ayni_siparis', kalem: 1, tutar_try: 4250 }] },
    olasi: null, nakliye_mal_orani_pct: 1.4, siparis_yalniz_nakliye: false, bagli_mal_siparisi: null,
    teklif: { yukleme_tipi: 'nakliye_dahil', etiket: 'nakliye dahil', karisik: false, teklif: 3, teklif_no: 'RFQ-1' },
    celiski: true, pencere_gun: 7, kural: 'k', kesin_kurali: 'kesin kuralı', olasi_kurali: 'olası kuralı',
  },
}
const OLASI = {
  nakliye: {
    kural_tanimli: true, neden: null, durum: 'olasi', ayri_nakliye: { yok: 'dahil olabilir, bilinmiyor' },
    olasi: { var: true, tutar_try: 3900, kalem: 1, kur_yok: 0, nakliye_mal_orani_pct: 1.3, not: 'olası bağ toplamlara girmez',
             kaynak: [{ order_id: 9, order_no: 'S-9', bag: 'pencere', kalem: 1, tutar_try: 3900, gun_farki: 3 }] },
    nakliye_mal_orani_pct: null, siparis_yalniz_nakliye: false, bagli_mal_siparisi: null, teklif: null, celiski: false, pencere_gun: 7,
  },
}
const YOK = {
  nakliye: {
    kural_tanimli: true, neden: null, durum: 'yok', ayri_nakliye: { yok: 'dahil olabilir, bilinmiyor' }, olasi: null,
    nakliye_mal_orani_pct: null, siparis_yalniz_nakliye: false, bagli_mal_siparisi: null,
    teklif: { yukleme_tipi: null, etiket: null, karisik: false, teklif: 2, teklif_no: null }, celiski: false, pencere_gun: 7,
  },
}

describe('Sipariş çekmecesi › Nakliye', () => {
  it('parse: kesin + çelişki; olası ayrı (toplama girmez); alan yoksa null', () => {
    const k = parseSiparisNakliye(KESIN)
    expect(k?.durum).toBe('kesin')
    expect(k?.kesin?.tutar).toBe(4250)
    expect(k?.celiski).toBe(true)
    const o = parseSiparisNakliye(OLASI)
    expect(o?.kesin).toBeNull()
    expect(o?.olasi?.tutar).toBe(3900)
    expect(o?.olasi?.kaynak[0]?.gunFarki).toBe(3)
    expect(parseSiparisNakliye({ order: {} })).toBeNull()
    expect(gunMetni(3)).toBe('3 gün sonra')
    expect(gunMetni(-5)).toBe('5 gün önce')
    expect(gunMetni(0)).toBe('aynı gün')
  })

  it('kesin: "Ayrı nakliye ödendi", malın yüzdesi, teklifte Nakliye Dahil + "teklifle çelişiyor"', () => {
    const v = parseSiparisNakliye(KESIN)!
    render(<SiparisNakliye v={v} onOpen={noop} tedarikci="Uyd Ted" />)
    const s = screen.getByTestId('siparis-nakliye')
    expect(s).toHaveAttribute('data-celiski', 'evet')
    expect(screen.getByTestId('nakliye-cumle')).toHaveTextContent(/Ayrı nakliye ödendi: 4\.250 TL · malın %1,4’si kesin/)
    expect(within(s).getByText('teklifle çelişiyor')).toBeInTheDocument()
    expect(within(s).getByText('Nakliye dahil')).toBeInTheDocument()
    expect(s).not.toHaveTextContent(/dahil olabilir/)
  })

  it('olası: "ödenmiş olabilir" + olası etiketi + toplamlara girmez; bağla/reddet düğmesi YOK', () => {
    render(<SiparisNakliye v={parseSiparisNakliye(OLASI)!} onOpen={noop} tedarikci="Uyd Ted" />)
    expect(screen.getByTestId('nakliye-cumle')).toHaveTextContent(/Ayrı nakliye ödenmiş olabilir: 3\.900 TL · malın %1,3’si olası/)
    expect(screen.getByTestId('nakliye-olasi')).toHaveTextContent(/S-9 · aynı tedarikçi · 3 gün sonra · kural ± 7 gün · toplamlara girmez/)
    expect(screen.queryByRole('button', { name: /bağla|reddet|değil/i })).toBeNull()
  })

  it('yok: "dahil olabilir, bilinmiyor"; teklifte Yükleme Tipi yok → veri yok (gizlenmez); teslim şekli veri yok', () => {
    render(<SiparisNakliye v={parseSiparisNakliye(YOK)!} onOpen={noop} tedarikci="Uyd Ted" />)
    expect(screen.getByTestId('nakliye-cumle')).toHaveTextContent('Ayrı nakliye kalemi yok · dahil olabilir, bilinmiyor')
    expect(screen.getByText(/Yükleme Tipi okunamıyor/)).toBeInTheDocument()
    expect(screen.getByTestId('siparis-nakliye')).toHaveTextContent(/Uyd Ted’nin ± 7 gün siparişleri · 0 nakliye kalemi/)
    expect(screen.getAllByText('veri yok').length).toBeGreaterThanOrEqual(1)
  })

  it('kural yok: neden yazılır, sayı yok', () => {
    const v = parseSiparisNakliye({ nakliye: { kural_tanimli: false, neden: 'nakliye kalemi tanımı yok', durum: 'yok', ayri_nakliye: { yok: 'x' }, teklif: null } })!
    render(<SiparisNakliye v={v} onOpen={noop} tedarikci={null} />)
    expect(screen.getByTestId('siparis-nakliye')).toHaveAttribute('data-durum', 'kural-yok')
    expect(screen.getByText('nakliye kalemi tanımı yok')).toBeInTheDocument()
  })
})

const ANALIZ = {
  kural_tanimli: true, neden: null, veri_yok: false, kural: 'analiz kuralı', baglanti_kurali: 'bağ kuralı', pencere_gun: 7,
  toplam: { nakliye_try: 7010000, mal_try: 404000000, harcama_payi_pct: 1.7, siparis_nakliyeli: 1380, siparis_karma: 756, siparis_yalniz_nakliye: 624, kur_yok: 0 },
  baglanti: {
    kesin: { siparis: 756, nakliye_try: 3920000, kur_yok: 0 },
    olasi: { siparis: 401, nakliye_try: 1740000, kur_yok: 0 },
    baglanamayan: { siparis: 223, nakliye_try: 1350000, kur_yok: 0 },
  },
  ayri_odenen: { nakliyeli: { tedarikci: 38, mal_try: 211300000, pay_pct: 67 }, nakliyesiz: { tedarikci: 175, mal_try: 104600000, pay_pct: 33, not: 'dahil olabilir, bilinmiyor' }, kural: 'pay kuralı' },
  tedarikci: [
    { supplier_id: 1, tedarikci: 'Uyd Çelik', nakliye_try: 1210000, nakliye_kesin_try: 1210000, nakliye_olasi_try: null, nakliye_baglanamayan_try: null, mal_try: 41300000, oran_pct: 2.93, nakliye_kalem: 142, siparis_kesin: 142, siparis_olasi: 0, siparis_baglanamayan: 0, teklif_yukleme: { nakliye_haric: 3 } },
    { supplier_id: 2, tedarikci: 'Uyd Oluklu', nakliye_try: 330000, nakliye_kesin_try: 200000, nakliye_olasi_try: 130000, nakliye_baglanamayan_try: null, mal_try: 7900000, oran_pct: 2.53, nakliye_kalem: 47, siparis_kesin: 31, siparis_olasi: 16, siparis_baglanamayan: 0, teklif_yukleme: null },
  ],
  tedarikci_sayisi: 38,
  // m29c: tek tanım — satırlar + diğer = Toplam (kesin 1,21 + 0,20 + 2,51 = 3,92 Mn · mal 41,3 + 7,9 + 162,1 = 211,3 Mn)
  malin_yuzdesi: { tedarikci: 38, nakliye_try: 3920000, mal_try: 211300000, oran_pct: 1.86, olasi_try: 1740000, baglanamayan_try: 1350000, kur_yok: 0, kural: 'malın yüzdesi kuralı' },
  tedarikci_diger: { tedarikci: 36, nakliye_try: 2510000, mal_try: 162100000, oran_pct: 1.55, olasi_try: 1610000, baglanamayan_try: 1350000, kur_yok: 0, kural: 'malın yüzdesi kuralı' },
  ayri_nakliyesiz_tedarikci: { sayi: 175, ilk: [{ supplier_id: 9, tedarikci: 'Uyd Kağıt', nakliye_try: null, mal_try: 25600000, oran_pct: null, nakliye_kalem: 0, teklif_yukleme: { nakliye_dahil: 7 } }], not: 'dahil olabilir, bilinmiyor' },
  firma: [{ company_id: 1, firma: 'Uyd A', nakliye_try: 3430000, nakliye_kalem: 10 }],
  kategori: [{ kategori: 'Kağıt', nakliye_try: 2380000, nakliye_kalem: 5 }],
  egilim: [{ ay: '2024-01', nakliye_try: 500000 }, { ay: '2024-02', nakliye_try: 600000 }],
  teklif_yukleme: { teklif: 17042, bilinen: 17042, veri_yok: false, kural: 't', dagilim: [{ yukleme_tipi: 'nakliye_dahil', etiket: 'nakliye dahil', teklif: 15114, pay_pct: 88.7 }, { yukleme_tipi: 'kargo', etiket: 'kargo', teklif: 25, pay_pct: 0.1 }] },
  basis: { kalem: 30000, nakliye_kalem: 1400, kur_yok: 0, siparis: 4618, tedarikci: 214 },
}

const analizHandler = (nak: unknown, once: unknown = null): Handler => (url) => {
  if (url.pathname === '/api/analytics/nakliye') {
    if (url.searchParams.get('year') === '2023') return ok(once)
    return ok(nak)
  }
  return happyHandler(url, {})
}

describe('Analizler › Nakliye', () => {
  it('parse + cümle: olası toplama girmez, malın yüzdesi kesin bağdan; önceki yıl değişimi', () => {
    const a = parseNakliyeAnalizi(ANALIZ)!
    expect(a.baglanti?.olasi.siparis).toBe(401)
    expect(bagMetni(a.tedarikci[1]!, 7)).toBe('31 karışık · 16 olası')
    expect(bagMetni(a.tedarikci[0]!, 7)).toBe('karışık')
    expect(teklifOzeti({ nakliye_dahil: 7, bilinmiyor: 2 })).toBe('Nakliye dahil · 7 / 7')
    expect(teklifOzeti({ bilinmiyor: 2 })).toBeNull()
    expect(degisimPct(7010000, 5910000)).toBeCloseTo(18.61, 1)
    expect(degisimPct(1, null)).toBeNull()
    const metin = nakliyeCumlesi(a, 2024, 5910000).map((p) => (typeof p === 'string' ? p : p.text)).join('')
    expect(metin).toContain('2024’te nakliye kalemlerine 7,0 Mn TL ödedik, harcamanın %1,7’si, 2023’ten %18,6 fazla')
    expect(metin).toContain('ayrı ödediğimiz 38 tedarikçide kesin bağlı nakliye, malın %1,9’si')
    expect(metin).toContain('175 tedarikçide ayrı kalem yok: nakliye dahil olabilir, bilinmiyor.')
  })

  it('ekran: sekme, şerit, tedarikçi tablosu, ayrı kalem yok listesi, teklif yükleme tipi', async () => {
    mockServer(analizHandler(ANALIZ))
    renderApp('/analizler/nakliye')
    expect(await screen.findByRole('link', { name: 'Nakliye' })).toBeInTheDocument()
    const t = await screen.findByRole('region', { name: 'Tedarikçi başına nakliye' })
    expect(within(t).getByText('31 karışık · 16 olası')).toBeInTheDocument()
    expect(within(t).getByText('Diğer 36 tedarikçi')).toBeInTheDocument()
    expect(within(t).getByText('Bağlanamayan · yalnız nakliye siparişleri')).toBeInTheDocument()
    expect(screen.getByText('Nakliye dahil · 7 / 7')).toBeInTheDocument()
    expect(screen.getByText('Nakliye dahil')).toBeInTheDocument()
    // Tur 63-C: dayanak görünür satırda değil, (i) ipucunda — görünen yalnız kısa etiket; metin ipucunda aranır
    expect(screen.queryByText(/tedarikçi kaydından/)).toBeNull()
    expect(screen.getByText('Dayanak')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Dayanak: açıklama' }))
    const ip = await screen.findByTestId('nakliye-dayanak')
    expect(ip).toHaveTextContent(/1\.380 nakliyeli sipariş · 4\.618 sipariş · 214 tedarikçi kaydından/)
    expect(ip).toHaveTextContent(/veri yok: Teslim Şekli/)
    expect(within(ip).getByRole('link', { name: 'Kural · Ayarlar' })).toBeInTheDocument()
  })

  it('kural yok: neden + Ayarlar bağlantısı, sayı çizilmez (0 değil)', async () => {
    mockServer(analizHandler({ kural_tanimli: false, neden: 'nakliye kalemi tanımı yok — Ayarlar', veri_yok: true, toplam: null, tedarikci: [], firma: [], kategori: [], egilim: [], basis: {} }))
    renderApp('/analizler/nakliye')
    expect(await screen.findByText('Nakliye kalemi tanımı yok')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Dayanak: açıklama' })).toBeNull()
    expect(screen.queryByText(/0 TRY/)).toBeNull()
  })

  it('teklifte yükleme tipi hiç yok: veri yok kartı, gizlenmez', async () => {
    mockServer(analizHandler({ ...ANALIZ, teklif_yukleme: { teklif: 5, bilinen: 0, veri_yok: true, kural: 't', dagilim: [{ yukleme_tipi: 'bilinmiyor', etiket: 'bilinmiyor', teklif: 5, pay_pct: null }] } }))
    renderApp('/analizler/nakliye')
    expect(await screen.findByText('Tekliflerde Yükleme Tipi yok')).toBeInTheDocument()
  })

  it('teklifler sütun kuralıyla kapsam dışı: "veri yetkinizin dışında", 0 teklif denmez', async () => {
    mockServer(analizHandler({ ...ANALIZ, teklif_yukleme: { teklif: null, bilinen: null, veri_yok: true, dagilim: [], kapsam_disi: { tur: 'teklif', neden: 'x' } } }))
    renderApp('/analizler/nakliye')
    expect(await screen.findByText('Teklifler veri yetkinizin dışında')).toBeInTheDocument()
    expect(screen.queryByText(/tüm teklifler · 0/)).toBeNull()
  })
})

const nk = (anahtar: string, konu: string, ad: string, tur: string, deger: unknown, varsayilan: unknown) => ({
  anahtar, konu, konu_adi: konu, ad, aciklama: null, birim: tur === 'tamsayi' ? 'gün' : null, tur, min: 0, maks: null, kullanan: ['Analizler › Nakliye'],
  deger, varsayilan, varsayilandan_farkli: false, degerler_farkli: false, okuma_hatasi: null, firma_istisnasi: null,
  son_degisiklik: { durum: 'kayit_yok', kayit_baslangic: null }, anahtarlar: [{ anahtar, depo: 'settings', deger, varsayilan, kayitli: false }],
})
const NAKLIYE_KURALLARI = {
  toplam: 3, denetim_baslangic: null,
  konular: [{ anahtar: 'teslim', ad: 'Teslim', kural_sayisi: 1 }, { anahtar: 'nakliye', ad: 'Nakliye', kural_sayisi: 2 }],
  kurallar: [
    nk('analiz_gecikme_esik_gun', 'teslim', 'Gecikme sınırı', 'tamsayi', 90, 90),
    nk('nakliye_pencere_gun', 'nakliye', 'Ayrı nakliye penceresi', 'tamsayi', 15, 15),
    nk('nakliye_kalem_kurali', 'nakliye', 'Nakliye kalemi kuralı', 'kural_listesi', [], []),
  ],
}

describe('Ayarlar › Hesap kuralları › Nakliye (Mesaj 29 düzenleyici + Mesaj 38 kural satırları)', () => {
  it('kuralListesi geçersizi atar', () => {
    expect(kuralListesi([{ tur: 'kod', deger: '*-HZM-403' }, { tur: 'x', deger: 'a' }, null])).toEqual([{ tur: 'kod', deger: '*-HZM-403' }])
  })

  it('öneri ekle → canlı önizleme POST taslakla; kaydetmeden PUT yok; BT listesi 8 satır', async () => {
    const srv = mockServer((url, init) => {
      if (url.pathname === '/api/auth/me') return ok(ADMIN)
      if (url.pathname === '/api/settings/nakliye/oneri')
        return ok({
          oneriler: [{ tur: 'kod', deger: '*-HZM-403', kalem: 1341 }], mevcut: [], hata: null, incelenen_kalem: 1400, pencere_gun: 15,
          bt: { sutunlar: Array.from({ length: 8 }, (_, i) => ({ dokum: i < 4 ? 'Teklif' : 'Sipariş', sutun: `S${i}`, acar: 'a', bugun: i === 1 ? 'kismi' : 'yok', dolu: i === 1 ? 34 : null, toplam: i === 1 ? 100 : null })), zaten_var: 'Yükleme Tipi' },
        })
      if (url.pathname === '/api/settings/nakliye/onizle' && init.method === 'POST')
        return ok({ kurallar: [{ tur: 'kod', deger: '*-HZM-403', kalem: 1341, siparis: 1300, tutar_try: 6840000 }], toplam: { kalem: 1341, siparis: 1300, tutar_try: 6840000 }, ornek: [{ kod: '120-HZM-403', ad: 'Uyd Nakliye', kalem: 1341, supheli: false }, { kod: 'X-1', ad: 'Uyd Vida', kalem: 2, supheli: true }], baglanti: { kesin: { siparis: 756, nakliye_try: 3920000 }, olasi: { siparis: 401, nakliye_try: 1740000 }, baglanamayan: { siparis: 223, nakliye_try: 1350000 } }, pencere_gun: 15 })
      if (url.pathname === '/api/settings/') return ok({})
      if (url.pathname === '/api/ayarlar/kurallar') return ok(NAKLIYE_KURALLARI)
      if (url.pathname === '/api/auth/users' || url.pathname === '/api/settings/backups') return ok([])
      return undefined
    })
    renderApp('/ayarlar?bolum=nakliye')
    const ekle = await screen.findByRole('button', { name: 'Ekle' })
    ekle.click()
    expect(await screen.findByText('nakliye olmayabilir')).toBeInTheDocument()
    expect(screen.getByText('kaydedilmedi · önizleme')).toBeInTheDocument()
    const post = srv.calls.find((c) => c.path === '/api/settings/nakliye/onizle')
    expect(post?.body).toEqual({ kurallar: [{ tur: 'kod', deger: '*-HZM-403' }] })
    expect(srv.calls.some((c) => c.method === 'PUT')).toBe(false)
    expect(within(screen.getByTestId('nakliye-bt')).getAllByRole('row')).toHaveLength(9)
    expect(screen.getByText('kısmi · 34 / 100')).toBeInTheDocument()
    expect(screen.getByText(/olası · toplama girmez/)).toBeInTheDocument()
    // Tur 53 P1 (Mesaj 38): tepede yalnız Nakliye konusunun kural satırları (Hesap kuralları düzeni); pencere eski
    // EsikSatiri tablosunda değil kural satırında; BT listesi kural değil, bilgi bloğunda; çerçeve altında ikinci başlık yok
    expect(await screen.findByTestId('kural-nakliye_pencere_gun')).toHaveTextContent('15 gün')
    expect(screen.getByTestId('kural-nakliye_kalem_kurali')).toHaveTextContent('tanım yok')
    expect(screen.queryByTestId('kural-analiz_gecikme_esik_gun')).toBeNull()
    expect(screen.queryByRole('table', { name: 'Bağlama penceresi' })).toBeNull()
    expect(within(screen.getByTestId('nakliye-bt-bilgi')).getByTestId('nakliye-bt')).toBeInTheDocument()
    expect(screen.getByTestId('nakliye-bt-bilgi')).toHaveTextContent('kural değil')
    expect(screen.queryByRole('heading', { name: 'Nakliye ve ticari şartlar' })).toBeNull()
  })
})
