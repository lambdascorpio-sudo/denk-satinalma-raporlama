/**
 * Raporlar 2/3 (Mesaj 28) — soru kütüphanesi ve hazır rapor sayfasının saf mantığı.
 * Sözleşme: `GET /api/raporlar/katalog` → `konular` · `GET /api/raporlar/hazir/{id}` (docs/MIMARI.md "Hazır raporlar").
 * Yetki = YOKLUK: sunucunun döndürmediği rapor/konu burada da yoktur (yerel listeler sunucu listesiyle süzülür).
 */
import type { DrawerKind, DrawerRef } from '../../drawer/drawerState'
import { katla } from '../../ui/SearchSelect'
import { fmtAnlamli, fmtDate, fmtDec, fmtInt, fmtOne, fmtPct, fmtScaled } from '../../ui/format'
import { BOS_TANIM, fmtVade, tanimOku, type Katalog, type Tanim } from './veri'

type Obj = Record<string, unknown>
const obj = (v: unknown): Obj | null => (v && typeof v === 'object' && !Array.isArray(v) ? (v as Obj) : null)
const str = (v: unknown): string | null => (typeof v === 'string' && v !== '' ? v : null)
const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null)
const dizi = (v: unknown): unknown[] => (Array.isArray(v) ? v : [])

export interface HazirOzet {
  id: string
  konu: string
  soru: string
  aciklama: string
  /** gereken sütun hiç yüklenmemişse "Şu sütunu yükle: …"; rapor listede kalır */
  kilit: string | null
  /** "Kendin kur" köprüsü: rapor motoru tanımı (yoksa rapor düzenlenemez) */
  motor: Obj | null
  /** Tur 77: kapılı ikiz raporun kimliği ve motor varyantı; kapı kapalıyken sunucu göndermez */
  ikiz?: string | null
  motorVaryant?: Obj | null
}
export interface Konu {
  anahtar: string
  ad: string
  raporlar: HazirOzet[]
}

/** Katalogdaki `konular` (eski sunucuda alan yoksa boş liste — uydurma konu yok). Boş konu listeye girmez. */
export function konularOku(katalog: unknown): Konu[] {
  const o = obj(katalog)
  if (!o) return []
  return dizi(o.konular)
    .map(obj)
    .filter((k): k is Obj => k !== null)
    .map((k) => ({
      anahtar: String(k.anahtar ?? ''),
      ad: str(k.ad) ?? String(k.anahtar ?? ''),
      raporlar: dizi(k.raporlar)
        .map(obj)
        .filter((r): r is Obj => r !== null && typeof r.id === 'string')
        .map((r) => ({
          id: r.id as string,
          konu: String(r.konu ?? k.anahtar ?? ''),
          soru: String(r.soru ?? ''),
          aciklama: String(r.aciklama ?? ''),
          kilit: str(r.kilit),
          motor: obj(r.motor_tanimi),
          ikiz: str(r.ikiz),
          motorVaryant: obj(r.motor_varyant),
        })),
    }))
    .filter((k) => k.raporlar.length > 0)
}

export function tumRaporlar(konular: readonly Konu[]): HazirOzet[] {
  return konular.flatMap((k) => k.raporlar)
}

/** Mesaj 39 karar 2: konu çipi sayıları aramaya göre (0 olan çip yerinde, soluk). */
export function cipSayilari(konular: readonly Konu[], q: string): Record<string, number> {
  const bulunan = new Map(kutuphaneAra(konular, q).map((k) => [k.anahtar, k.raporlar.length]))
  return Object.fromEntries(konular.map((k) => [k.anahtar, bulunan.get(k.anahtar) ?? 0]))
}

/** Mesaj 39 karar 1: konuları N sütuna dengeli dağıtır (sırayla en kısa sütuna; konu başlığı bir satır sayılır).
 * `satirSiniri` verilirse (768: konu başına 3) yükseklik o sınırla hesaplanır. */
export function sutunlaraDagit<T extends { raporlar: readonly unknown[] }>(gruplar: readonly T[], n: number, satirSiniri?: number): T[][] {
  const sutun: T[][] = Array.from({ length: Math.max(1, n) }, () => [])
  const boy = sutun.map(() => 0)
  for (const g of gruplar) {
    const i = boy.indexOf(Math.min(...boy))
    sutun[i]?.push(g)
    const satir = satirSiniri !== undefined ? Math.min(satirSiniri, g.raporlar.length) + (g.raporlar.length > satirSiniri ? 1 : 0) : g.raporlar.length
    boy[i] = (boy[i] ?? 0) + satir + 1
  }
  return sutun
}

/** Arama: soru, açıklama ve konu adında, Türkçe harf katlamalı; her sözcük geçmeli. Boşalan konu düşer. */
export function kutuphaneAra(konular: readonly Konu[], q: string): Konu[] {
  const sozcukler = katla(q).split(/\s+/).filter(Boolean)
  if (!sozcukler.length) return [...konular]
  return konular
    .map((k) => ({
      ...k,
      raporlar: k.raporlar.filter((r) => {
        const metin = katla(`${r.soru} ${r.aciklama} ${k.ad}`)
        return sozcukler.every((s) => metin.includes(s))
      }),
    }))
    .filter((k) => k.raporlar.length > 0)
}

// ─── Son açılanlar + yıldızlılar (tarayıcıda, kullanıcıya özel; sunucu listesiyle süzülür) ──────────────────────
export const SON_ANAHTAR = 'denk-rapor-son'
export const YILDIZ_ANAHTAR = 'denk-rapor-yildiz'
export const SON_EN_COK = 5

export interface SonAcilan {
  id: string
  zaman: string
}

function oku(anahtar: string): unknown {
  try {
    return JSON.parse(window.localStorage.getItem(anahtar) ?? 'null') as unknown
  } catch {
    return null
  }
}
function yaz(anahtar: string, v: unknown) {
  try {
    window.localStorage.setItem(anahtar, JSON.stringify(v))
  } catch {
    /* depolama kapalı: liste tutulmaz, sayfa çalışır */
  }
}

export function sonAcilanlar(): SonAcilan[] {
  return dizi(oku(SON_ANAHTAR))
    .map(obj)
    .filter((x): x is Obj => x !== null && typeof x.id === 'string' && typeof x.zaman === 'string')
    .map((x) => ({ id: x.id as string, zaman: x.zaman as string }))
}
export function sonaEkle(id: string, zaman = new Date().toISOString()) {
  yaz(SON_ANAHTAR, [{ id, zaman }, ...sonAcilanlar().filter((s) => s.id !== id)].slice(0, 20))
}
export function yildizlar(): string[] {
  return dizi(oku(YILDIZ_ANAHTAR)).filter((x): x is string => typeof x === 'string')
}
export function yildizDegistir(id: string): string[] {
  const l = yildizlar()
  const yeni = l.includes(id) ? l.filter((x) => x !== id) : [...l, id]
  yaz(YILDIZ_ANAHTAR, yeni)
  return yeni
}

