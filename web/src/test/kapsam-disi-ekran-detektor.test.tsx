/**
 * WEB DETEKTÖRÜ — sütun kuralı altında görünmeyen (kapsam dışı) veri ekranda "yok / gerekli / yükleyin / N sütun
 * eklenirse" diye OKUNMAZ (Tur 5 entegre, KAPI: aynı hata sınıfı ikinci kez → §7 detektör). Uydurma veri.
 *
 * Nasıl çalışır: kuralı olan izleyicinin /me'si + her ekranın API'sinin kural altındaki yanıtı (`null` sayaç +
 * `kapsam_disi`) ile ekran çizilir. Her ekranın KAPSAM DIŞI BÖLÜMLERİ (yalnız onlar — ekranın geri kalanında meşru
 * "veri yok" olabilir) bulunur; bölüm yoksa, görünmüyorsa, kapsam dışı ibaresini taşımıyorsa ya da YASAK kalıplardan
 * birini içeriyorsa KIRMIZI.
 *
 * YENİ EKRAN EKLENDİĞİNDE: API'si `kapsam_disi` döndürebilen (teklif / talep / cari dayanaklı) her ekran EKRANLAR
 * listesine bir satırla eklenir — rota, kapsam dışı bölümlerini bulan seçici, sunucu yanıtları. Listeye girmeyen ekran
 * bu detektörle KORUNMAZ. "N firmada veri yok" metni gösteren her yer (Ş1 sınıfı; metin `useFirmaVeriYokMetni` tek
 * kaynağından) de buraya eklenir.
 * Kapsanan: Portföy · Uyum · Nakit · Geniş analizler · Veri kapsamı · Ürünler · Teklifler · Talepler · Özet/cep/toplantı (Ş1) ·
 * Bulgular (ölçü aileleri: kapsam dışı / veri yok üyeli aile "açık bulgu yok" demez — Tur 5 B2) · Raporlar (liste +
 * oluşturucuda açık paylaşılan rapor: alıcının yetkisi dışında düşen süzgeç uyarısı görünür — Tur 5 B1/B3) ·
 * ÇEKMECELER (Tur 8 T8A): tedarikçi Teklifler sekmesi + Özet zenginlik blokları (T7B) · sipariş Süreç sekmesi talep
 * satırı + firma profili (T7C) · Ş1 çekmece metinleri (T8C; T8A'nın BİLİNEN_IHLALLER'i düzeltildi, EKRANLAR'a taşındı):
 * fiyat endeksi (teklif kapsam dışıyken de görünür), zenginlik alım yokluğu (sunucu `_siparis_yok`), dönem eğilimi.
 * Detektör yeni bir gerçek ihlal bulur da ürün aynı dalgada düzeltilmezse: ihlalin SÜRDÜĞÜNÜ ölçen ayrı bir liste
 * (T8A `BILINEN_IHLALLER` kalıbı, git geçmişi) — düzelince kırmızı olur, kayıt buraya taşınır.
 */
import { screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mockServer, renderApp } from './harness'
import { aileOzeti, parseBulgular } from '../pages/BulgularPage'

// ── Kalıplar (gerekçeli) ─────────────────────────────────────────────────────────────────────────
/** Kapsam dışı bölümde görünmesi ZORUNLU ibare (VeriYetkisiKapsamDisi başlığı / Veri kapsamı bölümü / rozet). */
const KAPSAM_IBARE = /kapsamıyor|veri yetkinizin dışında|kapsam dışı/i
/**
 * YASAK: kapsam dışı veri hakkında "yokluk" ya da "eksik veri → yükle" iddiası. Her biri bu dalgada ekranda görüldü:
 *  - /\byok\b/        "Yeterli teklif yok", "firmada veri yok" (Y1, Ş1) — görünmeyen kayıt yok değildir
 *  - /gerekli/        LockedPanel "Bu analiz için X gerekli" (O1, O2) — kural altında sütun eksik değil
 *  - /içeri aktar/i   "Nasıl içeri aktarılır" eylemi (O2) — yükleme onu açmaz
 *  - /yükle/i         "yükleyin / yüklenmedi" — aynı gerekçe
 *  - /eklenir/        "N sütun eklenirse", "Nasıl eklenir" (O3, D1) — sütun eklemek kapsam dışını açmaz
 *  - /%\s?100 teklifsiz/i, /Gerçek sıfır/i  F2 sınıfı: görünmeyen teklif "%100 teklifsiz / gerçek sıfır" değildir
 */
const YASAK = [/\byok\b/i, /gerekli/i, /içeri aktar/i, /yükle/i, /eklenir/i, /%\s?100 teklifsiz/i, /Gerçek sıfır/i]
/**
 * İZİNLİ ifadeler — taramadan ÖNCE silinir. Hepsi yokluk iddiasını AÇIKÇA REDDEDEN ya da kuralın nedenini anlatan
 * onaylı metinlerdir (VeriYetkisiKapsamDisi gövdesi, Veri kapsamı bölüm notu). Buraya yeni ifade eklemek = yasak
 * kalıbı gevşetmek; yalnız olumsuzlayan ifade eklenir.
 */
const IZINLI = [/“kayıt yok” demek değildir/g, /kayıtlarında bu alan yok/g, /yükleme gerekmez/g, /dosya yüklemek onları açmaz/g]

/** Metin düğümleri BOŞLUKLA birleştirilir: textContent komşu öğeleri yapıştırır ("yokEn az") ve kelime sınırını bozar. */
function metin(el: Element): string {
  const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT)
  const out: string[] = []
  for (let n = w.nextNode(); n; n = w.nextNode()) out.push(n.nodeValue ?? '')
  return out.join(' ').replace(/\s+/g, ' ')
}

function ihlaller(el: Element, yasak: RegExp[] = YASAK): string[] {
  let t = metin(el)
  for (const r of IZINLI) t = t.replace(r, ' ')
  return yasak.filter((r) => r.test(t)).map((r) => `${r} ← “${t.trim().slice(0, 160)}”`)
}

// ── Uydurma kural altı yanıtları ──────────────────────────────────────────────────────────────────
const KURALLI = {
  id: 9,
  username: 'kurallı-izleyici',
  role: 'viewer',
  must_change_password: false,
  veri_yetkisi: [{ field: 'evrak_tipi', label: 'Evrak tipi', values: [{ value: 'K02', label: 'Yurtdışı' }] }],
  veri_yetkisi_kapsam_disi: ['teklif', 'talep', 'cari'],
}
const kd = (tur: 'teklif' | 'talep' | 'cari') => ({ tur, neden: `veri yetkiniz ${tur} kayıtlarını kapsamıyor (sütun kuralı)` })
const FIRMALAR = [
  { id: 3, name: 'Firma Üç', code: 'U3', total_spend: 900, order_count: 2 },   // order_count: firma çekmecesi Özet'i çizer (T8A)
  { id: 5, name: 'Firma Beş', code: 'B5', total_spend: 100, order_count: 1 },
]
const DONEM = { basis: { donem: { ay: 7 } } }
const asciiJson = (v: unknown) => JSON.stringify(v).replace(/[^\x20-\x7e]/g, (c) => '\\u' + c.charCodeAt(0).toString(16).padStart(4, '0'))

