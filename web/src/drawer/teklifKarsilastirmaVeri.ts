/**
 * Tur 30-B (Mesaj 20) — sipariş çekmecesi › Teklifler › "Karşılaştırmayı göster" pop-up'ının verisi ve durumu.
 * Sayılar (TL karşılığı, en düşük, sıra, seçilene göre, kur durumu) SUNUCUDAN: /api/orders/{id}/teklif-karsilastirma
 * (app/services/analytics/teklif_karsilastirma.py). Burada yalnız okuma + biçim; hesap YOK.
 */
import { useSyncExternalStore } from 'react'
import { fmtAnlamli, fmtDec, fmtInt, isNum, katla, neededDigits } from '../ui'

export type KurDurumu = 'gecerli' | 'yok' | 'supheli'

export interface TkSutun {
  anahtar: string
  tedarikciId: number | null
  tedarikci: string | null
  paraBirimi: string
  paraBirimiHam: string | null
  yerel: boolean
  /** TL karşılığı kullanılabilir mi (teklif kuru sorunlu ama sipariş günü kuru varsa 'gecerli') */
  kurDurumu: KurDurumu
  /** Tur 91-E: teklifin KENDİ kurunun durumu (bilgi; kıyasta sipariş günü kuru kullanılmış olabilir) */
  teklifKurDurumu: KurDurumu
  /** Tur 91-E: teklifin KENDİ geçerli kuru (bilgi) — kıyasta kullanılan kur `kiyasKur*` */
  kur: number | null
  kurEnAz: number | null
  kurEnCok: number | null
  /** Tur 91-E: TL karşılığında (kıyasta) kullanılan kur — sipariş günü kuru → teklifin kendi kuru (sunucu kararı) */
  kiyasKur: number | null
  kiyasKurEnAz: number | null
  kiyasKurEnCok: number | null
  medyanKur: number | null
  sorunluKur: number | null
  siparisKuru: number | null
  kurFarkli: boolean
  /** Tur 91-B/91-E: kıyasta kullanılan kur nereden — 'siparis' sipariş günü kuru (ilk tercih), 'teklif' teklifin kendi kuru
   *  (sipariş günü kuru yoksa), 'karisik' ikisi birden (sunucu: TEK kur önceliği); yerel/kur yok = null */
  kurKaynagi: 'teklif' | 'siparis' | 'karisik' | null
  secilen: boolean
  enDusukSutun: boolean
  teklifVerilenKalem: number
  eksikKalem: number
  toplam: number | null
  toplamTl: number | null
  enDusukKalem: number
  termineUyan: number | null
  terminBilinen: number
  odemeVadesi: number | null
  secileneGore: number | null
  secileneGoreKalem: number | null
  /** m29a (Mesaj 29 §2.1): sütunun ticari şartları — kalemlerde tek değer yoksa null + `ticariSartKarisik` */
  ticariSartlar: TkTicariSart
  ticariSartKarisik: string[]
  /** T83-C: sütunun (mal) kalemlerinde teslim günü dağılımı (gün artan) + payda (teklif verilen mal kalemi) */
  teslimGunuDagilim: { gun: number; kalem: number }[]
  teslimGunuKalem: number
  toplamMaliyet: number | null
  toplamMaliyetNotu: string | null
  nakliyeBedeli: number | null
  sartFarki: string | null
  secileneGoreToplamMaliyet: number | null
  secileneGoreToplamMaliyetNotu: string | null
  enUcuzToplamSutun: boolean
}
export interface TkTicariSart {
  yuklemeTipi: string | null
  odemeKosulu: string | null
  teslimGunu: number | null
  gecerlilikTarihi: string | null
}
/** Sunucunun ticari şart özeti (başlık etiketleri, üst cümle, "Sırala: Toplam maliyet") — arayüz seçmez, okur. */
export interface TkTicariOzet {
  enUcuzFiyat: string | null
  enUcuzToplam: string | null
  durum: 'ayni' | 'ayrisiyor' | 'karsilastirilamaz' | null
  sutun: number
  yuklemeTipiBilinen: number
  nakliyeBedeliBilinen: number
  nakliyeBedeliGereken: number
  teslimGunuBilinen: number
  toplamMaliyetBilinen: number
  toplamMaliyetSira: string[]
  kural: string | null
}
export interface TkHucre {
  birimFiyat: number | null
  paraBirimi: string
  /** Tur 91-E: teklifin KENDİ kuru (dökümdeki değer, bilgi) */
  kur: number | null
  /** Tur 91-E: bu hücrenin TL karşılığında kullanılan kur ve notu ("kıyas kuru 37,50 (sipariş günü kuru)") */
  kiyasKuru: number | null
  kurNotu: string | null
  tlBirim: number | null
  tutar: number | null
  tlTutar: number | null
  teklifMiktari: number | null
  miktarFarkli: boolean
  tarih: string | null
  adet: number
  termin: string | null
  terminGecikmeGun: number | null
  /** T83-C: bu kalemin teklifindeki teslim günü (hangi kalemde kaç gün; "0" bilinmiyor = null) */
  teslimGunu: number | null
  sonAlimaGorePct: number | null
  /** Tur 91-B: son alım başka para biriminde — yüzde TL karşılıklarıyla */
  sonAlimaGoreTl: boolean
  /** karar 2026-10-04: seçilen (en yeni GEÇERLİ) tekliften daha yeni ama fiyatsız (0/boş) teklif sayısı */
  dahaYeniFiyatsiz: number
}
export interface TkSonAlim {
  birimFiyat: number | null
  tarih: string | null
  paraBirimi: string | null
  miktar: number | null
  siparisId: number | null
}
export interface TkSatir {
  no: number
  kalemId: number
  kalem: string | null
  urunKodu: string | null
  miktar: number | null
  birim: string | null
  istenenTermin: string | null
  hucreler: Record<string, TkHucre>
  enDusuk: string[]
  sonAlim: TkSonAlim | null
}
export interface TkFark {
  kalemId: number
  no: number
  kalem: string | null
  enDusukSutun: string
  enDusukTl: number
  secilenTl: number
  farkTl: number
}
export interface TeklifKarsilastirma {
  siparisNo: string | null
  siparisKuru: number | null
  siparisPb: string | null
  teklifSayisi: number
  kalemSayisi: number
  karsilastirilabilir: number
  neden: string | null
  tumYerel: boolean
  terminVar: boolean
  sutunlar: TkSutun[]
  satirlar: TkSatir[]
  enBuyukFark: TkFark[]
  kural: Record<string, string>
  kurSupheKat: number | null
  ticariOzet: TkTicariOzet
  toplamMaliyetKurali: string | null
}