/** Yerel listeyi sunucunun bugün döndürdüğü raporlarla süzer (yetkisi kalkan rapor görünmez). */
export function gorunurSon(son: readonly SonAcilan[], konular: readonly Konu[], enCok = SON_EN_COK): { rapor: HazirOzet; zaman: string }[] {
  const harita = new Map(tumRaporlar(konular).map((r) => [r.id, r]))
  return son.flatMap((s) => {
    const r = harita.get(s.id)
    return r ? [{ rapor: r, zaman: s.zaman }] : []
  }).slice(0, enCok)
}
export function gorunurYildiz(ids: readonly string[], konular: readonly Konu[]): HazirOzet[] {
  const harita = new Map(tumRaporlar(konular).map((r) => [r.id, r]))
  return ids.flatMap((id) => {
    const r = harita.get(id)
    return r ? [r] : []
  })
}

// ─── Hazır rapor yanıtı ────────────────────────────────────────────────────────────────────────────────────────────
export interface HazirSayi {
  anahtar: string
  ad: string
  /** Tur 94-E: metin değerli sayı da var (en çok harcayan firma, son alım tarihi, para birimi başına tasarruf) */
  deger: number | string | null
  birim: string
  kural: string | null
  n: number | null
  neden: string | null
  /** Tur 88-P: değer varken sunucunun alt satırı (ör. oranın tabanı); yoksa kutunun alt satırı addaki parantezden */
  alt?: string | null
}
export interface HazirSutun {
  anahtar: string
  baslik: string
  /** Tur 45: kısa başlığın uzun açıklaması (başlık ipucu); yoksa null */
  aciklama?: string | null
  tur: string
  /** U43: sunucunun toplanabilirlik işareti (Excel'in formüllü Toplam'ı ile AYNI kural, raporlar.toplam_isaretle);
   *  işaret yoksa (eski sunucu) toplanmaz — istemci tahmin etmez */
  toplanir: boolean
  /** toplam bu sütunun değerine bağlı (para birimi / birim sütunu anahtarı); satırlarda tek değilse toplanmaz */
  toplamAyrac: string | null
  /** ayraç karışıkken Toplam hücresine yazılan metin (sunucudan; Excel ile aynı) */
  toplamKarisik: string | null
  /** Tur 46-C (Mesaj 35 karar 6): sütun grubu başlığı (sunucudan; grupsuz rapor null) */
  grup?: string | null
  /** Mesaj 37 karar 6 (Tur 48): sunucunun kısa adı (`kisa_ad`); yoksa istemci ilk iki kelimeyi alır, tam ad ipucunda */
  kisaAd?: string | null
  /** Mesaj 37 karar 4 (Tur 48): ekran sütun türü (`sutun_turu`: metin · kod · sayi · tutar · tarih · durum · not).
   *  `tur` veri biçimidir (text/int/money…) ve AYRIDIR; yoksa ekran türü `tur`dan türetilir. */
  sutunTuru?: string | null
  /** Tur 46-C (KAPI): ekranda ayrı sütun değil, bu anahtardaki sütunun hücresinde ("5 · olası 1", yalnız 0 değilse) */
  icinde?: string | null
  /** Tur 46-C: değer aynı satırdaki bu sütundan büyükse dikkat değeri (uyarı rengi + kalın) */
  dikkatUst?: string | null
}
/** Satırın varlık kimliği (sunucu: kaynak ekran ucunun satırındaki kimlik; kişi yalnız `ekip.kisi` izniyle). */
export interface HazirKayit {
  tur: string
  id: number | string
  rol: string | null
}
export interface HazirTablo {
  sutunlar: HazirSutun[]
  satirlar: Obj[]
  /** satirlar ile aynı sırada; varlık olmayan satır null */
  kayitlar: (HazirKayit | null)[]
  /** Varlık bağlantısı olan sütun (rapor satırı varlık değilse null) */
  kayitSutun: string | null
  /** Tur 63-H EK-H2: satırın çıkarma hedefi (raporun satır düzeyindeki kimlik; motor tanımlı hazır raporda) — yoksa null */
  haricHedefler?: (number | null)[]
  toplam: Obj | null
  satirSayisi: number
  kesildi: boolean
  /** Tur 46-C: kaynağın sıraladığı sütun (azalan) — başlıkta "↓", sütun kalın; bilinmiyorsa null */
  siraliSutun?: string | null
  /** Tur 50-A: sunucu sayfası (offset/limit verilince) — `satir` sayfalanan listenin TÜM satır sayısı; yoksa null (tümü geldi) */
  sayfa?: { offset: number; limit: number; satir: number } | null
  /** Tur 50-A: Toplam satırının ham değerleri TÜM satırlardan (sayfalı yanıtta; biçim `raporToplamiHam`) */
  sutunToplami?: Record<string, SutunToplami> | null
}
export interface SutunToplami {
  deger: number | null
  ayrac: string | null
  karisik: string | null
}
export interface HazirDayanak {
  kayit: number | null
  kurYok: number | null
  veriYok: { anahtar: string; ad: string; neden: string }[]
  kapsamNotu: string | null
  notlar: string[]
  uygulanmayan: string[]
}
export interface HazirSonuc {
  id: string
  konu: string
  soru: string
  aciklama: string
  cevap: string
  sayilar: HazirSayi[]
  tablo: HazirTablo | null
  /** degerTuru: değer sütununun türü (tablo hücresiyle AYNI biçim) */
  grafik: { tur: 'cubuk' | 'cizgi'; seri: { etiket: string; deger: number | null }[]; degerTuru: string } | null
  dayanak: HazirDayanak
  motor: Obj | null
  /** Tur 77: kapı kapalıyken üçü de yanıtta yok */
  ikiz?: string | null
  motorVaryant?: Obj | null
  motorVaryantNotu?: string | null
  kilit: string | null
  /** Tur 40: rapor tarih aralığı (bas–bit) alır mı — sunucu söyler (tüm kaynak uçları aralığı uyguluyorsa). */
  aralik?: boolean  /** Tur 41 P: raporun parametreleri (ad, değer) — sunucunun okuduğu hâliyle; Excel Dayanak sayfasında da aynısı */
  parametreler?: { ad: string; deger: string }[]
  /** Tur 46-C ek iş: dönem özeti sıralama seçenekleri (kapsamdaki birimler / para birimleri ürün sayısıyla) */
  siraSecenekleri?: SiraSecenekleri | null
}
export interface SiraSecenekleri {
  sira: string
  birim: string | null
  paraBirimi: string | null
  birimler: { deger: string; urun: number }[]
  paraBirimleri: { deger: string; urun: number }[]
}
const secenekListesi = (v: unknown) =>
  dizi(v)
    .map(obj)
    .filter((x): x is Obj => x !== null && typeof x.deger === 'string')
    .map((x) => ({ deger: x.deger as string, urun: num(x.urun) ?? 0 }))
function siraSecenekOku(v: unknown): SiraSecenekleri | null {
  const o = obj(v)
  if (!o || typeof o.sira !== 'string') return null
  return { sira: o.sira, birim: str(o.birim), paraBirimi: str(o.para_birimi), birimler: secenekListesi(o.birimler), paraBirimleri: secenekListesi(o.para_birimleri) }
}

export const SAYI_EN_COK = 6

function kayitOku(v: unknown): HazirKayit | null {
  const k = obj(v)
  if (!k || typeof k.tur !== 'string') return null
  const id = typeof k.id === 'number' && Number.isFinite(k.id) ? k.id : str(k.id)
  return id === null ? null : { tur: k.tur, id, rol: str(k.rol) }
}