const PORTFOY = {
  ozet: { tedarikci: 12, firma: 2 },
  segmentler: { satirlar: [{ segment: 'strategic', tedarikci: 2, harcama_try: 800, pay_pct: 80, tek_kaynakli: 0 }], kural: 'segment kuralı', kur_yok: 0 },
  hhi: { satirlar: [{ grup_id: 1, grup: 'Grup A', hhi: 3000, tedarikci: 3, harcama_try: 500, yogun: true }], esik: 2500 },
  kazanim: { satirlar: null, tedarikci: null, hic_kazanamayan: null, esik_ustu: null, min_talep: 10, esik_pct: 20, teklif_satiri: null, kapsam_disi: kd('teklif'), kural: 'kazanım · veri yetkiniz teklif kayıtlarını kapsamıyor (sütun kuralı)' },
  artis: { satirlar: [{ supplier_id: 1, supplier: 'Ted Bir', aylik_pct: 1.5, urun: 2 }], tedarikci: 1, grup_medyan_pct: 0.5, min_ara_gun: 30 },
  kuyruk: { bas_tedarikci: 2, bas_pay_pct: 80, kuyruk_tedarikci: 10, kuyruk_pay_pct: 20, kuyruk_harcama_try: 200, tek_siparisli: 4, ortalama_siparis_try: 50 },
  ortak: { tedarikci: 1, satirlar: [{ supplier_id: 2, supplier: 'Ortak Ted', firmalar: [{ company: 'Firma Üç', harcama_try: 60 }, { company: 'Firma Beş', harcama_try: 40 }] }] },
  ...DONEM,
}
const nb = (label: string, siparis: number, h: number) => ({ label, siparis, harcama_try: h, teklifsiz_try: null, baglanamaz_try: null, teklifsiz_pct: null, teklifli_siparis: null })
const UYUM = {
  cumle: 'Teklifsiz harcama payı veri yetkinizin dışında (sütun kuralı).', // sunucu (uyum._cumle) kural altında
  bantlar: {
    status: 'kilitli',
    reason: 'veri yetkiniz teklif kayıtlarını kapsamıyor (sütun kuralı) — teklifsiz payı hesaplanmaz.',
    column: null,
    rows: [nb('0–50 bin', 4, 100_000), nb('50–250 bin', 0, 0)],
    toplam: nb('Toplam', 4, 100_000),
    basis: { kapsama: { n: null, pct: null }, teklif_satir: null, kur_yok_siparis: 0 },
    kapsam_disi: kd('teklif'),
  },
  onaysiz: { esik_metin: '500 bin TRY', siparis: 0, toplam_try: null, rows: [], basis: {} },
  yer_tutucu: { siparis: 0, rows: [] },
  bolunmus: { status: 'kilitli', reason: 'Onay sınırı ayarlanmamış', rows: [] },
  onay_hizi: { rows: [{ etiket: 'ALİ · Firma Üç', medyan_gun: 2, siparis: 6, adim: 6 }], az_ornek: [], min_siparis: 5 },
  talep_eden: { rows: [{ etiket: 'ali · Firma Üç', siparis: 4, harcama_try: 100_000 }], basis: { bos_alan_siparis: 0 } },
  talep_dokumu: { status: 'kilitli', satir: null, column: null, reason: 'veri yetkiniz talep kayıtlarını kapsamıyor (sütun kuralı).', kapsam_disi: kd('talep') },
}
const NAKIT = {
  pesin_kart: { satirlar: [{ company_id: 3, company: 'Firma Üç', harcama_try: 900, pesin_pct: 30, kart_pct: 5 }], grup_pesin_pct: 30, grup_kart_pct: 5, kur_yok: 0 },
  vade: { satirlar: [], tedarikci: 0, farkli_vadeli: 0, etki_try: null, kural: 'vade kuralı' },
  doviz: { satirlar: [{ currency: 'TL', tutar: 900, tutar_try: 900, pay_pct: 100, kur_yok: 0 }], doviz_pay_pct: 0, kur_yok: 0 },
  yaslandirma: { kovalar: [{ kova: '0-30', kalem: 2, tutar_try: 500 }], kalem: 2, toplam_try: 500, otuz_ustu_try: 0 },
  faturali_teslimsiz: { kalem: 1, tutar_try: 100, pesin: { kalem: 1, tutar_try: 100 }, vadeli_ya_da_bilinmeyen: { kalem: 0, tutar_try: 0 }, kural: 'kural' },
  kilitli: [
    { key: 'odeme_tarihi', sutun: 'gerçek ödeme tarihi', tur: null, neden: 'Gerçek DPO için gerekli.' },   // meşru kilit: kapsam dışı DEĞİL
    { key: 'cari_bakiye', sutun: 'tedarikçi bakiye dökümü', tur: 'cari', neden: 'veri yetkiniz cari kayıtlarını kapsamıyor (sütun kuralı) — borç yaşlandırma ve vade uyumu hesaplanmaz.' },
  ],
  cari_kayit: null,
  kapsam_disi: kd('cari'),
  ...DONEM,
}
const sutun = (key: string, label: string, over: Record<string, unknown>) => ({
  key, label, adim: 'uyum_butce', zorluk: 1, durum: 'yok', pct: null, ozet: `${label} özeti`, erp: { logo: null, mikro: null, canias: null },
  analiz: 0, analizler: [], ekranlar: [], ekran: 0, oncelik: null, oncelikli: false, ...over,
})
const KATALOG = {
  adimlar: [],
  sutunlar: [
    sutun('birim', 'Kalem ölçü birimi', { oncelik: 1, oncelikli: true, analiz: 4, ekran: 2, analizler: ['a1'], ekranlar: ['Fiyat'] }),
    sutun('teklif', 'Teklif dökümü', { durum: 'kapsam_disi', olcu: kd('teklif').neden, kapsam_disi: kd('teklif') }),
    sutun('tedarikci_bakiye', 'Tedarikçi bakiye dökümü', { durum: 'kapsam_disi', olcu: kd('cari').neden, kapsam_disi: kd('cari') }),
  ],
  eksik_sutunlar: ['birim'],
  analizler: [],
  ozet: { toplam: 30, acik: 10, kismi: 0, kilitli: 15, kapsam_disi: 5, olgunluk_pct: 33.3, eksik_sutun: 1, acilacak_analiz: 15, sonraki: 'birim' },
  ornekler: [],
  basis: { erp_alan_adlari: 'örnek' },
}
const alan = (field: string, label: string, base: 'teklif' | 'cari') => ({
  field, label, source: 'standart', base, filled: null, total: null, pct: null, status: 'kapsam_disi', action: null, kapsam_disi: kd(base),
})
const CAPS = {
  analyses: [
    { key: 'teklif_karsilastirma', title: 'Teklif karşılaştırma', status: 'kapsam_disi', threshold_pct: 90, requires: [alan('teklif.fiyat', 'Teklif fiyatı', 'teklif')], action: null, kapsam_disi: kd('teklif') },
    { key: 'cari_bakiye', title: 'Cari bakiye', status: 'kapsam_disi', threshold_pct: 90, requires: [alan('cari.satir', 'Cari satırı', 'cari')], action: null, kapsam_disi: kd('cari') },
  ],
  summary: { acik: 0, kismi: 0, kapali: 0, kapsam_disi: 2 },
  fields: [],
  breakdown_dims: [],
  basis: {
    bases: { teklif: { label: 'teklif satırı', total: null, kapsam_disi: kd('teklif') }, cari: { label: 'cari hesap satırı', total: null, kapsam_disi: kd('cari') } },
    standard_fields: [alan('teklif.fiyat', 'Teklif fiyatı', 'teklif'), alan('cari.satir', 'Cari satırı', 'cari')],
  },
}
/** Bulgular kural altında (kisitli): teklif dayanaklı kurallar kapsam dışı, bazıları veri yok (denetim B2 ekranı). */
const bulgu = (kural: string, grup: string, hesap: string, tutar: number | null, neden: string | null = null) => ({
  kural, alan: 'Uyum', baslik: `Kural ${kural}`, olcu: 'ölçü', grup, hedef: '/analizler/surec-uyum', hedef_ad: 'Süreç',
  hesap, neden, sayi: tutar === null ? null : 1, birim: 'sipariş', alt: null, tutar_try: tutar, kur_yok: 0, haric: [],
  tanim: 'tanım', not: null, kanit: { sutunlar: [], satirlar: [], toplam: 0 },
})
const BULGULAR = {
  items: [
    bulgu('maruz-1', 'maruz', 'bulgu', 5_000_000),
    bulgu('teklifsiz', 'kontrol', 'kapsam_disi', null, kd('teklif').neden),
    bulgu('onaysiz', 'kontrol', 'temiz', 0),
    bulgu('en-ucuz-teklif', 'firsat', 'kapsam_disi', null, kd('teklif').neden),
    bulgu('son-alim', 'firsat', 'veri_yok', null, 'birim fiyat sütunu yok'),
  ],
  sayac: { bulgu: 1, acik: 1, bana_atanan: 0, isaretli: 0, kapatilan: 0 },
  basis: { sira: 'TRY büyükten küçüğe', erp: 'ERP ye yazılmaz', nedenler: {}, yazabilir: false, kisitli: true, durum_notu: 'Bulgu durumu yönetici görünümünde izlenir' },
}
/** Raporlar: yöneticinin paylaştığı rapor; kurallı alıcının göremediği 1 süzgeç ayıklandı (sunucu `_cozumle`). */
const DUSEN = 'Yetkiniz dışındaki ya da bulunamayan 1 süzgeç uygulanmadı'
const RAPOR_KATALOG = {
  tabanlar: [{ key: 'kalem', title: 'Kalem', kilitli: null }],
  boyutlar: [{ dim: 'firma', title: 'Firma', source: 'standart' }],
  olculer: [{ key: 'harcama', title: 'Harcama (TRY, kur çevrimli)', additive: true, bicim: 'para', kilitli: null }],
  yetki_notu: 'alıcının veri yetkisiyle',
}
const RAPOR_TANIM = { taban: 'kalem', gruplar: ['firma'], olculer: ['harcama'], suzgec: { firma: null, yil: null, f: [] } }
const RAPOR_LISTE = [{ id: 8, name: 'Paylaşılan', taban: 'kalem', owner: 'yonetici', mine: false, shared: true, last_run_at: null, dropped: 1, warnings: [DUSEN], tanim: RAPOR_TANIM }]
const rapor_sonuc = (uyarilar: string[]) => ({
  ad: 'Paylaşılan', taban: { key: 'kalem', title: 'Kalem' }, sutunlar: [{ key: 'urun', title: 'Ürün', tur: 'text' }],
  gruplar: [{ dim: 'firma', title: 'Firma' }], olculer: [{ key: 'harcama', title: 'Harcama', additive: true, bicim: 'para' }],
  satirlar: [{ tur: 'satir', hucreler: { urun: 'Ürün A' }, degerler: { harcama: 900 }, kalem: 2 }],
  toplam: { degerler: { harcama: 900 }, kalem: 2, siparis: 1, satir: 1 }, para_birimleri: [{ para_birimi: 'TL', tutar: 900, tl: 900, kalem: 2, kur_yok: 0 }],
  pivot: null, karsilastirma: null, dayanak: { satir: 1, kesilen_satir: 0, kalem: 2, siparis: 1, kur_yok: 0, tutar_bos: 0, kalemsiz_siparis: 0, suzgec: {}, yetki: 'alıcının veri yetkisiyle' },
  uyarilar,
})
const RAPOR = { '/api/raporlar/katalog': RAPOR_KATALOG, '/api/raporlar': RAPOR_LISTE, '/api/raporlar/calistir': rapor_sonuc([DUSEN]) }
/** G4: kural altında teklif tabanlı kayıtlı rapor — sunucu sayıları null + `kapsam_disi` döndürür (SQL koşmaz). */
const TEKLIF_TANIM = { taban: 'teklif', gruplar: ['firma'], olculer: ['teklif_sayisi'], suzgec: { firma: null, yil: null, f: [] } }
const RAPOR_TEKLIF = {
  '/api/raporlar/katalog': { ...RAPOR_KATALOG, tabanlar: [...RAPOR_KATALOG.tabanlar, { key: 'teklif', title: 'Teklif', kilitli: null, kapsam_disi: kd('teklif') }] },
  '/api/raporlar': [{ id: 10, name: 'Teklif raporu', taban: 'teklif', owner: 'yonetici', mine: false, shared: true, last_run_at: null, dropped: 0, warnings: [], tanim: TEKLIF_TANIM }],
  '/api/raporlar/calistir': {
    tanim: TEKLIF_TANIM, taban: { key: 'teklif', title: 'Teklif' }, kayit_birimi: 'teklif', sutunlar: [{ key: 'talep_no', title: 'Talep no', tur: 'text' }],
    gruplar: [{ dim: 'firma', title: 'Firma' }], olculer: [{ key: 'teklif_sayisi', title: 'Teklif sayısı', additive: true, bicim: 'sayi' }], satirlar: [],
    toplam: { degerler: { teklif_sayisi: null }, n: { teklif_sayisi: null }, kalem: null, siparis: null, satir: null, kur_yok: null },
    para_birimleri: null, pivot: null, karsilastirma: null, kapsam_disi: kd('teklif'),
    dayanak: { kapsam_disi: kd('teklif'), kalem: null, siparis: null, satir: null, supheli_teklif: null, belirsiz_teklif: null, suzgec: {}, yetki: 'alıcının veri yetkisiyle' },
  },
}
/** Düşen süzgeç ibaresi; "Uygulanmayan süzgeç" kartı ve liste satırı. */
const SUZGEC = { ibare: /süzgeç uygulanma(dı|z)/ }

