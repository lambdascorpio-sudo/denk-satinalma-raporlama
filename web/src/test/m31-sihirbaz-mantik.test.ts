// Tur 41 — Mesaj 31 rapor sihirbazı: saf mantık (dönemler, karşılaştırma, cümle, Atla, gelişmiş ayar, yasak kelime).
// Uydurma fixture; tarih sabit (2026-07-31) — "bugün"e bağlı test yok.
import { describe, expect, it } from 'vitest'
import {
  ADIMLAR,
  atlaVarsayilani,
  cumleMetni,
  cumleParcalari,
  donemKodu,
  gecenYilAyni,
  gelismisAyarlar,
  genisDonem,
  gorunumu,
  hazirDonemler,
  karsKipi,
  karsKur,
  oncekiDonem,
  tarifMetni,
  yasakBul,
  sadeHata,
  SADE_GENEL_HATA,
} from '../pages/raporlar/sihirbaz'
import { BOS_TANIM, MIKTAR_NEDEN_METNI, fmtOlcu, katalogOku, miktarNedenMetni, sonucOku, tanimJson, tanimOku, type Tanim } from '../pages/raporlar/veri'

const BUGUN = new Date(2026, 6, 31)
const K = katalogOku({
  tabanlar: [
    { key: 'kalem', title: 'Kalem', kilitli: null },
    { key: 'tedarikci', title: 'Tedarikçi', kilitli: null },
    { key: 'talep', title: 'Talep kalemi', kilitli: null },
  ],
  boyutlar: [
    { dim: 'firma', title: 'Firma', source: 'standart' },
    { dim: 'ay', title: 'Ay', source: 'standart' },
  ],
  olculer: [
    { key: 'harcama', title: 'Harcama (TRY, kur çevrimli)', kilitli: null, bicim: 'para', additive: true },
    { key: 'otif', title: 'Tam teslim %', kilitli: null, bicim: 'yuzde', additive: false },
  ],
  teklif: null,
  talep: { boyutlar: [{ dim: 'durum', title: 'Durum' }], olculer: [{ key: 'talep_kalem_sayisi', title: 'Talep kalemi', kilitli: null }] },
})!

describe('sihirbaz: adımlar ve dönemler', () => {
  it('6 adım; Daralt ayrı adım değil (KAPI: adım 3 içinde)', () => {
    expect(ADIMLAR.map((a) => a.soru)).toEqual([
      'Ne öğrenmek istiyorsun?',
      'Neyin raporu?',
      'Hangi dönem?',
      'Ne görmek istiyorsun?',
      'Nasıl gösterelim?',
      'Önizleme ve kaydet',
    ])
  })
  it('hazır dönemler bugüne göre, iki uç dahil', () => {
    const d = Object.fromEntries(hazirDonemler(BUGUN).map((x) => [x.kod, x.aralik]))
    expect(d.bu_ay).toEqual({ bas: '2026-07-01', bit: '2026-07-31' })
    expect(d.gecen_ay).toEqual({ bas: '2026-06-01', bit: '2026-06-30' })
    expect(d.bu_ceyrek).toEqual({ bas: '2026-07-01', bit: '2026-07-31' })
    expect(d.ytd).toEqual({ bas: '2026-01-01', bit: '2026-07-31' })
    expect(d.gecen_yil).toEqual({ bas: '2025-01-01', bit: '2025-12-31' })
    expect(d.son12).toEqual({ bas: '2025-08-01', bit: '2026-07-31' })
    expect(d.tum).toBeNull()
    expect(donemKodu({ bas: '2026-01-01', bit: '2026-07-31' }, BUGUN)).toBe('ytd')
    expect(donemKodu({ bas: '2026-01-02', bit: '2026-07-31' }, BUGUN)).toBe('ozel')
    expect(donemKodu(null, BUGUN)).toBe('tum')
  })
  it('önceki dönem: ay hizalı aralıkta aynı ay sayısı geriye; değilse aynı gün sayısı', () => {
    expect(oncekiDonem({ bas: '2026-01-01', bit: '2026-07-31' })).toEqual({ bas: '2025-06-01', bit: '2025-12-31' })
    expect(oncekiDonem({ bas: '2026-03-10', bit: '2026-03-19' })).toEqual({ bas: '2026-02-28', bit: '2026-03-09' })
    expect(gecenYilAyni({ bas: '2024-02-29', bit: '2024-03-31' })).toEqual({ bas: '2023-02-28', bit: '2023-03-31' })
  })
  it('karşılaştırma: Önceki = c1, Bu = c2; kip geri okunur', () => {
    const bu = { bas: '2026-01-01', bit: '2026-07-31' }
    const k = karsKur('gecen_yil', bu)
    expect(k).toEqual({ c1: { bas: '2025-01-01', bit: '2025-07-31' }, c2: bu })
    expect(karsKipi({ ...BOS_TANIM, donem: bu, karsilastirma: k })).toBe('gecen_yil')
    expect(karsKipi({ ...BOS_TANIM, donem: bu, karsilastirma: karsKur('onceki', bu) })).toBe('onceki')
    expect(karsKipi({ ...BOS_TANIM, donem: bu, karsilastirma: { c1: { bas: '2020-01-01', bit: '2020-02-01' }, c2: bu } })).toBe('aralik')
    expect(karsKipi(BOS_TANIM)).toBeNull()
  })
  it('dönemi genişlet: bir üst hazır dönem', () => {
    expect(genisDonem('bu_ay')).toBe('bu_ceyrek')
    expect(genisDonem('son12')).toBe('tum')
    expect(genisDonem('tum')).toBeNull()
  })
})