type O = Record<string, unknown>
const obj = (v: unknown): O => (v && typeof v === 'object' ? (v as O) : {})
const num = (v: unknown): number | null => (isNum(v) ? v : null)
const str = (v: unknown): string | null => (typeof v === 'string' && v !== '' ? v : null)
const arr = (v: unknown): unknown[] => (Array.isArray(v) ? v : [])

function sutun(v: unknown): TkSutun {
  const c = obj(v)
  const d = c.kur_durumu
  return {
    anahtar: String(c.anahtar ?? ''),
    tedarikciId: num(c.tedarikci_id),
    tedarikci: str(c.tedarikci),
    paraBirimi: String(c.para_birimi ?? ''),
    paraBirimiHam: str(c.para_birimi_ham),
    yerel: c.yerel === true,
    kurDurumu: d === 'yok' || d === 'supheli' ? d : 'gecerli',
    teklifKurDurumu: c.teklif_kur_durumu === 'yok' || c.teklif_kur_durumu === 'supheli' ? c.teklif_kur_durumu : 'gecerli',
    kur: num(c.kur),
    kurEnAz: num(c.kur_en_az),
    kurEnCok: num(c.kur_en_cok),
    kiyasKur: num(c.kiyas_kur),
    kiyasKurEnAz: num(c.kiyas_kur_en_az),
    kiyasKurEnCok: num(c.kiyas_kur_en_cok),
    medyanKur: num(c.medyan_kur),
    sorunluKur: num(c.sorunlu_kur),
    siparisKuru: num(c.siparis_kuru),
    kurFarkli: c.kur_farkli === true,
    kurKaynagi: c.kur_kaynagi === 'teklif' || c.kur_kaynagi === 'siparis' || c.kur_kaynagi === 'karisik' ? c.kur_kaynagi : null,
    secilen: c.secilen === true,
    enDusukSutun: c.en_dusuk_sutun === true,
    teklifVerilenKalem: num(c.teklif_verilen_kalem) ?? 0,
    eksikKalem: num(c.eksik_kalem) ?? 0,
    toplam: num(c.toplam),
    toplamTl: num(c.toplam_tl),
    enDusukKalem: num(c.en_dusuk_kalem) ?? 0,
    termineUyan: num(c.termine_uyan),
    terminBilinen: num(c.termin_bilinen) ?? 0,
    odemeVadesi: num(c.odeme_vadesi),
    secileneGore: num(c.secilene_gore),
    secileneGoreKalem: num(c.secilene_gore_kalem),
    ticariSartlar: ticariSart(c.ticari_sartlar),
    ticariSartKarisik: arr(c.ticari_sart_karisik).map(String),
    teslimGunuDagilim: arr(c.teslim_gunu_dagilim).flatMap((x) => {
      const o = x as Record<string, unknown>
      const gun = num(o?.gun)
      const kalem = num(o?.kalem)
      return gun === null || kalem === null ? [] : [{ gun, kalem }]
    }),
    teslimGunuKalem: num(c.teslim_gunu_kalem) ?? 0,
    toplamMaliyet: num(c.toplam_maliyet),
    toplamMaliyetNotu: str(c.toplam_maliyet_notu),
    nakliyeBedeli: num(c.nakliye_bedeli),
    sartFarki: str(c.sart_farki),
    secileneGoreToplamMaliyet: num(c.secilene_gore_toplam_maliyet),
    secileneGoreToplamMaliyetNotu: str(c.secilene_gore_toplam_maliyet_notu),
    enUcuzToplamSutun: c.en_ucuz_toplam_sutun === true,
  }
}