export function hazirOku(v: unknown): HazirSonuc | null {
  const o = obj(v)
  if (!o || typeof o.id !== 'string') return null
  const t = obj(o.tablo)
  const g = obj(o.grafik)
  const d = obj(o.dayanak) ?? {}
  return {
    id: o.id,
    konu: String(o.konu ?? ''),
    soru: String(o.soru ?? ''),
    aciklama: String(o.aciklama ?? ''),
    cevap: String(o.cevap ?? ''),
    sayilar: dizi(o.sayilar)
      .map(obj)
      .filter((s): s is Obj => s !== null)
      .slice(0, SAYI_EN_COK)
      .map((s) => ({
        anahtar: String(s.anahtar ?? ''),
        ad: String(s.ad ?? ''),
        deger: typeof s.deger === 'string' && s.deger.trim() ? s.deger : num(s.deger),
        birim: String(s.birim ?? ''),
        kural: str(s.kural),
        n: num(s.n),
        neden: str(s.neden),
        ...(str(s.alt) ? { alt: str(s.alt) } : {}),
      })),
    tablo: t
      ? {
          sutunlar: dizi(t.sutunlar)
            .map(obj)
            .filter((c): c is Obj => c !== null)
            .map((c) => ({
              anahtar: String(c.anahtar ?? ''),
              baslik: String(c.baslik ?? ''),
              aciklama: str(c.aciklama),
              tur: String(c.tur ?? 'text'),
              toplanir: c.toplanir === true,
              toplamAyrac: str(c.toplam_ayrac),
              toplamKarisik: str(c.toplam_karisik),
              // null = sunucu grup vermedi (karar 6: başlıksız son grup) · "" = bilerek başlıksız grup · metin = başlıklı
              grup: typeof c.grup === 'string' ? c.grup : null,
              ...(str(c.kisa_ad) ? { kisaAd: str(c.kisa_ad) } : {}),
              ...(str(c.sutun_turu) ? { sutunTuru: str(c.sutun_turu) } : {}),
              icinde: str(c.icinde),
              dikkatUst: str(c.dikkat_ust),
            })),
          satirlar: dizi(t.satirlar).map(obj).filter((r): r is Obj => r !== null),
          kayitlar: dizi(t.satirlar)
            .map(obj)
            .filter((r): r is Obj => r !== null)
            .map((r) => kayitOku(r.kayit)),
          haricHedefler: dizi(t.satirlar)
            .map(obj)
            .filter((r): r is Obj => r !== null)
            .map((r) => {
              const h = num(r.haric_hedef)
              return h !== null && Number.isInteger(h) && h > 0 ? h : null
            }),
          kayitSutun: str(t.kayit_sutun),
          toplam: obj(t.toplam),
          satirSayisi: num(t.satir_sayisi) ?? dizi(t.satirlar).length,
          kesildi: t.kesildi === true,
          siraliSutun: str(t.sirali_sutun),
          sayfa: sayfaOku(t.sayfa),
          sutunToplami: sutunToplamiOku(t.sutun_toplami),
        }
      : null,
    grafik:
      g && (g.tur === 'cubuk' || g.tur === 'cizgi')
        ? {
            tur: g.tur,
            seri: dizi(g.seri)
              .map(obj)
              .filter((x): x is Obj => x !== null)
              .map((x) => ({ etiket: String(x.etiket ?? '—'), deger: num(x.deger) })),
            degerTuru: str(g.deger_turu) ?? 'num',
          }
        : null,
    dayanak: {
      kayit: num(d.kayit),
      kurYok: num(d.kur_yok),
      veriYok: dizi(d.veri_yok)
        .map(obj)
        .filter((x): x is Obj => x !== null)
        .map((x) => ({ anahtar: String(x.anahtar ?? ''), ad: String(x.ad ?? ''), neden: String(x.neden ?? 'veri yok') })),
      kapsamNotu: str(d.kapsam_notu),
      notlar: dizi(d.notlar).filter((x): x is string => typeof x === 'string'),
      uygulanmayan: dizi(d.uygulanmayan_suzgecler).map((x) => (typeof x === 'string' ? x : String(obj(x)?.alan ?? obj(x)?.metin ?? ''))).filter(Boolean),
    },
    motor: obj(o.motor_tanimi),
    ikiz: str(o.ikiz),
    motorVaryant: obj(o.motor_varyant),
    motorVaryantNotu: str(o.motor_varyant_notu),
    kilit: str(o.kilit),
    aralik: o.aralik === true,
    parametreler: dizi(o.parametreler)
      .map(obj)
      .filter((p): p is Obj => p !== null && typeof p.ad === 'string')
      .map((p) => ({ ad: p.ad as string, deger: String(p.deger ?? '') })),
    siraSecenekleri: siraSecenekOku(o.secenekler),
  }
}

/** Sayı metni: değer yoksa "veri yok" (0 DEĞİL). Birim sunucudan (TRY, %, gün, adet…). */
export function sayiMetni(s: Pick<HazirSayi, 'deger' | 'birim'>): string {
  const v = s.deger
  if (v === null) return 'veri yok'
  const b = s.birim.toLocaleLowerCase('tr')
  // Tur 94-E: metin değer (ad, tarih, para birimi dökümü) olduğu gibi; ad zaten birimi söyler, ek yazılmaz
  if (typeof v === 'string') return b === 'tarih' ? (fmtDate(v) ?? v) : v
  if (b === 'try' || b === 'tl') {
    const x = fmtScaled(v)
    return x ? [x.value, x.scale, 'TL'].filter(Boolean).join(' ') : 'veri yok'
  }
  if (b === '%' || b === 'yuzde') return fmtPct(v) ?? 'veri yok'
  if (b === 'gun' || b === 'gün') return `${fmtOne(v) ?? '—'} gün`
  const metin = Number.isInteger(v) ? fmtInt(v) : fmtOne(v)
  return [metin ?? '—', s.birim && b !== 'adet' && b !== 'sayi' ? s.birim : ''].filter(Boolean).join(' ')
}

const KUR_FMT = new Intl.NumberFormat('tr-TR', { minimumFractionDigits: 2, maximumFractionDigits: 4 })

/** Tablo hücresi: boş "—"; para tam TRY (Excel ile aynı sayı), yüzde, tarih. */
export function hucreMetni(v: unknown, tur: string): string {
  if (v === null || v === undefined || v === '') return '—'
  if (typeof v === 'number') {
    if (tur === 'money') return `${fmtInt(Math.round(v)) ?? '—'} TL`
    if (tur === 'pct') return fmtPct(v) ?? '—'
    if (tur === 'int') return fmtInt(v) ?? '—'
    if (tur === 'num') return fmtOne(v) ?? '—'
    // Tur 90-C: birim fiyat anlamlı basamakla (0,000321 "0,0" görünmez; sunucu eşi hazir_raporlar.fiyat_metni)
    if (tur === 'fiyat') return fmtAnlamli(v) ?? '—'
    // Tur 90-D: kur 2–4 ondalık (49,8712 · 50,00) — çekmece/sunucu kur_metni ve Excel #,##0.00## ile aynı
    if (tur === 'kur') return Number.isFinite(v) ? KUR_FMT.format(v) : '—'
    if (tur === 'vade') return fmtVade(v) ?? '—'
  }
  if (tur === 'date') return fmtDate(v) ?? String(v)
  return String(v)
}