describe('sihirbaz: raporun cümlesi (imza an)', () => {
  const t: Tanim = {
    ...BOS_TANIM,
    taban: 'tedarikci',
    olculer: ['harcama', 'otif'],
    donem: { bas: '2026-01-01', bit: '2026-07-31' },
    karsilastirma: karsKur('gecen_yil', { bas: '2026-01-01', bit: '2026-07-31' }),
  }
  it('her cevap tıklanabilir parça ekler; parça adımını bilir', () => {
    const p = cumleParcalari(t, K, new Set([2, 3, 4]), null)
    expect(cumleMetni(p)).toBe('Tedarikçilere göre · harcama ve tam teslim · 01.01.2026–31.07.2026 · geçen yılın aynı dönemiyle karşılaştırmalı')
    expect(p.map((x) => x.adim)).toEqual([2, 4, 3, 3])
  })
  it('cevaplanmayan adım cümleye girmez', () => {
    expect(cumleMetni(cumleParcalari(t, K, new Set([2]), null))).toBe('Tedarikçilere göre')
    expect(cumleParcalari(t, K, new Set(), null)).toEqual([])
  })
  it('dönem yoksa yıl süzgeci ya da tüm dönem yazılır (gizli varsayılan yok)', () => {
    const u = { ...t, donem: null, karsilastirma: null }
    expect(cumleMetni(cumleParcalari(u, K, new Set([3]), 2026))).toBe('2026 yılı')
    expect(cumleMetni(cumleParcalari(u, K, new Set([3]), null))).toBe('tüm dönem')
  })
  it('tarif satırı (hazır soru, karar 2)', () => {
    expect(tarifMetni({ ...BOS_TANIM, taban: 'tedarikci', gruplar: ['ay'], olculer: ['harcama'] }, K)).toBe('Tedarikçiler · aya göre · harcama')
  })
})

describe('sihirbaz: Atla varsayılanı cümleyle (karar 7)', () => {
  it('cevaplanmamış adımda varsayılanı uygular ve söyler', () => {
    const a3 = atlaVarsayilani(3, BOS_TANIM, K, BUGUN, false)
    expect(a3.cumle).toBe('Yılbaşından bugüne · karşılaştırma yok')
    expect(a3.uygula(BOS_TANIM).donem).toEqual({ bas: '2026-01-01', bit: '2026-07-31' })
    const a2 = atlaVarsayilani(2, BOS_TANIM, K, BUGUN, false)
    expect(a2.cumle).toBe('Sipariş satırları')
    expect(a2.uygula(BOS_TANIM).taban).toBe('kalem')
    expect(atlaVarsayilani(5, BOS_TANIM, K, BUGUN, false).cumle).toBe('ayırım yok · harcamaya göre · liste')
  })
  it('cevaplanmış adımda seçimi değiştirmez', () => {
    const t = { ...BOS_TANIM, taban: 'tedarikci' as const }
    const a = atlaVarsayilani(2, t, K, BUGUN, true)
    expect(a.uygula(t)).toBe(t)
    expect(a.cumle).toBe('Tedarikçiler')
  })
})