export function ticariSart(v: unknown): TkTicariSart {
  const t = obj(v)
  return { yuklemeTipi: str(t.yukleme_tipi), odemeKosulu: str(t.odeme_kosulu), teslimGunu: num(t.teslim_gunu), gecerlilikTarihi: str(t.gecerlilik_tarihi) }
}

function ticariOzet(v: unknown): TkTicariOzet {
  const o = obj(v)
  const d = o.durum
  return {
    enUcuzFiyat: str(o.en_ucuz_fiyat),
    enUcuzToplam: str(o.en_ucuz_toplam),
    durum: d === 'ayni' || d === 'ayrisiyor' || d === 'karsilastirilamaz' ? d : null,
    sutun: num(o.sutun) ?? 0,
    yuklemeTipiBilinen: num(o.yukleme_tipi_bilinen) ?? 0,
    nakliyeBedeliBilinen: num(o.nakliye_bedeli_bilinen) ?? 0,
    nakliyeBedeliGereken: num(o.nakliye_bedeli_gereken) ?? 0,
    teslimGunuBilinen: num(o.teslim_gunu_bilinen) ?? 0,
    toplamMaliyetBilinen: num(o.toplam_maliyet_bilinen) ?? 0,
    toplamMaliyetSira: arr(o.toplam_maliyet_sira).map(String),
    kural: str(o.kural),
  }
}

function hucre(v: unknown): TkHucre {
  const h = obj(v)
  return {
    birimFiyat: num(h.birim_fiyat),
    paraBirimi: String(h.para_birimi ?? ''),
    kur: num(h.kur),
    kiyasKuru: num(h.kiyas_kuru),
    kurNotu: str(h.kur_notu),
    tlBirim: num(h.tl_birim),
    tutar: num(h.tutar),
    tlTutar: num(h.tl_tutar),
    teklifMiktari: num(h.teklif_miktari),
    miktarFarkli: h.miktar_farkli === true,
    tarih: str(h.tarih),
    adet: num(h.adet) ?? 1,
    termin: str(h.termin),
    terminGecikmeGun: num(h.termin_gecikme_gun),
    teslimGunu: num(obj(h.ticari_sartlar).teslim_gunu),
    sonAlimaGorePct: num(h.son_alima_gore_pct),
    sonAlimaGoreTl: h.son_alima_gore_tl === true,
    dahaYeniFiyatsiz: num(h.daha_yeni_fiyatsiz) ?? 0,
  }
}