/** U43 — hazır rapor Toplam satırı (ekran). Kural sunucudan: yalnız `toplanir` işaretli sütun toplanır (Excel'in
 * formüllü Toplam'ı ile aynı sütunlar); ortalama/fiyat/yüzde/gün "—", metin boş, ilk sütun "Toplam". Toplam VERİLEN
 * satırlardan (tablo filtresi açıkken süzülen satırlar — tümün toplamı süzülenin yanında durmaz). Ayraçlı sütunda
 * (para birimi / birim) satırlar tek değere sahip değilse toplanmaz: sunucunun "… karışık" metni yazılır. */
/** Tur 50-A: sunucu sayfa bilgisi (`{offset, limit, satir}`) — eksik/bozuksa null (yanıt tümüdür). */
export function sayfaOku(v: unknown): { offset: number; limit: number; satir: number } | null {
  const o = obj(v)
  if (!o) return null
  const offset = num(o.offset)
  const limit = num(o.limit)
  const satir = num(o.satir)
  return offset === null || limit === null || satir === null ? null : { offset, limit, satir }
}
function sutunToplamiOku(v: unknown): Record<string, SutunToplami> | null {
  const o = obj(v)
  if (!o) return null
  const out: Record<string, SutunToplami> = {}
  for (const [k, x] of Object.entries(o)) {
    const y = obj(x)
    if (y) out[k] = { deger: num(y.deger), ayrac: str(y.ayrac), karisik: str(y.karisik) }
  }
  return out
}

/** Tur 50-A: sunucunun TÜM satırlardan hesapladığı ham Toplam (`sutun_toplami`) → hücre metinleri; kural ve biçim
 *  `raporToplami` ile aynı (sayfalı yanıtta istemcide tüm satırlar yok). */
export function raporToplamiHam(sutunlar: readonly HazirSutun[], ham: Readonly<Record<string, SutunToplami>>): Record<string, string> {
  const out: Record<string, string> = {}
  sutunlar.forEach((c, i) => {
    if (i === 0) {
      out[c.anahtar] = 'Toplam'
      return
    }
    const x = ham[c.anahtar]
    if (!c.toplanir || !x) {
      out[c.anahtar] = !c.toplanir && (c.tur === 'text' || c.tur === 'date') ? '' : '—'
      return
    }
    if (x.karisik) {
      out[c.anahtar] = x.karisik
      return
    }
    if (x.deger === null) {
      out[c.anahtar] = '—'
      return
    }
    const t = x.deger
    if (!x.ayrac) out[c.anahtar] = hucreMetni(t, c.tur)
    else out[c.anahtar] = `${(c.tur === 'money' ? fmtDec(t, 2) : c.tur === 'int' ? fmtInt(t) : fmtOne(t)) ?? '—'} ${x.ayrac}`
  })
  return out
}

export function raporToplami(sutunlar: readonly HazirSutun[], satirlar: readonly Obj[]): Record<string, string> {
  const out: Record<string, string> = {}
  sutunlar.forEach((c, i) => {
    if (i === 0) {
      out[c.anahtar] = 'Toplam'
      return
    }
    if (!c.toplanir) {
      out[c.anahtar] = c.tur === 'text' || c.tur === 'date' ? '' : '—'
      return
    }
    let ayrac: string | null = null
    if (c.toplamAyrac) {
      const degerler = new Set(satirlar.map((r) => r[c.toplamAyrac as string] ?? null))
      if (degerler.size > 1) {
        out[c.anahtar] = c.toplamKarisik ?? '—'
        return
      }
      const tek = [...degerler][0]
      ayrac = typeof tek === 'string' && tek !== '' ? tek : null
    }
    const sayilar = satirlar.map((r) => r[c.anahtar]).filter((v): v is number => typeof v === 'number' && Number.isFinite(v))
    if (!sayilar.length) {
      out[c.anahtar] = '—'
      return
    }
    const t = Math.round(sayilar.reduce((a, v) => a + v, 0) * 1e6) / 1e6
    if (!ayrac) out[c.anahtar] = hucreMetni(t, c.tur)
    // W43: para birimi ayraçlı para Toplam'ı 2 ondalık — Excel'in #,##0.00 biçimiyle aynı sayı (kuruş yuvarlanmaz)
    else out[c.anahtar] = `${(c.tur === 'money' ? fmtDec(t, 2) : c.tur === 'int' ? fmtInt(t) : fmtOne(t)) ?? '—'} ${ayrac}`
  })
  return out
}

/** Satır → nereye: kayıt çekmecesi (sayfadan açılan = KÖK, Tur 37-P) ya da kişi/bulgu için kendi ekranının adresi
 * (kişi ve bulgu ayrıntısı Ekip / Bulgular sayfasının çekmecesidir). Tanınmayan tür ya da kimlik → null (bağlantı yok). */
const CEKMECE_TURU: Readonly<Record<string, DrawerKind>> = { tedarikci: 'tedarikci', urun: 'urun', siparis: 'siparis', kalem: 'kalem', firma: 'firma', talep: 'talep', tesis: 'tesis' }
export function kayitHedefi(k: HazirKayit | null, search = ''): { cekmece: DrawerRef } | { adres: string } | null {
  if (!k) return null
  const tur = CEKMECE_TURU[k.tur]
  if (tur) return typeof k.id === 'number' ? { cekmece: { kind: tur, id: k.id } } : null
  const sp = new URLSearchParams(search)
  sp.delete('cekmece')
  if (k.tur === 'kisi' && k.rol && typeof k.id === 'string') {
    sp.set('rol', k.rol)
    sp.set('kisi', k.id)
    return { adres: `/ekip?${sp.toString()}` }
  }
  if (k.tur === 'bulgu' && typeof k.id === 'string') {
    sp.set('bulgu', k.id)
    return { adres: `/bulgular?${sp.toString()}` }
  }
  return null
}

/** Baskının tek satırlık dayanağı: "42 kayıttan · ilk 8 / 120 satır · Dönem … · Tüm firmalar · 1 veri yok". Kayıt ve veri
 *  yok sayısı HER ZAMAN yazılır (0 da); ek parçalar (kesilen satır, tablo filtresi, basılmayan sütun), kur yok ve uygulanmayan
 *  süzgeç varsa eklenir. Ayrıntı ekrandaki Dayanak bloğunda kalır. */
export function baskiDayanakSatiri(d: HazirDayanak, ekler: readonly (string | null)[] = []): string {
  const p = [d.kayit === null ? 'kayıt sayısı yok' : `${fmtInt(d.kayit)} kayıttan`]
  for (const e of ekler) if (e) p.push(e)
  if (d.kapsamNotu) p.push(d.kapsamNotu)
  if (d.kurYok) p.push(`kur yok ${fmtInt(d.kurYok)}`)
  p.push(`${fmtInt(d.veriYok.length)} veri yok`)
  if (d.uygulanmayan.length) p.push(`uygulanmayan süzgeç ${fmtInt(d.uygulanmayan.length)}`)
  return p.join(' · ')
}