describe('sihirbaz: eski rapor ve gelişmiş ayar (karar 10)', () => {
  it('çapraz tablo + karşılaştırma birlikte ve satır sınırı gelişmiş ayardır; sihirbaz onları düşürmez', () => {
    const ham = {
      taban: 'tedarikci',
      gruplar: [],
      olculer: ['harcama'],
      siralama: { alan: 'olcu:harcama', yon: 'azalan' },
      pivot: { satir: 'tedarikci', sutun: 'ay', deger: 'harcama' },
      karsilastirma: { c1: { bas: '2025-01-01', bit: '2025-07-31' }, c2: { bas: '2026-01-01', bit: '2026-07-31' } },
      limit: 200,
    }
    const t = tanimOku(ham)!
    expect(t.limit).toBe(200)
    expect(gelismisAyarlar(t, K)).toEqual(['Çapraz tablo ve karşılaştırma birlikte', 'Satır sınırı 200'])
    // tanım geri yazılırken satır sınırı korunur (eskiden düşüyordu)
    expect(JSON.parse(tanimJson(t, { firma: null, yil: null, f: [] })).limit).toBe(200)
    expect(gorunumu(t)).toBe('capraz')
    expect(gelismisAyarlar(BOS_TANIM, K)).toEqual([])
  })
  it('eski kayıt (limit yok) aynen okunur ve aynen yazılır — geriye uyumlu', () => {
    const eski = { taban: 'firma', gruplar: ['ay'], olculer: ['harcama'], siralama: { alan: 'olcu:harcama', yon: 'azalan' }, pivot: null, karsilastirma: null, suzgec: { firma: null, yil: 2025, f: [] } }
    const t = tanimOku(eski)!
    expect(JSON.parse(tanimJson(t, { firma: null, yil: 2025, f: [] }))).toEqual({
      taban: 'firma',
      gruplar: ['ay'],
      olculer: ['harcama'],
      siralama: { alan: 'olcu:harcama', yon: 'azalan' },
      suzgec: { firma: null, yil: 2025, f: [] },
    })
  })
})

describe('sihirbaz: yasak kelime tarayıcısı', () => {
  it('teknik adları yakalar, sade kelimeyi geçirir', () => {
    expect(yasakBul('Taban seç · Pivot · Ç1 ile Ç2 · alan süzgeci · ölçü dayanağı')).toEqual(['taban', 'ölçü', 'pivot', 'Ç1', 'Ç2', 'alan süzgeci'])
    // Tur 43: "ölçü birimi" günlük Türkçe (birim) — serbest; teknik "ölçü" yakalanmaya devam eder
    expect(yasakBul('Ölçü birimi bilinmeyen kalem var · birden çok ölçü birimi')).toEqual([])
    expect(yasakBul('ölçü birimi var ama bu ölçü seçili')).toEqual(['ölçü'])
    expect(yasakBul('Neyin raporu? Çapraz tablo · Önceki dönem · Bu dönem · sayıların dayanağı')).toEqual([])
  })
})

describe('birimli sayılar (miktar, ortalama birim fiyat) — KAPI notu', () => {
  it('miktar yuvarlanmaz ve birimiyle; birim fiyat "para birimi / birim"; birim yoksa uydurulmaz; veri yoksa neden', () => {
    expect(fmtOlcu(2.5, 'miktar', { birim: 'kg', pb: null, neden: null })).toBe('2,5 kg')
    expect(fmtOlcu(1234.125, 'miktar', { birim: 'ad', pb: null, neden: null })).toBe('1.234,125 ad')
    expect(fmtOlcu(4, 'birim_fiyat', { birim: 'kg', pb: 'EUR', neden: null })).toBe('4,00 EUR / kg')
    expect(fmtOlcu(4, 'birim_fiyat', { birim: 'kg', pb: 'TL', neden: null })).toBe('4,00 TL / kg')
    expect(fmtOlcu(2.5, 'miktar', null)).toBe('2,5 (birim yok)')
    expect(fmtOlcu(null, 'miktar', { birim: null, pb: null, neden: 'birden çok birim — toplanmaz' })).toBe('veri yok · birden çok birim — toplanmaz')
  })
  it('sonuç satırı ve Toplam sunucunun olcu_birimleri alanını taşır; neden ANAHTARI Türkçe metne çevrilir', () => {
    // gerçek sunucu anahtarları (rapor_motoru._olcu_birimleri_ekle) — ham anahtar ekrana çıkmaz
    const s = sonucOku({
      satirlar: [{ tur: 'satir', etiket: 'U1', hucreler: {}, degerler: { miktar: 2.5 }, olcu_birimleri: { miktar: { birim: 'kg' } } }],
      toplam: {
        degerler: { miktar: null, ort_birim_fiyat: null },
        olcu_birimleri: { miktar: { neden: 'birim_karisik' }, ort_birim_fiyat: { neden: 'para_birimi_karisik' } },
      },
    })
    expect(s?.satirlar[0]?.birimler.miktar).toEqual({ birim: 'kg', pb: null, neden: null, kod: null })   // T63-E: neden kodu da taşınır
    expect(s?.toplam.birimler.miktar?.neden).toBe('birden çok birim — toplanmaz')
    const metin = fmtOlcu(null, 'miktar', s?.toplam.birimler.miktar)
    expect(metin).toBe('veri yok · birden çok birim — toplanmaz')
    expect(fmtOlcu(null, 'birim_fiyat', s?.toplam.birimler.ort_birim_fiyat)).toBe('veri yok · birden çok para birimi — fiyat ortalanmaz (kur çevrilmez)')
    expect(metin).not.toMatch(/[a-z]_[a-z]/)
  })
  it('bilinmeyen neden anahtarı "veri yok" — ham anahtar ASLA görünmez', () => {
    const s = sonucOku({ satirlar: [], toplam: { degerler: { miktar: null }, olcu_birimleri: { miktar: { neden: 'yeni_bir_neden' } } } })
    expect(s?.toplam.birimler.miktar?.neden).toBe('veri yok')
    expect(fmtOlcu(null, 'miktar', s?.toplam.birimler.miktar)).toBe('veri yok')
    expect(miktarNedenMetni('birim_yok')).toBe(MIKTAR_NEDEN_METNI.birim_yok)
    expect(miktarNedenMetni(null)).toBeNull()
  })
})