/** Hücre notu: en yeni teklif fiyatsızsa (0/boş) gösterilen fiyat daha eski geçerli tekliften gelir — sunucu seçer. */
export function fiyatsizNotu(h: TkHucre): string | null {
  return h.dahaYeniFiyatsiz > 0 ? 'daha yeni teklif fiyatsız' : null
}

/** Sunucu yanıtı → tipli görünüm; okunamazsa null. Kapsam dışı (sütun kuralı) yanıtı da null döner. */
export function parseTeklifKarsilastirma(raw: unknown): TeklifKarsilastirma | null {
  const d = obj(raw)
  if (!Array.isArray(d.sutunlar) || !Array.isArray(d.satirlar)) return null
  const s = obj(d.siparis)
  const basis = obj(d.basis)
  return {
    siparisNo: str(s.siparis_no),
    siparisKuru: num(s.kur),
    siparisPb: str(s.para_birimi),
    teklifSayisi: num(d.teklif_sayisi) ?? 0,
    kalemSayisi: num(d.kalem_sayisi) ?? 0,
    karsilastirilabilir: num(d.karsilastirilabilir) ?? 0,
    neden: str(d.neden),
    tumYerel: d.tum_yerel === true,
    terminVar: d.termin_var === true,
    sutunlar: arr(d.sutunlar).map(sutun),
    satirlar: arr(d.satirlar).map((v) => {
      const r = obj(v)
      const sa = r.son_alim ? obj(r.son_alim) : null
      return {
        no: num(r.no) ?? 0,
        kalemId: num(r.kalem_id) ?? 0,
        kalem: str(r.kalem),
        urunKodu: str(r.urun_kodu),
        miktar: num(r.miktar),
        birim: str(r.birim),
        istenenTermin: str(r.istenen_termin),
        hucreler: Object.fromEntries(Object.entries(obj(r.hucreler)).map(([k, h]) => [k, hucre(h)])),
        enDusuk: arr(r.en_dusuk).map(String),
        sonAlim: sa
          ? { birimFiyat: num(sa.birim_fiyat), tarih: str(sa.tarih), paraBirimi: str(sa.para_birimi), miktar: num(sa.miktar), siparisId: num(sa.siparis_id) }
          : null,
      }
    }),
    enBuyukFark: arr(obj(d.analiz).en_buyuk_fark).map((v) => {
      const f = obj(v)
      return {
        kalemId: num(f.kalem_id) ?? 0,
        no: num(f.no) ?? 0,
        kalem: str(f.kalem),
        enDusukSutun: String(f.en_dusuk_sutun ?? ''),
        enDusukTl: num(f.en_dusuk_tl) ?? 0,
        secilenTl: num(f.secilen_tl) ?? 0,
        farkTl: num(f.fark_tl) ?? 0,
      }
    }),
    kural: Object.fromEntries(Object.entries(obj(basis.kural)).filter(([, v]) => typeof v === 'string')) as Record<string, string>,
    kurSupheKat: num(basis.kur_suphe_kat),
    ticariOzet: ticariOzet(d.ticari_ozet),
    toplamMaliyetKurali: str(basis.toplam_maliyet),
  }
}

// ── biçim (hesap yok) ─────────────────────────────────────────────────────────────────────────────────────────────
const EKSI = '−'

/** Birim fiyat: anlamlı basamak (fmtAnlamli; "17,50" · "0,454" · "0,000570"), tek başına okunurken ≤%0,5 hata. */
export function fiyatMetni(v: number | null): string | null {
  return isNum(v) ? fmtAnlamli(v, neededDigits([v], 6)) : null
}
export function kurMetni(v: number | null): string | null {
  return isNum(v) ? fmtDec(v, 4) : null
}
export function isaretliTl(v: number): string {
  return `${v > 0 ? '+' : v < 0 ? EKSI : ''}${fmtInt(Math.abs(v)) ?? ''} TL`
}

/** Sütun başlığının üst etiketi (sunucunun sırası/işaretinden). */
export function sutunEtiketi(c: TkSutun, tumYerel: boolean): string | null {
  if (c.enDusukSutun) return tumYerel ? 'En düşük · ortak kalemde' : 'En düşük · TL karşılığı'
  if (c.secilen) return 'Siparişte seçilen'
  return null
}