const URUNLER = {
  total: 0, page: 1, page_size: 100,
  counts: { tumu: 3, a_sinifi: 1, tek_kaynakli: 0, fiyati_sapan: 0, tasarruf: null, kategorisiz: 0 },
  data: [],
  basis: { sayilar: { products: 3 }, sekme_tanimlari: { tasarruf: 'tasarruf tanımı' } },
  kapsam_disi: { 'counts.tasarruf': kd('teklif') },
}

function kuralliSunucu(yanit: Record<string, unknown> = {}) {
  return mockServer((url) => {
    const ok = (body: unknown, headers?: Record<string, string>) => ({ status: 200, body, headers })
    if (url.pathname in yanit) return ok(yanit[url.pathname])
    switch (url.pathname) {
      case '/api/auth/me':
        return ok(KURALLI)
      case '/api/analytics/companies':   // "N firmada veri yok" çipinin kaynağı (Ş1)
        return ok(FIRMALAR, { 'x-basis': asciiJson({ company_count: 14, companies_without_items: 2 }) })
      case '/api/analiz/portfoy':
        return ok(PORTFOY)
      case '/api/analytics/uyum':
        return ok(UYUM)
      case '/api/analiz/nakit':
        return ok(NAKIT)
      case '/api/capabilities/katalog':
        return ok(KATALOG)
      case '/api/capabilities':
        return ok(CAPS)
      case '/api/products/':
        return ok(URUNLER)
      case '/api/bulgular/':
        return ok(BULGULAR)
    }
    return undefined
  })
}