/** Dayanak satırı: "kaç kayıttan · kur yok N · veri yok: …" — eksik veri ne ise o yazılır, hiçbiri gizlenmez. */
export function dayanakSatiri(d: HazirDayanak): string {
  const p: string[] = []
  p.push(d.kayit === null ? 'kayıt sayısı yok' : `${fmtInt(d.kayit)} kayıttan`)
  if (d.kurYok !== null) p.push(d.kurYok > 0 ? `kur yok ${fmtInt(d.kurYok)} · toplamda yok` : 'kur yok 0')
  p.push(d.veriYok.length ? `veri yok: ${d.veriYok.map((x) => `${x.ad} (${x.neden})`).join(', ')}` : 'veri yok: eksik alan yok')
  if (d.uygulanmayan.length) p.push(`uygulanmayan süzgeç ${fmtInt(d.uygulanmayan.length)}`)
  return p.join(' · ')
}

// ─── Kendin kur: hazır raporun motor tanımı → oluşturucu tanımı + cümle ───────────────────────────────────────────
/** Motor tanımı (kısmi) → tam tanım; sıralama ilk ölçüye göre azalan. Geçersizse null (düzenle düğmesi yok). */
export function motorTanimi(m: Obj | null): Tanim | null {
  if (!m) return null
  const olculer = Array.isArray(m.olculer) ? m.olculer.filter((x): x is string => typeof x === 'string') : BOS_TANIM.olculer
  const ilk = olculer[0] ?? 'harcama'
  return tanimOku({ ...BOS_TANIM, siralama: { alan: `olcu:${ilk}`, yon: 'azalan' }, ...m, olculer })
}

/** Tur 77: "Tesise göre" geçişi. `ikiz`: iki ayrı rapor arasında gidilir · `motor`: aynı sayfada Kendin kur sonucu. */
export type TesisGecisi =
  | { tur: 'ikiz'; genelId: string; tesisId: string; secili: boolean }
  | { tur: 'motor'; tanim: Tanim; not: string | null }

/**
 * Geçiş yalnız okuyanın gerçekten açabildiği hedefe çizilir: ikiz katalogda olmalı; motor varyantının türü, ayırımları ve
 * sayıları okuyanın kataloğunda bulunmalı (kısıtlı kullanıcıda 403 veren düğme yok). Kapı kapalıyken alanlar yok, sonuç null.
 */
export function tesisGecisi(hazirId: string, h: HazirSonuc | null, konular: readonly Konu[], k: Katalog | null): TesisGecisi | null {
  const tumu = tumRaporlar(konular)
  const ikiz = h?.ikiz ?? null
  if (ikiz && tumu.some((r) => r.id === ikiz)) return { tur: 'ikiz', genelId: hazirId, tesisId: ikiz, secili: false }
  const kaynak = tumu.find((r) => r.ikiz === hazirId)
  if (kaynak) return { tur: 'ikiz', genelId: kaynak.id, tesisId: hazirId, secili: true }
  const t = motorTanimi(h?.motorVaryant ?? null)
  if (!t || !k || !k.tabanlar.some((x) => x.key === t.taban && !x.kilitli)) return null
  const sec = t.taban === 'teklif' ? k.teklif : t.taban === 'talep' ? k.talep : { boyutlar: k.boyutlar, olculer: k.olculer }
  if (!sec) return null
  const tamam = t.gruplar.every((g) => sec.boyutlar.some((b) => b.key === g)) && t.olculer.every((o) => sec.olculer.some((x) => x.key === o && !x.kilitli))
  return tamam ? { tur: 'motor', tanim: t, not: h?.motorVaryantNotu ?? null } : null
}

const ad = (liste: readonly { key: string; title: string }[], key: string) => liste.find((x) => x.key === key)?.title ?? key
/** Cümle içinde ad: yalnız ilk harf küçülür; kısaltma korunur ("Harcama (TRY, kur çevrimli)" → "harcama (TRY, kur çevrimli)"). */
export const cumleIci = (s: string) => (s.length > 1 && s.charAt(1) === s.charAt(1).toLocaleUpperCase('tr') && s.charAt(1) !== s.charAt(1).toLocaleLowerCase('tr') ? s : s.charAt(0).toLocaleLowerCase('tr') + s.slice(1))
/**
 * Tur 88-C2 (KAPI: "harcama (try, kur çevrimli) · harcama (try, kur çevrimli) büyükten küçüğe"): sıralama parçası. Sıralama
 * ölçüsü cümlede adı zaten yazılan ilk ölçüyse (`ilkYazili`) yalnız yön yazılır; değilse ölçünün/boyutun adı + yön.
 */
function siraParcasi(t: Tanim, sec: { boyutlar: readonly { key: string; title: string }[]; olculer: readonly { key: string; title: string }[] }, ilkYazili: boolean): string {
  const yon = t.siralama.yon === 'azalan' ? 'büyükten küçüğe' : 'küçükten büyüğe'
  if (ilkYazili && t.olculer.length > 0 && t.siralama.alan === `olcu:${t.olculer[0]}`) return yon
  const sira = t.siralama.alan.startsWith('olcu:') ? ad(sec.olculer, t.siralama.alan.slice(5)) : ad(sec.boyutlar, t.siralama.alan)
  return `${cumleIci(sira)} ${yon}`
}

/** Panelin yazdığı rapor cümlesi: tanım değişince cümle değişir (tasarım m28-kendin-kur). */
/** Tanımın adlarını okuyacağı liste: teklif ve talebin kendi boyut/ölçü listesi var; yoksa ham anahtar yazılırdı. */
function tabanAdlari(t: Tanim, k: Katalog): { boyutlar: Katalog['boyutlar']; olculer: Katalog['olculer'] } {
  if (t.taban === 'teklif' && k.teklif) return k.teklif
  if (t.taban === 'talep' && k.talep) return k.talep
  return { boyutlar: k.boyutlar, olculer: k.olculer }
}

export function tanimCumlesi(t: Tanim, k: Katalog): string {
  const sec = tabanAdlari(t, k)
  const olcu = t.olculer.map((o) => cumleIci(ad(sec.olculer, o)))
  const taban = ad(k.tabanlar, t.taban).toLocaleLowerCase('tr')
  const p = [`${olcu.join(', ') || 'ölçü yok'} — ${taban} başına`]
  if (t.gruplar.length) p.push(`${t.gruplar.map((g) => ad(sec.boyutlar, g).toLocaleLowerCase('tr')).join(' › ')} kırılımıyla`)
  if (t.pivot) p.push(`${ad(sec.boyutlar, t.pivot.sutun).toLocaleLowerCase('tr')} sütunlarına yayılmış`)
  if (t.karsilastirma) p.push(`Ç1 ${t.karsilastirma.c1.bas}–${t.karsilastirma.c1.bit} ile Ç2 ${t.karsilastirma.c2.bas}–${t.karsilastirma.c2.bit} karşılaştırmalı`)
  p.push(siraParcasi(t, sec, t.olculer.length === 1))
  return p.join(', ')
}

/**
 * Tur 63-D (karar: başlık kısa, en çok 2 satır; tam tarif (i)'de): tanımın KISA başlığı —
 * "Tedarikçi başına · harcama ve 11 ölçü · harcama büyükten küçüğe". Tam cümle `tanimCumlesi`.
 */