/** Başlıktaki kur ifadesi — Tur 91-E: teklifin KENDİ kuru (bilgi; kıyasta kullanılan kur ipucunda): "kur 38,5200" · birden
 *  çok kur "kur 38,5200–39,1000" · TL karşılığı yoksa "kur yok"/"kur şüpheli" · kendi kuru kullanılamaz ama TL karşılığı
 *  sipariş günü kuruyla hesaplandıysa "teklif kuru yok"/"teklif kuru şüpheli". */
export function kurIfadesi(c: TkSutun): string | null {
  if (c.yerel) return null
  if (c.kurDurumu === 'yok') return 'kur yok'
  if (c.kurDurumu === 'supheli') return 'kur şüpheli'
  if (c.kur !== null) return `kur ${kurMetni(c.kur)}`
  if (c.kurEnAz !== null && c.kurEnCok !== null) return `kur ${kurMetni(c.kurEnAz)}–${kurMetni(c.kurEnCok)}`
  if (c.teklifKurDurumu !== 'gecerli') return `teklif kuru ${c.teklifKurDurumu === 'yok' ? 'yok' : 'şüpheli'}`
  return null
}

/** Tur 91-E: kıyasta (TL karşılığında) kullanılan kur: tek değer ya da aralık; yoksa null. */
export function kiyasKurMetni(c: TkSutun): string | null {
  if (c.kiyasKur !== null) return kurMetni(c.kiyasKur)
  if (c.kiyasKurEnAz !== null && c.kiyasKurEnCok !== null) return `${kurMetni(c.kiyasKurEnAz)}–${kurMetni(c.kiyasKurEnCok)}`
  return null
}

const KUR_GUN = 'aynı firmanın aynı para birimli siparişleri, sipariş tarihine en yakın, en çok ±7 gün'
const KIYAS_KAYNAGI: Record<'teklif' | 'siparis' | 'karisik', string> = {
  siparis: `sipariş günü kuru: ${KUR_GUN}`,
  teklif: 'teklifin kendi kuru: o günlerde aynı para birimli sipariş yok',
  karisik: `kaleme göre sipariş günü kuru (${KUR_GUN}) ya da teklifin kendi kuru`,
}

/** Kur (i) metni — Tur 91-E kur kuralı (sunucu: metrikler.teklif_tl_kuru): TL karşılığı önce SİPARİŞ GÜNÜ kuruyla, o yoksa
 *  teklifin kendi kuruyla (kur denetiminden geçerse). Kıyasta kullanılan kur ve kaynağı; teklif kuru sorunluysa nedeni.
 *  Kıyas teklifin kendi geçerli kuruyla yapıldıysa açıklanacak şey yok → null. */
export function kurNotu(c: TkSutun, kat: number | null): string | null {
  if (c.yerel) return null
  const pb = c.paraBirimiHam ?? c.paraBirimi
  if (c.kurDurumu === 'gecerli') {
    const k = kiyasKurMetni(c)
    if (k === null || c.kurKaynagi === null) return null
    if (c.kurKaynagi === 'teklif' && c.teklifKurDurumu === 'gecerli') return null
    const kendi = c.kur !== null ? kurMetni(c.kur) : c.kurEnAz !== null && c.kurEnCok !== null ? `${kurMetni(c.kurEnAz)}–${kurMetni(c.kurEnCok)}` : null
    const ilk =
      c.teklifKurDurumu === 'gecerli'
        ? `Teklif kuru ${kendi ?? '—'} (bilgi). `
        : `${c.kurEnAz !== null ? 'Bazı tekliflerde kur' : 'Teklifte kur'} ${c.sorunluKur === null ? 'boş' : `${kurMetni(c.sorunluKur)} ${c.teklifKurDurumu === 'supheli' ? 'şüpheli' : 'geçersiz'}`}, kullanılmadı. `
    return `${ilk}TL karşılığı kıyas kuruyla ${k} hesaplandı (${KIYAS_KAYNAGI[c.kurKaynagi]}).`
  }
  const yok = 'Sipariş günü kuru da yok (aynı firmada aynı para birimli sipariş, ±7 gün).'
  if (c.kurDurumu === 'yok')
    return `${c.sorunluKur === null ? 'Teklifte kur değeri boş.' : `Teklifte kur ${kurMetni(c.sorunluKur)}: geçersiz.`} ${yok} TL karşılığı hesaplanmadı; sıralamaya ve en ucuz hesabına girmez.`
  const s = c.sorunluKur
  if (s !== null && s < 1) return `Kur ${kurMetni(s)}: ters girilmiş olabilir (1 TL = ${kurMetni(s)} ${pb}). ${yok} TL karşılığı hesaplanmadı; sıralamaya girmez.`
  return `Kur ${kurMetni(s) ?? '—'}: aynı para birimindeki teklif kurlarının ortancasından (${kurMetni(c.medyanKur) ?? '—'})${kat ? ` ${fmtInt(kat)} kattan` : ''} fazla sapıyor. ${yok} TL karşılığı hesaplanmadı; sıralamaya girmez.`
}