// ── Ekranlar ──────────────────────────────────────────────────────────────────────────────────────
/** Başlığı `baslik` olan kart (ui Card = section + h2). */
const kart = (baslik: string): Element[] => {
  const h = screen.queryAllByRole('heading', { name: baslik })
  return h.map((x) => x.closest('section.dui-card')).filter((x): x is Element => x !== null)
}
/** Kilit/bildirim kutularından metni `re`'ye uyanlar. */
// Mesaj 40 (Tur 52b): boş durum tek bileşen EmptyState (.dui-empty-state) — kutu sayılır
const kutular = (re: RegExp): Element[] => [...document.querySelectorAll('.dui-locked, .dui-notice, .dui-empty-state')].filter((e) => re.test(e.textContent ?? ''))

interface Ekran {
  ad: string
  yol: string
  /** kapsam dışı bölümler — en az biri bulunmalı */
  bolumler: () => Element[]
  /** bölüm dışında ekranda GÖRÜNMESİ gereken kapsam dışı ibaresi (ör. karar cümlesi) */
  ekGorunur?: RegExp
  /** ekrana özgü ek ölçüm */
  ek?: (bolumler: Element[]) => void
  /** varsayılan KAPSAM_IBARE / YASAK yerine (Ş1 sınıfı: sipariş yokluğu veri yetkisine bağlanır) */
  ibare?: RegExp
  yasak?: RegExp[]
  telefon?: boolean
  /** bu senaryoya özgü sunucu yanıtları (yol → gövde); verilmeyen yol kuralliSunucu'dan */
  yanit?: Record<string, unknown>
}
/** Ş1 sınıfı: "N firmada veri yok" kural altında "veri yetkinizde N firmanın siparişi yok (sütun kuralı)" olmalı. */
const FIRMA_YOK = /firmada veri yok|firmanın siparişi yok/
const S1 = { ibare: /veri yetkinizde \d+ firmanın siparişi yok \(sütun kuralı\)/, yasak: [/firmada veri yok/] }
/** Metni FIRMA_YOK'a uyan EN İÇ öğeler (çip, bildirim başlığı, tazelik satırı). */
const firmaYok = (): Element[] =>
  [...document.body.querySelectorAll('*')].filter(
    (e) => FIRMA_YOK.test(e.textContent ?? '') && ![...e.children].some((c) => FIRMA_YOK.test(c.textContent ?? '')),
  )