export function tanimKisaBasligi(t: Tanim, k: Katalog): string {
  const sec = tabanAdlari(t, k)
  const taban = ad(k.tabanlar, t.taban)
  const ilk = t.olculer[0]
  const olcu = ilk === undefined ? 'ölçü yok' : `${cumleIci(ad(sec.olculer, ilk))}${t.olculer.length > 1 ? ` ve ${t.olculer.length - 1} ölçü` : ''}`
  const p = [`${taban.charAt(0).toLocaleUpperCase('tr')}${taban.slice(1).toLocaleLowerCase('tr')} başına`, olcu]
  if (t.gruplar.length) p.push(`${t.gruplar.length} kırılım`)
  if (t.pivot) p.push('sütunlara yayılmış')
  if (t.karsilastirma) p.push('karşılaştırmalı')
  // Tur 88-C2: sıralama ölçüsü başlıkta adı yazılan ilk ölçüyse adı ikinci kez yazılmaz ("harcama · harcama büyükten küçüğe" değil)
  p.push(siraParcasi(t, sec, true))
  return p.join(' · ')
}

// ─── Tur 41 P: dönem satınalma özeti parametreleri (adreste; zamanlamada saklanır) ─────────────────────────────────
/** Parametre şeridi olan raporlar ve kardeşi: iki rapor dönem + evrak tipini (ve adresteki n/hizmet'i) paylaşır. */
export const DONEM_OZETI_KARDES: Readonly<Record<string, { id: string; ad: string }>> = {
  'donem-ozeti': { id: 'donem-ozeti-kisi', ad: 'Satınalmacı kırılımı' },
  'donem-ozeti-kisi': { id: 'donem-ozeti', ad: 'Ürün özeti' },
}
/** İlk N ve hizmet grupları yalnız ürün özetinde; kişi raporu dönem + evrak tipini kullanır. */
export const ILK_N_RAPORU = 'donem-ozeti'
export const ILK_N_VARSAYILAN = 8
export const ILK_N_EN_COK = 50
/** Tur 46-C ek iş (karar 2026-10-09): İlk N sıralama ölçütü — sunucu donem_ozeti.SIRALAR ile aynı anahtarlar.
 * Miktar yalnız aynı birimde, fiyat aynı birim + para biriminde kıyaslanır (seçim sunucunun verdiği listeden). */
export const SIRALAR = [
  { value: 'harcama', label: 'En çok harcanan' },
  { value: 'siparis', label: 'En sık alınan' },
  { value: 'miktar', label: 'En çok alınan' },
  { value: 'fiyat', label: 'En pahalı' },
] as const
export const SIRA_VARSAYILAN = 'harcama'
export function siraOku(v: string | null | undefined): string | null {
  return SIRALAR.some((x) => x.value === v) ? (v as string) : null
}
/** Birim / para birimi adres değeri: kısa metin (sunucu doğrular; seçenek yalnız sunucu listesinden gelir). */
export function kisaMetinOku(v: string | null | undefined, tavan: number): string | null {
  const t = (v ?? '').trim()
  return t && t.length <= tavan ? t : null
}

const iki = (n: number) => String(n).padStart(2, '0')
const SON_GUN = [31, 30, 30, 31]

/** Çeyrek (1–4) → tarih aralığı (ISO, iki uç dahil). */
export function ceyrekAraligi(yil: number, q: 1 | 2 | 3 | 4): { bas: string; bit: string } {
  const basAy = (q - 1) * 3 + 1
  return { bas: `${yil}-${iki(basAy)}-01`, bit: `${yil}-${iki(basAy + 2)}-${SON_GUN[q - 1]}` }
}
const ceyrekOf = (d: Date) => (Math.floor(d.getMonth() / 3) + 1) as 1 | 2 | 3 | 4
export function buCeyrek(bugun: Date) {
  return ceyrekAraligi(bugun.getFullYear(), ceyrekOf(bugun))
}
export function gecenCeyrek(bugun: Date) {
  const q = ceyrekOf(bugun)
  return q === 1 ? ceyrekAraligi(bugun.getFullYear() - 1, 4) : ceyrekAraligi(bugun.getFullYear(), (q - 1) as 1 | 2 | 3)
}

/** Adresteki `n`: 1–50 tamsayı; değilse null (varsayılan 8 sunucuda — adres boş kalır). */
export function ilkNOku(v: string | null | undefined): number | null {
  if (!v || !/^\d{1,3}$/.test(v)) return null
  const n = Number(v)
  return n >= 1 && n <= ILK_N_EN_COK ? n : null
}
/** Adresteki `hizmet` (tekrarlanabilir ürün grubu kimliği) → tekrarsız, sıralı pozitif tamsayılar; bozuk değer düşer. */
export function hizmetOku(degerler: readonly string[]): number[] {
  return [...new Set(degerler.filter((v) => /^\d{1,12}$/.test(v)).map(Number).filter((n) => n > 0))].sort((a, b) => a - b)
}

/** Kategori ağacı (`GET /api/categories/` → `tree`) → seçim listesi: derinlik + üst yol (arama yolda da arar). */
export interface UrunGrubu {
  id: number
  ad: string
  derinlik: number
  yol: string
}
export function urunGruplariDuz(v: unknown): UrunGrubu[] {
  const out: UrunGrubu[] = []
  const gorulen = new Set<number>()
  const gez = (dugumler: unknown[], derinlik: number, yol: string) => {
    for (const d of dugumler.map(obj)) {
      if (!d || typeof d.id !== 'number' || gorulen.has(d.id)) continue
      gorulen.add(d.id)
      const ad = String(d.name ?? d.id)
      out.push({ id: d.id, ad, derinlik, yol })
      gez(dizi(d.children), derinlik + 1, yol ? `${yol} › ${ad}` : ad)
    }
  }
  gez(dizi(obj(v)?.tree), 0, '')
  return out
}
/** Arama: grup adında ya da üst yolunda (Türkçe katlamalı); seçili olanlar aramadan bağımsız görünür kalır. */
export function urunGrubuAra(gruplar: readonly UrunGrubu[], q: string, secili: readonly number[] = []): UrunGrubu[] {
  const sozcukler = katla(q).split(/\s+/).filter(Boolean)
  if (!sozcukler.length) return [...gruplar]
  return gruplar.filter((g) => secili.includes(g.id) || sozcukler.every((s) => katla(`${g.ad} ${g.yol}`).includes(s)))
}

/** Sayfadan zamanlamaya taşınan parametreler (yalnız dolu olanlar). Aralık varsa zamanlama "Raporun dönemi" ile kurulur. */
export interface RaporParametresi {
  bas?: string
  bit?: string
  n?: number
  hizmet?: number[]
  /** Tur 42 K1: teslim-sozu kırılımı; parçalı alım penceresi ve en az sipariş */
  kirilim?: string
  gun?: number
  en_az?: number
  /** Tur 46-C ek iş: dönem özeti sıralama ölçütü + birim / para birimi */
  sira?: string
  birim?: string
  para_birimi?: string
}
const SIRA_ANAHTARLARI = ['sira', 'birim', 'para_birimi'] as const
export function zamanlamaKapsami(
  sayfa: { firma: number | null; yil: number | null; f: string[] },
  donem: string,
  ek: RaporParametresi = {},
): { firma: number | null; yil: number | null; f: string[] } & RaporParametresi {
  const k: { firma: number | null; yil: number | null; f: string[] } & RaporParametresi = {
    firma: sayfa.firma ?? null,
    yil: donem === 'sabit' ? (sayfa.yil ?? null) : null,
    f: sayfa.f,
  }
  // saklı aralık yalnız sabit dönemde gider; kayan dönemde her gönderimde o günün aralığı (sunucu ikisi birlikte 400)
  if (ek.bas && ek.bit && donem === 'sabit') {
    k.bas = ek.bas
    k.bit = ek.bit
  }
  if (ek.n !== undefined) k.n = ek.n
  if (ek.hizmet?.length) k.hizmet = ek.hizmet
  if (ek.kirilim) k.kirilim = ek.kirilim
  if (ek.gun !== undefined) k.gun = ek.gun
  if (ek.en_az !== undefined) k.en_az = ek.en_az
  for (const a of SIRA_ANAHTARLARI) if (ek[a]) k[a] = ek[a]
  return k
}