/** Alt toplam satırı "Toplam · TL karşılığı" hücresi. */
export function toplamMetni(c: TkSutun, tumYerel: boolean): string {
  if (c.kurDurumu !== 'gecerli') {
    const ad = c.kurDurumu === 'yok' ? 'kur yok' : 'kur şüpheli'
    return c.toplam === null ? ad : `${ad} · ${fmtInt(c.toplam)} ${c.paraBirimiHam ?? c.paraBirimi}`
  }
  if (c.toplamTl === null) return 'veri yok'
  return `${!c.yerel && !tumYerel ? '≈ ' : ''}${fmtInt(c.toplamTl)} TL`
}

/** "Seçilene göre" hücresi. */
export function secileneGoreMetni(c: TkSutun, secilenVar: boolean): string {
  if (c.secilen) return '—'
  if (c.kurDurumu !== 'gecerli') return 'sıralamaya girmez'
  if (!secilenVar) return 'seçilen teklif yok'
  if (c.secileneGore === null || c.secileneGoreKalem === null) return 'ortak kalem yok'
  return `${fmtInt(c.secileneGoreKalem)} kalemde ${isaretliTl(c.secileneGore)}`
}

// ── ticari şartlar (Mesaj 29 m29-teklif-sartlar; biçim, hesap yok) ───────────────────────────────────────────────
/** "Kime ait" TEK sözlük (2026-10-04): sunucudaki `nakliye.KIME_AIT` ile BİREBİR (eşitlik testi
 * tests/test_siparis_yukleme.py) — teklif, sipariş, pop-up, grup çekmecesi ve Analizler › Nakliye aynı metni kullanır. */
export const YUKLEME_TIPI_ADI: Record<string, string> = {
  nakliye_dahil: 'Nakliye dahil',
  nakliye_haric: 'Nakliye hariç',
  kendi_aracimiz: 'Kendi aracımız',
  kargo: 'Kargo',
  kargo_karsi_odemeli: 'Kargo (karşı ödemeli)',
}
export function yuklemeTipiAdi(v: string | null): string | null {
  return v === null ? null : (YUKLEME_TIPI_ADI[v] ?? v)
}
/** Toplam maliyet bilinmediğinde tutara eklenen ek ("214.200 + kargo"). */
const EK: Record<string, string> = { nakliye_haric: 'nakliye', kargo: 'kargo', kargo_karsi_odemeli: 'kargo', kendi_aracimiz: 'kendi aracımız' }

/** "Nakliye bedeli" hücresi: değer + küçük etiket (siparişten / teklifte); bilinmiyorsa `bos` metni. */
export function nakliyeBedeliMetni(c: TkSutun): { deger: string | null; alt: string | null; bos: string | null } {
  const yt = c.ticariSartlar.yuklemeTipi
  if (c.nakliyeBedeli !== null)
    return { deger: fmtInt(c.nakliyeBedeli), alt: c.toplamMaliyetNotu?.includes('teklifteki') ? 'teklifte' : 'siparişten', bos: null }
  if (yt === null) return { deger: null, alt: null, bos: c.ticariSartKarisik.includes('yukleme_tipi') ? 'kalemlerde farklı' : 'veri yok' }
  if (yt === 'nakliye_dahil') return { deger: null, alt: null, bos: 'dahil' }
  if (yt === 'kendi_aracimiz') return { deger: null, alt: null, bos: 'bizde · bedel yok' }
  return { deger: null, alt: null, bos: 'bilinmiyor' }
}