const EKRANLAR: Ekran[] = [
  {
    // G4: teklif tabanı kural altında — tablo/toplam/grafik YOK, "0 teklif" / "veri yok" yerine veri yetkisi kartı
    ad: 'Rapor oluşturucu · teklif tabanlı rapor kural altında (G4)',
    yol: '/raporlar/10',
    yanit: RAPOR_TEKLIF,
    bolumler: () => screen.queryAllByTestId('rapor-kapsam-disi'),
    ek: () => {
      // Tur 41: kayıtlı rapor sihirbazda adım 6'da açılır — tablo yok, kapsam dışı kartı var
      expect(screen.queryByRole('table', { name: 'Rapor tablosu' })).toBeNull()
    },
  },
  {
    // aynı rapor Gelişmiş görünümde: tür seçicide sade kelimeyle "veri yetkiniz bu kayıtları kapsamıyor"
    ad: 'Rapor oluşturucu · teklif tabanlı rapor kural altında · Gelişmiş görünüm (G4)',
    yol: '/raporlar/10?gorunum=gelismis',
    yanit: RAPOR_TEKLIF,
    bolumler: () => screen.queryAllByTestId('rapor-kapsam-disi'),
    ek: () => {
      expect(screen.queryByRole('table', { name: 'Rapor tablosu' })).toBeNull()
      expect(screen.getByRole('option', { name: /Teklifler · veri yetkiniz bu kayıtları kapsamıyor/ })).toBeInTheDocument()
    },
  },
  { ad: 'Tedarikçi portföyü · kazanım oranı (Y1)', yol: '/analizler/tedarikci-portfoyu', bolumler: () => kart('Kazanım oranı') },
  {
    ad: 'Süreç ve uyum · teklifsiz bantları + talep dökümü (O1)',
    yol: '/analizler/surec-uyum',
    ekGorunur: /veri yetkinizin dışında/,
    bolumler: () => [...kart('Teklifsiz harcama · büyüklük bandına göre'), ...kart('Talep eden etkinliği')],
    ek: (b) => expect(b).toHaveLength(2),
  },
  {
    // Kural altında bantta sipariş yok: "Bu seçimde tutarı bilinen sipariş yok" değil, veri yetkisine bağlı ifade
    ad: 'Süreç ve uyum · bantta sipariş yok (sütun kuralı)',
    yol: '/analizler/surec-uyum',
    yanit: { '/api/analytics/uyum': { ...UYUM, cumle: null, bantlar: { ...UYUM.bantlar, rows: [], toplam: nb('Toplam', 0, 0) } } },
    bolumler: () => kutular(/tutarı bilinen sipariş/),
    ibare: /veri yetkinizde bu seçimde tutarı bilinen sipariş yok \(sütun kuralı\)/i,
    yasak: [/(?<!veri yetkinizde )bu seçimde tutarı bilinen sipariş yok/i],
  },
  { ad: 'Nakit ve vade · cari bakiye kilidi (O2)', yol: '/analizler/nakit-vade', bolumler: () => kutular(/bakiye|cari/i) },
  {
    ad: 'Geniş analizler · kapsam dışı sütun kartları + karar cümlesi (O3, D1)',
    yol: '/analizler/genis-analizler',
    bolumler: () => screen.queryAllByTestId('genis-kapsam-disi').flatMap((g) => [...g.querySelectorAll('section.dui-card')]),
    ekGorunur: /5 analiz veri yetkinizin dışında/,
    ek: (b) => {
      expect(b).toHaveLength(2)
      // Rozet ulaşılabilir ve ölçülür (denetim D1 / M4): her kapsam dışı kartta "kapsam dışı" rozeti
      for (const k of b) expect(within(k as HTMLElement).getByText('kapsam dışı').closest('.dui-badge')).toHaveAttribute('data-state', 'veri-yok')
      expect(within(screen.getByTestId('genis-kartlar')).queryByText('Teklif dökümü')).toBeNull()   // eksik listesine girmez
    },
  },
  { ad: 'Veri kapsamı · veri yetkinizin dışında bölümü', yol: '/analizler/veri-kapsami', bolumler: () => screen.queryAllByRole('region', { name: 'Veri yetkinizin dışında' }) },
  {
    ad: 'Ürünler · teklifle tasarruf sekmesi',
    yol: '/urunler?sekme=tasarruf',
    bolumler: () => [...document.querySelectorAll('.dui-dchip')].filter((e) => /Teklifle tasarruf/.test(e.textContent ?? '')).concat(kutular(/teklif/i)),
    ek: (b) => expect(b.length).toBeGreaterThanOrEqual(2),
  },
  { ad: 'Teklifler', yol: '/teklifler', bolumler: () => [...document.querySelectorAll('[data-testid="teklifler-kapsam-disi"]')] },
  // Tur 49-Y2: kural talep tablosunu kapatınca Talepler de kartı çizer (eski sessiz boş liste — RAPOR-49Y sapması)
  { ad: 'Talepler', yol: '/talepler', bolumler: () => [...document.querySelectorAll('[data-testid="talepler-kapsam-disi"]')] },
  { ad: 'Özet · veri dayanağı (Ş1)', yol: '/ozet', bolumler: () => firmaYok().filter((e) => !e.closest('.dui-badge')), ...S1 },
  { ad: 'Cepteki özet · tazelik satırı (Ş1)', yol: '/ozet', telefon: true, bolumler: firmaYok, ...S1 },
  { ad: 'Toplantı modu · tazelik satırı (Ş1)', yol: '/toplanti', bolumler: firmaYok, ...S1 },
  {
    // B2: kapsam dışı / veri yok üyeli aile "açık bulgu yok" DEMEZ; hesaplanan üyenin temizliği ayrıca söylenir
    // T10C: aile = sekme; ailenin dürüst özeti o sekmenin bulgu satırında
    ad: 'Bulgular · Süreç ailesi bulgu satırı (B2)',
    yol: '/bulgular?aile=kontrol',
    bolumler: () => screen.queryAllByTestId('bulgu-cumle'),
    ibare: /kural kapsam dışı/,
    // "veri yok" burada meşru (veri_yok üyesi); yasak olan yokluk iddiası "açık bulgu yok"tur
    yasak: [/(?<!kuralda )açık bulgu yok/i, /gerekli/i, /içeri aktar/i, /yükle/i, /eklenir/i],
    ek: (b) => {
      expect(b).toHaveLength(1)
      expect(metin(b[0]!)).toMatch(/hesaplanan 1 kuralda açık bulgu yok · 1 kural kapsam dışı/)
    },
  },
  {
    ad: 'Bulgular · Fazla ödeme ailesi bulgu satırı ve sekme sayısı (B2)',
    yol: '/bulgular',
    bolumler: () => screen.queryAllByTestId('bulgu-cumle'),
    ibare: /kural kapsam dışı/,
    yasak: [/(?<!kuralda )açık bulgu yok/i, /gerekli/i, /içeri aktar/i, /yükle/i, /eklenir/i],
    ek: (b) => {
      expect(metin(b[0]!)).toMatch(/1 kural kapsam dışı · 1 kural veri yok/)
      // hiçbir kuralı hesaplanamayan aile sekmede "0" demez
      expect(screen.getByRole('tab', { name: /^Fazla ödeme/ })).toHaveTextContent('veri yok')
    },
  },
  {
    ad: 'Raporlar · paylaşılan rapor satırı (B1)',
    yol: '/raporlar?sekme=paylasilan',
    yanit: RAPOR,
    // Mesaj 28: kayıtlı raporlar "Raporlarım" listesinde satır (li)
    bolumler: () => [...document.querySelectorAll('li')].filter((e) => /süzgeç uygulanmaz/.test(e.textContent ?? '')),
    ...SUZGEC,
  },
  {
    // B1: web raporu tanım + rapor_id ile açar; sunucu uyarısı "Uygulanmayan süzgeç" kartında görünür
    ad: 'Rapor oluşturucu · açık paylaşılan rapor, düşen süzgeç (B1)',
    yol: '/raporlar/8',
    yanit: RAPOR,
    bolumler: () => kutular(/Uygulanmayan süzgeç/),
    ...SUZGEC,
    ek: (b) => expect(metin(b[0]!)).toContain(DUSEN),
  },
  {
    // B1 savunma: çalıştırma yanıtında uyarı gelmese (eski sunucu biçimi) de kayıtlı raporun uyarısı kartta kalır
    ad: 'Rapor oluşturucu · çalıştırma uyarısız, kayıtlı raporun uyarısı (B1)',
    yol: '/raporlar/8',
    yanit: { ...RAPOR, '/api/raporlar/calistir': rapor_sonuc([]) },
    bolumler: () => kutular(/Uygulanmayan süzgeç/),
    ...SUZGEC,
    ek: (b) => expect(metin(b[0]!)).toContain(DUSEN),
  },
]

// ── Çekmeceler (Tur 7 bölümleri; Tur 8 T8A) ──────────────────────────────────────────────────────────
/** Açık çekmecenin içi — sayfanın kendi kartları/bildirimleri karışmaz. */
const cekmece = (): Element[] => [...document.querySelectorAll('.dui-drawer')]
const cekmecede = (sec: string): Element[] => cekmece().flatMap((d) => [...d.querySelectorAll(sec)])
const cekmeceKarti = (baslik: string): Element[] =>
  cekmecede('section.dui-card').filter((k) => k.querySelector('h2')?.textContent?.trim() === baslik)