describe('sunucu reddetme metni sade kelimeyle (sadeHata)', () => {
  // rapor_motoru._hata metinleri (Tur 41 itibarıyla); her biri sade kelimeye döner ya da genel cümleye — ekranda teknik ad yok
  const SUNUCU = [
    'Pivot sütunu en çok 60 değer (72 var) — süzgeç ekleyin',
    'Kilitli ölçü: Kazanım oranı — sonraki tur',
    'Bu ölçü talep tabanında yok',
    'Talep ölçüsü yalnız talep tabanında kullanılır',
    'Sipariş ölçüsü teklif tabanında kullanılamaz',
    'Bilinmeyen ölçü',
    'Kilitli taban: Fatura',
    'Bilinmeyen taban',
    'Aynı boyutla iki kez gruplanamaz',
    'Bu boyut teklif tabanında yok',
    'olculer 1–4 ölçü',
    'Aynı ölçü iki kez',
    'Alan süzgeci sipariş alanıdır — talep tabanında uygulanamaz',
    'karsilastirma: Ç1 ve Ç2 aralığı gerekli',
    'Karşılaştırma talep tabanında yok',
    'Bilinmeyen sıralama alanı (etiket ya da seçili ölçü)',
    'pivot satır ve sütun aynı olamaz',
    'Pivot teklif tabanında yok (sonraki tur)',
    'Bu tanım geçersiz',
  ]
  it('hiçbir sunucu metni çeviriden sonra yasak kelime taşımaz', () => {
    for (const m of SUNUCU) expect([m, yasakBul(sadeHata(m))]).toEqual([m, []])
  })
  it('anlam korunur; teknik ad kalırsa genel cümle (uydurma yok)', () => {
    expect(sadeHata('Pivot sütunu en çok 60 değer (72 var) — süzgeç ekleyin')).toBe('Çapraz tablonun sütununda en çok 60 değer olabilir (72 var) — dönemi ya da firmayı daraltın')
    expect(sadeHata('Bu ölçü talep tabanında yok')).toBe('Bu sayı talep türünde yok')
    expect(sadeHata('karsilastirma: Ç1 ve Ç2 aralığı gerekli')).toBe('Karşılaştırma: önceki dönem ve bu dönem aralığı gerekli')
    expect(sadeHata('Aynı boyutla iki kez gruplanamaz')).toBe('Aynı ayırımla iki kez gruplanamaz')
    expect(sadeHata('Sunucu yanıt vermedi')).toBe('Sunucu yanıt vermedi')
    expect(sadeHata('beyaz liste dışı additive')).toBe(SADE_GENEL_HATA)
  })
})

// Tur 43 (KAPI): kullanıcıya görünen NEDEN metinleri sihirbaz yasak listesinden temiz — sözlüğe yeni metin eklenince de
// (sunucu sözlüğü rapor_motoru.MIKTAR_NEDENLERI web sözlüğüyle birebir: pytest test_istemci_neden_sozlugu_sunucuyla_birebir
// + test_t43t2 yasak taraması sunucu tarafını ayrıca tarar)
describe('neden sözlükleri yasak kelime taraması', () => {
  it('ortak miktar/teklif neden sözlüğü ve Ürünler neden sözlüğü temiz', async () => {
    const { MIKTAR_NEDEN_METNI } = await import('../pages/satinalma/miktarNedeni')
    const { MIKTAR_NEDENI } = await import('../pages/urunler/veri')
    const { yasakBul } = await import('../pages/raporlar/sihirbaz')
    const metinler = [...Object.values(MIKTAR_NEDEN_METNI), ...Object.values(MIKTAR_NEDENI)]
    expect(metinler.length).toBeGreaterThan(8)
    expect(metinler.filter((m) => yasakBul(m).length > 0)).toEqual([])
  })
})