/** "Toplam maliyet" hücresi: biliniyorsa sayı; değilse "205.200 + nakliye" ya da sunucu notu. */
export function toplamMaliyetMetni(c: TkSutun): { deger: string | null; ek: string | null; not: string | null } {
  if (c.toplamMaliyet !== null) return { deger: fmtInt(c.toplamMaliyet), ek: null, not: null }
  const yt = c.ticariSartlar.yuklemeTipi
  const ek = yt !== null ? (EK[yt] ?? null) : null
  if (c.toplamTl !== null && ek && !c.ticariSartKarisik.includes('yukleme_tipi')) return { deger: fmtInt(c.toplamTl), ek: `+ ${ek}`, not: c.toplamMaliyetNotu }
  return { deger: null, ek: null, not: c.toplamMaliyetNotu ?? 'veri yok' }
}

/** "Toplam maliyet farkı · bilinen" hücresi. */
export function toplamMaliyetFarkiMetni(c: TkSutun, secilenVar: boolean): { deger: string | null; bos: string } {
  if (c.secilen) return { deger: null, bos: '0 · seçilen' }
  if (!secilenVar) return { deger: null, bos: 'seçilen teklif yok' }
  if (c.secileneGoreToplamMaliyet !== null) return { deger: isaretliTl(c.secileneGoreToplamMaliyet).replace(/ TL$/, ''), bos: '' }
  return { deger: null, bos: 'bilinmiyor' }
}

/** Ticari şart bloğu başlığındaki sayaç: "yükleme tipi 4 / 4 · nakliye bedeli 1 / 3 · teslim günü 1 / 4". */
export function ticariSayac(o: TkTicariOzet): string {
  const p = [`yükleme tipi ${fmtInt(o.yuklemeTipiBilinen)} / ${fmtInt(o.sutun)}`]
  if (o.nakliyeBedeliGereken > 0) p.push(`nakliye bedeli ${fmtInt(o.nakliyeBedeliBilinen)} / ${fmtInt(o.nakliyeBedeliGereken)}`)
  if (o.teslimGunuBilinen < o.sutun) p.push(`teslim günü ${fmtInt(o.teslimGunuBilinen)} / ${fmtInt(o.sutun)}`)
  return p.join(' · ')
}

/** Sütun başlığının etiketleri: ayrışmada "En ucuz fiyat" / "En ucuz toplam · bilinen" (tasarım karar 4), ayrıca seçilen. */
export function sutunEtiketleri(c: TkSutun, d: Pick<TeklifKarsilastirma, 'tumYerel' | 'ticariOzet'>): string[] {
  const o = d.ticariOzet
  const out: string[] = []
  if (o.durum === 'ayrisiyor' || o.durum === 'karsilastirilamaz') {
    if (o.enUcuzFiyat === c.anahtar) out.push('En ucuz fiyat')
    if (o.enUcuzToplam === c.anahtar) out.push('En ucuz toplam · bilinen')
    if (c.secilen) out.push('Siparişte seçilen')
    return out
  }
  const e = sutunEtiketi(c, d.tumYerel)
  if (e) out.push(e)
  return out
}

/** Sıralı sütunlar: "Birim fiyat" = sunucunun sırası; "Toplam maliyet" = sunucunun toplam maliyet sırası. */
export function siraliSutunlar(d: TeklifKarsilastirma, sira: 'fiyat' | 'toplam'): TkSutun[] {
  if (sira === 'fiyat' || d.ticariOzet.toplamMaliyetSira.length !== d.sutunlar.length) return d.sutunlar
  const m = new Map(d.sutunlar.map((c) => [c.anahtar, c]))
  return d.ticariOzet.toplamMaliyetSira.map((a) => m.get(a)).filter((c): c is TkSutun => c !== undefined)
}