const TEDARIKCI = {
  '/api/suppliers/7': { supplier: { id: 7, name: 'Ted Yedi' }, company_breakdown: [{ company_id: 3, company_name: 'Firma Üç', total: 50 }], top_products: [], monthly_trend: [] },
}
/** Sunucu (suppliers.supplier_teklifler) kural altında: sayılar null + kapsam_disi — "0 teklif" değil. */
const TEKLIF_KD = { supplier_id: 7, total: null, page: 1, page_size: 500, data: null, sayac: null, ozet: null, kimlik: null, kapsam_disi: kd('teklif') }
const tedTeklifSatiri = {
  key: 'k1', tarih: '2026-03-04', product_name: 'Deneme Vida', product_code: 'URN-1', fiyat: 10, para_birimi: 'TL', kazanan_fiyat: 9,
  kazanan_para_birimi: 'TL', fark_pct: 11.11, fark_neden: null, rakip: 2, sira: 2, sonuc: 'elendi', sonuc_adi: 'Elendi',
  sonuc_neden_metni: 'sipariş başka tedarikçiye verildi', elenme_nedeni: 'bilinmiyor',
}
const TEKLIF_DOLU = {
  supplier_id: 7, total: 1, page: 1, page_size: 500, data: [tedTeklifSatiri],
  sayac: { tumu: 1, kazandi: 0, elendi: 1, bolundu: 0, baglanamadi: 0, belirsiz: 0 },
  ozet: { kazanim: { tumu: 1, kazandi: 0, elendi: 1, bolundu: 0, baglanamadi: 0, belirsiz: 0, payda: 1, sonucu_bilinmeyen: 0, oran_pct: 0 } },
  kimlik: { vkn_var: true, kismi: false, fiyatla_kazanilan: 0, kimlik_belirsiz: 0, kilit: { anahtar: 'teklif_vkn_no', sutun: 'Tekliflerde VKN + teklif no' } },
}
/** Kural var ama teklif kapsam İÇİ (alan teklif kayıtlarında da var): sekme ve altındaki fiyat endeksi çizilir. */
const KURALLI_TEKLIF_ACIK = { ...KURALLI, veri_yetkisi_kapsam_disi: ['talep', 'cari'] }
/** Sunucu (analiz_ekranlari.tedarikci_zenginlik) kural altında: teklif blokları kapsam_disi, sipariş blokları hesaplandı. */
const ZENGINLIK_KD = {
  elenme_farki: { durum: 'kapsam_disi', kapsam_disi: kd('teklif'), medyan_pct: null, hesaplanan: null },
  sadakat: { durum: 'kapsam_disi', kapsam_disi: kd('teklif'), olculen: null, kazanilan_grup: null },
  kardes: { durum: 'hesaplandi', anahtar: 1, etki_ucuza_try: 10, satirlar: [{ product_name: 'Deneme Vida', fark_pct: 5, pahali_firma: 'Firma Üç', ucuz_firma: 'Firma Beş' }] },
  cuzdan_payi: { durum: 'hesaplandi', satirlar: [{ grup_id: 1, grup: 'Grup A', pay_pct: 40, harcama_try: 400, alternatif_tedarikci: 2 }] },
  kilitli: [],
}
/**
 * Aynı uç, bu tedarikçinin alımı kural altında görünmüyor: sunucunun kurallı neden metinleri (analiz_ekranlari
 * .tedarikci_zenginlik → icgoru `_siparis_yok`; kural yoksa eski metin — T8C).
 */
const ZENGINLIK_ALIMSIZ = {
  ...ZENGINLIK_KD,
  kardes: { durum: 'hesaplanamaz', neden: 'veri yetkinizde dönemde bu tedarikçiden alım yok (sütun kuralı)' },
  cuzdan_payi: { durum: 'hesaplanamaz', neden: 'veri yetkinizde dönemde TL tutarı bilinen alım yok (sütun kuralı)' },
}
const ENDEKS_VERI_YOK = { aylar: [], etiketler: [], tedarikci: { durum: 'veri_yok', degerler: [] }, grup: { durum: 'veri_yok', degerler: [] }, basis: { min_cift: 3 } }
const SIPARIS = {
  '/api/orders/123': {
    order: { id: 123, order_no: 'PO-DENEME-1', supplier_id: 45, supplier_name: 'Ted A', company_id: 3, company_name: 'Firma Üç', approval_date: '2026-03-01', currency: 'TRY' },
    items: [{ id: 901, product_id: 77, product_name: 'Deneme vida', quantity: 10, unit: 'AD', unit_price: 5, amount_excl_tax: 50, delivery_status: 'OK', invoice_status: 'Hiç' }],
    basis: { reference_date: '2026-07-17' },
  },
  /** Sunucu (orders.order_process) kural altında: bağlı talep/teklif None + kapsam_disi (Tur 5 F Ş2); süreç sipariş sütunlarından */
  '/api/orders/123/process': {
    items_timeline: [], linked_requisitions: null, actual_quotes: null,
    kapsam_disi: { linked_requisitions: kd('talep'), actual_quotes: kd('teklif') },
    surec: {
      adimlar: [
        { key: 'talep', ad: 'Talep', durum: 'var', tarih: '2026-02-20', tarih_son: null, kayit: 1, toplam: 1, yer_tutucu_tarih: null, kilit: null },
        { key: 'onay', ad: 'Onay', durum: 'var', tarih: '2026-03-01', tarih_son: null, kayit: 1, toplam: 1, yer_tutucu_tarih: null, kilit: null },
      ],
      araliklar: [{ key: 'talep_onay', ad: 'Talep → onay', durum: 'hesaplandi', gun: 9, gun_min: 9, gun_max: 9, kayit: 1, toplam: 1, negatif: 0, aralik_disi: 0, acik_kalem: 0, acik_gun: null, medyan: 5, medyan_kayit: 10, ton: 'notr' }],
      etiketler: [],
      kalem: 1,
    },
  },
}
/** Sunucu (icgoru.firma_profili) kural altında görünür sipariş yoksa: `_siparis_yok` kurallı metni. */
const PROFIL_VERI_YOK = {
  company_id: 3, durum: 'veri_yok', neden: 'veri yetkinizde bu firmanın siparişi yok (sütun kuralı) — sıfır harcama değildir',
  harcama: null, yogunlasma: null, kategoriler: null, egilim: null, basis: {},
}
/** Hesaplanan profil; dönem eğiliminde boş ay + önceki yıl yok (kural altında görünmeyen sipariş olabilir). */
const PROFIL_EGILIM = {
  company_id: 3, durum: 'hesaplandi',
  harcama: { try: 900, kalem: 3, kur_yok: 0, tutar_bos: 0, siparis: 2, tedarikci: 1 },
  yogunlasma: null, kategoriler: null,
  egilim: {
    aylar: [{ ay: '2026-01', harcama_try: 900, kalem: 3, kur_yok: 0 }, { ay: '2026-02', harcama_try: null, kalem: 0, kur_yok: 0 }],
    onceki_yil_verisi: false, tarihsiz_kalem: 0, donem: 'dönem (2 ay): 02.01.2026 – 27.02.2026', kural: 'uydurma',
  },
  basis: {},
}
/** Ş1 sınıfı çekmece metni: kural altında görünmeyen alım/sipariş yokluğu veri yetkisine bağlanır. */
const S1_CEKMECE = { ibare: /veri yetkinizde .*\(sütun kuralı\)/ }