// ─── Tur 42 K1: kayan çeyrek · rapor parametreleri (teslim-sozu, parcali-alim) · Raporlarım'a hazır rapor kaydı ────
export const CEYREK_KAYAN = ['bu_ceyrek', 'gecen_ceyrek'] as const
export type CeyrekKayan = (typeof CEYREK_KAYAN)[number]
export const CEYREK_ADI: Record<CeyrekKayan, string> = { bu_ceyrek: 'Bu çeyrek', gecen_ceyrek: 'Geçen çeyrek' }
/** Aralık bugünün "bu çeyrek" ya da "geçen çeyrek"ine eşitse o kayan kod; değilse null (sabit aralık). */
export function ceyrekKodu(a: { bas: string; bit: string } | null | undefined, bugun: Date): CeyrekKayan | null {
  if (!a) return null
  const esit = (x: { bas: string; bit: string }) => x.bas === a.bas && x.bit === a.bit
  return esit(buCeyrek(bugun)) ? 'bu_ceyrek' : esit(gecenCeyrek(bugun)) ? 'gecen_ceyrek' : null
}

/** Teslim süresi kırılımı (sunucu teslim_sozu.KIRILIMLAR ile aynı anahtarlar). */
export const TESLIM_RAPORU = 'teslim-sozu'
export const KIRILIMLAR = [
  { value: 'tedarikci', label: 'Tedarikçi' },
  { value: 'urun', label: 'Ürün' },
  { value: 'kategori', label: 'Ürün grubu' },
] as const
export function kirilimOku(v: string | null | undefined): string | null {
  return KIRILIMLAR.some((k) => k.value === v) ? (v as string) : null
}
/** Parçalı alım: tanım sunucuda TEK yerde (parcali_alim.py); burada yalnız varsayılan ve sınırlar (adres doğrulaması). */
export const PARCALI_RAPORU = 'parcali-alim'
export const PARCALI_GUN = { varsayilan: 7, min: 1, max: 365 }
export const PARCALI_EN_AZ = { varsayilan: 2, min: 2, max: 50 }
export function tamOku(v: string | null | undefined, sinir: { min: number; max: number }): number | null {
  if (!v || !/^\d{1,4}$/.test(v)) return null
  const n = Number(v)
  return n >= sinir.min && n <= sinir.max ? n : null
}

/** Raporlarım'daki hazır rapor kaydı (sunucu `_hazir_kaydi_oku`): kayan çeyrek varsa bas/bit bugünün çeyreği. */
export interface HazirRaporKaydi {
  id: string
  soru: string | null
  kayan: CeyrekKayan | null
  bas: string | null
  bit: string | null
  firma: number | null
  yil: number | null
  f: string[]
  n: number | null
  hizmet: number[]
  kirilim: string | null
  gun: number | null
  enAz: number | null
  sira?: string | null
  birim?: string | null
  paraBirimi?: string | null
}
export function hazirKayitOku(v: unknown): HazirRaporKaydi | null {
  const o = obj(v)
  const id = str(o?.id)
  if (!o || !id) return null
  return {
    id,
    soru: str(o.soru),
    kayan: (CEYREK_KAYAN as readonly unknown[]).includes(o.kayan) ? (o.kayan as CeyrekKayan) : null,
    bas: str(o.bas),
    bit: str(o.bit),
    firma: num(o.firma),
    yil: num(o.yil),
    f: dizi(o.f).filter((x): x is string => typeof x === 'string'),
    n: num(o.n),
    hizmet: dizi(o.hizmet).filter((x): x is number => typeof x === 'number'),
    kirilim: str(o.kirilim),
    gun: num(o.gun),
    enAz: num(o.en_az),
    sira: str(o.sira),
    birim: str(o.birim),
    paraBirimi: str(o.para_birimi),
  }
}
/** Kayıt → hazır rapor sayfasının adresi (aynı parametrelerle açılır; durum yalnız adreste). */
export function hazirKayitAdresi(h: HazirRaporKaydi): { pathname: string; search: string } {
  const sp = new URLSearchParams()
  if (h.firma !== null) sp.set('firma', String(h.firma))
  if (h.yil !== null && !h.bas) sp.set('yil', String(h.yil))
  for (const f of h.f) sp.append('f', f)
  if (h.bas && h.bit) {
    sp.set('bas', h.bas)
    sp.set('bit', h.bit)
  }
  if (h.n !== null) sp.set('n', String(h.n))
  for (const i of h.hizmet) sp.append('hizmet', String(i))
  if (h.kirilim) sp.set('kirilim', h.kirilim)
  if (h.gun !== null) sp.set('gun', String(h.gun))
  if (h.enAz !== null) sp.set('en_az', String(h.enAz))
  if (h.sira) sp.set('sira', h.sira)
  if (h.birim) sp.set('birim', h.birim)
  if (h.paraBirimi) sp.set('para_birimi', h.paraBirimi)
  const q = sp.toString()
  return { pathname: `/raporlar/hazir/${encodeURIComponent(h.id)}`, search: q ? `?${q}` : '' }
}
/** Sayfadaki seçim → kayıt gövdesi (`POST /api/raporlar` → `hazir`). Kayan çeyrekte aralık gönderilmez. */
export function hazirKayitGovdesi(
  id: string,
  sayfa: { firma: number | null; yil: number | null; f: string[] },
  ek: RaporParametresi,
  kayan: CeyrekKayan | null,
): Record<string, unknown> {
  const g: Record<string, unknown> = { id, firma: sayfa.firma ?? null, f: sayfa.f }
  if (kayan) g.kayan = kayan
  else if (ek.bas && ek.bit) {
    g.bas = ek.bas
    g.bit = ek.bit
  } else if (sayfa.yil !== null) g.yil = sayfa.yil
  if (ek.n !== undefined) g.n = ek.n
  if (ek.hizmet?.length) g.hizmet = ek.hizmet
  if (ek.kirilim) g.kirilim = ek.kirilim
  if (ek.gun !== undefined) g.gun = ek.gun
  if (ek.en_az !== undefined) g.en_az = ek.en_az
  for (const a of SIRA_ANAHTARLARI) if (ek[a]) g[a] = ek[a]
  return g
}