/** Tablonun üstündeki tek cümle (tasarım karar 4): yalnız ayrışma ya da karşılaştırılamazlıkta; yoksa null. */
export function ticariCumle(d: TeklifKarsilastirma): { baslik: string; govde: string } | null {
  const o = d.ticariOzet
  const bul = (a: string | null) => d.sutunlar.find((c) => c.anahtar === a) ?? null
  const f = bul(o.enUcuzFiyat)
  const t = bul(o.enUcuzToplam)
  const ad = (c: TkSutun | null) => c?.tedarikci ?? '—'
  const yt = (c: TkSutun) => yuklemeTipiAdi(c.ticariSartlar.yuklemeTipi) ?? 'yükleme tipi yok'
  const bilinmeyen = d.sutunlar.filter((c) => c.kurDurumu === 'gecerli' && c.toplamMaliyet === null)
  const bilinmeyenMetni =
    bilinmeyen.length > 0 ? ` ${fmtInt(bilinmeyen.length)} teklifin toplam maliyeti bilinmiyor (${bilinmeyen.map((c) => `${ad(c)}: ${yt(c)}`).join(', ')}).` : ''
  if (o.durum === 'ayrisiyor' && f && t) {
    const bedel = f.nakliyeBedeli !== null ? `, nakliye bedeli ${fmtInt(f.nakliyeBedeli)} TL` : ''
    return {
      baslik: 'En ucuz fiyat, toplam maliyette en ucuz değil.',
      govde: `${ad(f)} fiyatta en ucuz; ${yt(f)}${bedel} → toplam ${fmtInt(f.toplamMaliyet)} TL. Bilinen toplamda en ucuz ${ad(t)}: ${fmtInt(t.toplamMaliyet)} TL, ${yt(t)}.${bilinmeyenMetni}`,
    }
  }
  if ((o.durum === 'karsilastirilamaz' || (o.durum === null && d.sutunlar.length > 1)) && bilinmeyen.length > 0)
    return {
      baslik: 'Toplam maliyet karşılaştırılamaz.',
      govde: `${f ? `Fiyatta en ucuz ${ad(f)}; toplam maliyeti bilinmiyor.` : ''}${bilinmeyenMetni} Teklif dökümünde nakliye bedeli sütunu yok; bedel yalnız seçilen siparişin nakliye kaleminden gelir.`.trim(),
    }
  return null
}

/** "10.000’den": fiyat başka miktar için verildiyse. */
export function miktarNotu(h: TkHucre): string | null {
  return h.miktarFarkli && h.teklifMiktari !== null ? `${fmtInt(h.teklifMiktari)}’den` : null
}

/** Kalem ara (Türkçe katlama; ad ve kod). */
export function satirSuz(satirlar: TkSatir[], q: string): TkSatir[] {
  const w = katla(q).split(/\s+/).filter(Boolean)
  if (w.length === 0) return satirlar
  return satirlar.filter((s) => {
    const t = katla(`${s.kalem ?? ''} ${s.urunKodu ?? ''}`)
    return w.every((x) => t.includes(x))
  })
}

/** "Karşılaştırmayı göster" düğmesi kapalı mı + tek satır neden (sunucudan). */
export function dugmeDurumu(d: TeklifKarsilastirma | null): { kapali: boolean; neden: string | null } {
  if (!d) return { kapali: true, neden: null }
  if (d.karsilastirilabilir < 2) return { kapali: true, neden: d.neden ?? 'Karşılaştırılabilir teklif 2’den az' }
  return { kapali: false, neden: null }
}

// ── pop-up durumu (açık / küçültülmüş; tek kopya) ─────────────────────────────────────────────────────────────────
export interface PopupDurumu {
  orderId: number
  etiket: string
  kucuk: boolean
}
let durum: PopupDurumu | null = null
let donus: HTMLElement | null = null
const dinleyiciler = new Set<() => void>()
const yay = (d: PopupDurumu | null) => {
  durum = d
  for (const f of dinleyiciler) f()
}
export const teklifPopup = {
  abone(f: () => void) {
    dinleyiciler.add(f)
    return () => {
      dinleyiciler.delete(f)
    }
  },
  durum: () => durum,
  donus: () => donus,
  ac(orderId: number, etiket: string, el: HTMLElement | null) {
    donus = el
    yay({ orderId, etiket, kucuk: false })
  },
  kucult() {
    if (durum) yay({ ...durum, kucuk: true })
  },
  geriAc() {
    if (durum) yay({ ...durum, kucuk: false })
  },
  kapat() {
    yay(null)
  },
}
export function useTeklifPopup(): PopupDurumu | null {
  return useSyncExternalStore(teklifPopup.abone, teklifPopup.durum, teklifPopup.durum)
}