EKRANLAR.push(
  {
    // T7B · Teklifler sekmesi kural altında: oran/sayaç/tablo YOK, tek veri yetkisi bildirimi ("teklif yok" değil)
    ad: 'Tedarikçi çekmecesi · Teklifler sekmesi (T7B)',
    yol: '/ozet?cekmece=tedarikci:7:teklifler',
    yanit: { ...TEDARIKCI, '/api/suppliers/7/teklifler': TEKLIF_KD, '/api/suppliers/7/fiyat-endeksi': ENDEKS_VERI_YOK },
    bolumler: () => cekmecede('.dui-notice, .dui-empty-state').filter((e) => /kapsamıyor/.test(e.textContent ?? '')),
    ek: (b) => {
      expect(b).toHaveLength(1)
      expect(screen.queryByTestId('teklif-ozet')).toBeNull()
      expect(screen.queryByRole('radiogroup', { name: 'Sonuç süzgeci' })).toBeNull()
      expect(screen.queryByText('Bu tedarikçiden teklif yok')).toBeNull()
    },
  },
  {
    // T7B · Özet zenginlik: teklif dayanaklı iki blok kapsam dışı ibaresi; sipariş dayanaklı iki blok sayı çizer
    ad: 'Tedarikçi çekmecesi · Özet zenginlik blokları (T7B)',
    yol: '/ozet?cekmece=tedarikci:7:fiyat', // Tur 36-C: zenginlik (fiyat davranışı) Fiyat sekmesinde
    yanit: { ...TEDARIKCI, '/api/suppliers/7/zenginlik': ZENGINLIK_KD },
    bolumler: () => cekmecede('[data-testid="zenginlik"] [data-state="kapsam_disi"]').map((x) => x.closest('section.dui-card')).filter((x): x is Element => x !== null),
    ek: (b) => {
      expect(b.map((k) => k.querySelector('h2')?.textContent)).toEqual(['Elenme farkı', 'Teklif → sipariş fiyatı'])
      // Tur 36-C: cüzdan payı Ürünler › Ne alıyoruz'a taşındı (K5) → Fiyat sekmesinde yalnız kardeş fiyat hesaplandı
      expect(cekmecede('[data-testid="zenginlik"] [data-state="hesaplandi"]')).toHaveLength(1)
    },
  },
  {
    // T7C · Süreç sekmesi: bağlı talep kural altında "bu siparişe bağlı değil" demez
    ad: 'Sipariş çekmecesi · Süreç sekmesi talep satırı (T7C)',
    yol: '/ozet?cekmece=siparis:123:surec',
    yanit: SIPARIS,
    bolumler: () => cekmecede('p').filter((p) => /^\s*Talep:/.test(p.textContent ?? '')),
    ibare: /talep kayıtları veri yetkinizin dışında/,
    yasak: [...YASAK, /bağlı değil/],
    ek: (b) => expect(b).toHaveLength(1),
  },
  {
    // T7C · Firma profili: görünür sipariş yoksa sunucunun kurallı nedeni aynen (genel "veri yok" ile değiştirilmez)
    ad: 'Firma çekmecesi · firma profili veri yok (T7C)',
    yol: '/ozet?cekmece=firma:3:ozet',
    yanit: { '/api/icgoru/firma/3/profil': PROFIL_VERI_YOK },
    bolumler: () => cekmecede('.dui-notice, .dui-empty-state').filter((e) => /Kategori, yoğunlaşma ve eğilim hesaplanamaz/.test(e.textContent ?? '')),
    ibare: /veri yetkinizde bu firmanın siparişi yok \(sütun kuralı\)/,
    yasak: [/(?<!veri yetkinizde )bu firmanın siparişi yok/, /firmada veri yok/],
  },  {
    // T8C · Teklif kapsam dışı: bildirim yalnız teklif bölümünü kapatır; SİPARİŞ dayanaklı fiyat endeksi görünür kalır
    // ve alım görünmüyorsa yokluğu veri yetkisine bağlar
    ad: 'Tedarikçi çekmecesi · Teklifler sekmesi kapsam dışı, fiyat endeksi görünür (T8C, Ş1)',
    yol: '/ozet?cekmece=tedarikci:7:teklifler',
    yanit: { ...TEDARIKCI, '/api/suppliers/7/teklifler': TEKLIF_KD, '/api/suppliers/7/fiyat-endeksi': ENDEKS_VERI_YOK },
    bolumler: () => cekmeceKarti('Fiyat endeksi'),
    ...S1_CEKMECE,
    yasak: [/alım bulunmadı/],
    ek: (b) => {
      expect(b).toHaveLength(1)
      expect(cekmecede('.dui-notice, .dui-empty-state').filter((e) => /kapsamıyor/.test(e.textContent ?? ''))).toHaveLength(1)
      expect(screen.queryByTestId('teklif-ozet')).toBeNull()
    },
  },
  {
    // T8C (T8A İ1) · Ş1 web metni: teklif kapsam içi, kural altında fiyatlı alım görünmüyor → "alım bulunmadı" değil
    // Tur 79: teklif kapsam içiyken Teklifler sekmesi satır listesi; fiyat endeksi Fiyat sekmesinde
    ad: 'Tedarikçi çekmecesi · Fiyat sekmesi fiyat endeksi, alım görünmüyor (T7B, Ş1)',
    yol: '/ozet?cekmece=tedarikci:7:fiyat',
    yanit: { ...TEDARIKCI, '/api/auth/me': KURALLI_TEKLIF_ACIK, '/api/suppliers/7/teklifler': TEKLIF_DOLU, '/api/suppliers/7/fiyat-endeksi': ENDEKS_VERI_YOK },
    bolumler: () => cekmeceKarti('Fiyat endeksi'),
    ...S1_CEKMECE,
    yasak: [/alım bulunmadı/],
  },
  {
    // T8C (T8A İ2) · Ş1 SUNUCU metni (analiz_ekranlari.tedarikci_zenginlik kardes/cuzdan_payi `neden`, `_siparis_yok`)
    ad: 'Tedarikçi çekmecesi · Özet zenginlik, alım görünmüyor (T7B, Ş1)',
    yol: '/ozet?cekmece=tedarikci:7:fiyat', // Tur 36-C: zenginlik (fiyat davranışı) Fiyat sekmesinde
    yanit: { ...TEDARIKCI, '/api/suppliers/7/zenginlik': ZENGINLIK_ALIMSIZ },
    bolumler: () => cekmecede('[data-testid="zenginlik"] [data-state="hesaplanamaz"]').map((x) => x.closest('section.dui-card')).filter((x): x is Element => x !== null),
    ...S1_CEKMECE,
    yasak: [/(?<!veri yetkinizde )dönemde (bu tedarikçiden|TL tutarı bilinen) alım yok/],
    ek: (b) => expect(b).toHaveLength(1), // kardeş (cüzdan payı Ürünler sekmesinde — aşağıdaki satır)
  },
  {
    // Tur 36-C · cüzdan payı "Ne alıyoruz" bloğunda: alım görünmüyorsa yokluk veri yetkisine bağlanır (Ş1)
    ad: 'Tedarikçi çekmecesi · Ürünler › Ne alıyoruz, alım görünmüyor (36-C, Ş1)',
    yol: '/ozet?cekmece=tedarikci:7:urunler',
    yanit: { ...TEDARIKCI, '/api/suppliers/7/zenginlik': ZENGINLIK_ALIMSIZ },
    bolumler: () => cekmecede('[data-testid="ne-aliyoruz"] [data-state="hesaplanamaz"]').map((x) => x.closest('section.dui-card')).filter((x): x is Element => x !== null),
    ...S1_CEKMECE,
    yasak: [/(?<!veri yetkinizde )dönemde TL tutarı bilinen alım yok/],
    ek: (b) => expect(b).toHaveLength(1),
  },
  {
    // T8C (T8A İ3) · Ş1 web metni (FirmaProfil Egilim): önceki yıl ve boş ay yokluğu veri yetkisine bağlanır
    ad: 'Firma çekmecesi · dönem eğilimi, boş ay + önceki yıl (T7C, Ş1)',
    yol: '/ozet?cekmece=firma:3:egilim', // Tur 36-C: dönem eğilimi Eğilim sekmesinde
    yanit: { '/api/icgoru/firma/3/profil': PROFIL_EGILIM },
    bolumler: () => cekmeceKarti('Dönem eğilimi'),
    ...S1_CEKMECE,
    yasak: [/(?<!veri yetkinizde )önceki yıl verisi yok/i, /(?<!veri yetkinizde )kalem yok/],
    ek: (b) => {
      // boş ayın açıklaması title özniteliğinde (metin düğümü değil; EKRANLAR yalnız metni tarar) — ayrıca taranır
      const t = b.flatMap((k) => [...k.querySelectorAll('[title]')].map((x) => x.getAttribute('title') ?? '')).join(' | ')
      expect(t).toMatch(/veri yetkinizde kalem yok \(sütun kuralı\)/)
      expect(t).not.toMatch(/(?<!veri yetkinizde )kalem yok/)
    },
  },
)