// ─── Tur 46-C (Mesaj 35) — hazır rapor sayfası yoğunluğu: saf kurallar ──────────────────────────────────────────────
/** Sütun genişliği ölçümünde örneklenen satır sayısı (ekran sunucudan sayfalı — Tur 51-A: tüm satırlar sayfa sayfa gezilir). */
export const EKRAN_SATIR_EN_COK = 50
/** Tablette (820) görünen en çok sütun; kalanı "N sütun gizli — göster" ile açılır (karar 15). */
export const TABLET_SUTUN_EN_COK = 9

/** Boş hücre: yok / boş metin / 0 — "tümü boş sütun" kuralı için (0 burada "bilgi taşımaz" demektir). */
export function bosMu(v: unknown): boolean {
  return v === null || v === undefined || v === '' || v === 0
}

/** Tümü 0 / boş sütunlar (karar 8): ilk sütun ve başka hücrenin içinde gösterilen sütunlar sayılmaz. Satır yoksa boş. */
export function bosSutunlar(sutunlar: readonly HazirSutun[], satirlar: readonly Obj[]): string[] {
  if (!satirlar.length) return []
  return sutunlar.filter((c, i) => i > 0 && !c.icinde && satirlar.every((r) => bosMu(r[c.anahtar]))).map((c) => c.anahtar)
}

/** Hücre içi ek (KAPI, BITTI açık soru 2): "olası 1 · önceki 2" — yalnız 0 olmayan sayılar; ipucu tam adlarla.
 *  Tur 91-B: dolu metin değeri olduğu gibi eklenir ("orijinal 4,10 USD": TL karşılığıyla çevrilen teklifin orijinali). */
export function icHucreEki(r: Obj, ic: readonly HazirSutun[]): { metin: string; ipucu: string } | null {
  const metinMi = (v: unknown) => typeof v === 'string' && v !== ''
  const dolu = ic.filter((c) => (typeof r[c.anahtar] === 'number' && r[c.anahtar] !== 0) || metinMi(r[c.anahtar]))
  if (!dolu.length) return null
  const parca = (c: HazirSutun, ad: string) =>
    metinMi(r[c.anahtar]) ? String(r[c.anahtar]) : `${ad} ${hucreMetni(r[c.anahtar], c.tur)}`
  return {
    metin: dolu.map((c) => parca(c, c.baslik.toLocaleLowerCase('tr'))).join(' · '),
    ipucu: dolu.map((c) => (metinMi(r[c.anahtar]) ? `${c.aciklama ?? c.baslik}: ${String(r[c.anahtar])}`
      : `${c.aciklama ?? c.baslik}: ${hucreMetni(r[c.anahtar], c.tur)}`)).join(' · '),
  }
}

/** Dikkat değeri (karar 2): sütunun değeri aynı satırdaki `dikkatUst` sütunundan büyük. Biri yoksa dikkat yok. */
export function dikkatMi(r: Obj, c: HazirSutun): boolean {
  if (!c.dikkatUst) return false
  const a = r[c.anahtar]
  const b = r[c.dikkatUst]
  return typeof a === 'number' && typeof b === 'number' && a > b
}

/** Ölçü tamamen eksik (karar 13): grafiğin değer sütunu tüm satırlarda yok → grafik hiç çizilmez, tek dürüst satır.
 * Neden sunucunun kendi "veri yok" metninden (ilk sayı/tablo nedeni); "veri yok — " öneki tekrarlanmaz. */
export function olcuEksik(h: HazirSonuc): { baslik: string; neden: string | null } | null {
  const t = h.tablo
  const g = h.grafik
  if (!t || !g || !t.satirlar.length) return null
  const c = t.sutunlar.find((s) => g.degerTuru && s.tur === g.degerTuru && t.satirlar.every((r) => r[s.anahtar] === null || r[s.anahtar] === undefined) && g.seri.every((x) => x.deger === null))
  if (!c) return null
  const ham = h.dayanak.veriYok.find((x) => x.anahtar !== 'tablo' && x.neden)?.neden ?? null
  const neden = ham ? ham.replace(/^veri yok\s*[—-]\s*/i, '') : null
  return { baslik: c.aciklama ?? c.baslik, neden: neden && neden !== 'veri yok' ? neden : null }
}

/** Sunucunun "dönem seçilmedi" nedeni (iki dönemi kıyaslayan rapor: "yıl ya da tarih aralığı seçilmedi …", "yıl seçilmedi …"). */
const DONEM_SECILMEDI = /(yıl|dönem|aralığı)[^—]*seçilmedi/i

/**
 * Tur 94-C B3: rapor dönem ister (kıyaslı rapor "Tüm dönemler"de hesaplanmaz) — tablo boş, hiçbir sayı hesaplanmamış ve
 * sunucunun nedeni "dönem seçilmedi" ise o neden döner; boş tablo yerine dönem seçtiren boş durum çizilir. Değilse null.
 */
export function donemGerekliNedeni(h: HazirSonuc): string | null {
  const t = h.tablo
  if (h.kilit || !t || t.satirlar.length || h.sayilar.some((s) => s.deger !== null)) return null
  const n = h.dayanak.veriYok.find((x) => x.anahtar !== 'tablo' && x.neden)?.neden ?? null
  return n && DONEM_SECILMEDI.test(n) ? n : null
}

/** KPI etiketi (karar 4): "Ad (ek)" → kısa ad + ek satırı; kesilmez, iki satıra kadar kırılır. */
export function kpiEtiketi(ad: string): { etiket: string; ek: string | null } {
  const m = /^(.*?)\s*\((.+)\)\s*$/.exec(ad)
  return m && m[1] ? { etiket: m[1], ek: m[2] ?? null } : { etiket: ad, ek: null }
}

/** Dayanak çipleri (karar 11): kayıt · kur yok · veri yok · sayaç notları ("ad: N kalem — açıklama"). Turuncu = toplamdan
 * hariç ya da şüpheli: kur yok, veri yok, uygulanmayan süzgeç ve açıklaması "hesaplanmaz / girmez / hariç / düşük" diyen
 * sayaç (sunucunun kendi kural metni). 0 olan sayaç çip olmaz (tam metinde kalır). */
export function dayanakCipleri(d: HazirDayanak): { metin: string; dikkat: boolean; ipucu?: string }[] {
  const out: { metin: string; dikkat: boolean; ipucu?: string }[] = []
  out.push({ metin: d.kayit === null ? 'kayıt sayısı yok' : `${fmtInt(d.kayit)} kayıttan`, dikkat: d.kayit === null })
  if (d.kurYok) out.push({ metin: `kur yok · ${fmtInt(d.kurYok)}`, dikkat: true, ipucu: 'kur yok kalem TL toplamına girmez' })
  for (const v of d.veriYok) out.push({ metin: `veri yok · ${v.ad}`, dikkat: true, ipucu: v.neden })
  if (d.uygulanmayan.length) out.push({ metin: `uygulanmayan süzgeç · ${fmtInt(d.uygulanmayan.length)}`, dikkat: true, ipucu: d.uygulanmayan.join(' · ') })
  for (const n of d.notlar) {
    const m = /^(.+?): ([\d.]+) kalem — (.+)$/.exec(n)
    if (!m || m[2] === '0') continue
    out.push({ metin: `${(m[1] ?? '').toLocaleLowerCase('tr')} · ${m[2]}`, dikkat: /hesaplanmaz|girmez|hariç|düşük/i.test(m[3] ?? ''), ipucu: m[3] })
  }
  return out
}