const ekran = (telefon: boolean) =>
  vi.stubGlobal('matchMedia', (q: string) => ({
    matches: telefon ? q === '(max-width: 767px)' || q === '(max-width: 1279px)' : false,
    media: q,
    addEventListener: () => {},
    removeEventListener: () => {},
  }))
beforeEach(() => ekran(false))
afterEach(() => vi.unstubAllGlobals())

describe('WEB DETEKTÖRÜ · sütun kuralı altında kapsam dışı veri "yok / gerekli / yükle / eklenirse" okunmaz', () => {
  it.each(EKRANLAR.map((e) => [e.ad, e] as const))('%s', async (_ad, e) => {
    ekran(e.telefon === true)
    kuralliSunucu(e.yanit)
    renderApp(e.yol)
    // Sunucu yanıtı çizilene kadar bekle: bölümler bulunur ve kapsam dışı ibaresi taşır
    await waitFor(() => {
      const b = e.bolumler()
      expect(b.length, `${e.ad}: kapsam dışı bölüm bulunamadı`).toBeGreaterThan(0)
      for (const x of b) expect(metin(x)).toMatch(e.ibare ?? KAPSAM_IBARE)
    })
    const bolumler = e.bolumler()
    for (const x of bolumler) expect(x).toBeVisible()
    expect(bolumler.flatMap((x) => ihlaller(x, e.yasak)), `${e.ad}: kapsam dışı bölümde yasak kalıp`).toEqual([])
    if (e.ekGorunur) expect(screen.getByTestId('karar-cumlesi')).toHaveTextContent(e.ekGorunur)
    e.ek?.(bolumler)
    // Süzgeç çubuğu (Ş1): kural altında "N firmada veri yok" değil, veri yetkisine bağlı ifade
    await waitFor(() => expect(firmaYok().length).toBeGreaterThan(0))
    // çekmece içi (tek firmanın "bu firmanın siparişi yok" metni) kendi kaydında ölçülür; burada sayfa çipleri
    for (const x of firmaYok().filter((y) => !y.closest('.dui-drawer')))
      expect(metin(x)).toMatch(/veri yetkinizde 2 firmanın siparişi yok \(sütun kuralı\)/)
  })
})

describe('kuralsız izleyici: davranış aynı', () => {
  it('süzgeç çubuğu eski metni taşır; portföy kazanım boşsa "Yeterli teklif yok" (gerçek yokluk)', async () => {
    const kuralsiz = { ...KURALLI, veri_yetkisi: [], veri_yetkisi_kapsam_disi: [] }
    const bos = { ...PORTFOY, kazanim: { satirlar: [], tedarikci: 0, hic_kazanamayan: 0, esik_ustu: 0, min_talep: 10, esik_pct: 20, teklif_satiri: 5, kural: 'kazanım' } }
    mockServer((url) => {
      if (url.pathname === '/api/auth/me') return { status: 200, body: kuralsiz }
      if (url.pathname === '/api/analytics/companies') return { status: 200, body: FIRMALAR, headers: { 'x-basis': asciiJson({ companies_without_items: 2 }) } }
      if (url.pathname === '/api/analiz/portfoy') return { status: 200, body: bos }
      return undefined
    })
    renderApp('/analizler/tedarikci-portfoyu')
    expect(await screen.findByText('kısmi veri · 2 firmada veri yok')).toBeInTheDocument()
    expect(await screen.findByText('Yeterli teklif yok')).toBeInTheDocument()
    expect(screen.queryByText(/kapsamıyor/)).toBeNull()
  })

  it('Bulgular ailesi: üyelerin hepsi hesaplanmış ve açık bulgu 0 ise "açık bulgu yok" (gerçek yokluk)', () => {
    const v = parseBulgular({ ...BULGULAR, items: [bulgu('a', 'kontrol', 'temiz', 0), bulgu('b', 'kontrol', 'bulgu', 10)].map((x, i) => (i ? { ...x, durum: 'kapatildi' } : x)), basis: {} })!
    expect(aileOzeti(v.items, ['kontrol'])).toEqual({ tutarlar: [], eksik: [], bos: 'açık bulgu yok' })
    const k = parseBulgular({ ...BULGULAR, basis: {} })!
    expect(aileOzeti(k.items, ['maruz'])).toEqual({ tutarlar: [5_000_000], eksik: [], bos: null })
    expect(aileOzeti(k.items, ['firsat']).bos).toBeNull()      // hesaplanan üye yok: yokluk iddiası hiç kurulmaz
  })
})
