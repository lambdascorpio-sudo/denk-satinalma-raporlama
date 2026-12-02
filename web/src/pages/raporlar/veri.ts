/**
 * Rapor motoru (Tur 5 D3b) — istemci tarafı: tanım biçimi, yanıt ayrıştırma, biçimleme.
 * Sunucu tek doğrulayıcıdır (beyaz liste, 400); burada yalnız ekranın kurduğu tanım tutulur.
 */
import { arr, bool, num, obj, str, type Obj } from '../satinalma/kapsam'
import { fmtAnlamli, fmtInt, fmtOne, fmtPct, fmtScaled } from '../../ui'
import { MIKTAR_NEDEN_METNI, miktarNedenMetni } from '../satinalma/miktarNedeni'
import { baslikOku, type Baslik } from '../../lib/kisaltmalar'

export type Taban = 'kalem' | 'siparis' | 'urun' | 'tedarikci' | 'firma' | 'teklif' | 'talep' | 'tesis'
export const TABAN_ADLARI: readonly Taban[] = ['kalem', 'siparis', 'urun', 'tedarikci', 'firma', 'teklif', 'talep', 'tesis']
/** Teklif tabanı (Tur 5 G3/G4): kendi boyut/ölçü beyaz listesi; pivot, karşılaştırma ve alan süzgeci YOK (sunucu 400). */
export const TEKLIF: Taban = 'teklif'
export const TEKLIF_VARSAYILAN_OLCU = 'teklif_sayisi'
/** Talep tabanı (Tur 41, Mesaj 31 karar 3): her satır bir talep kalemi; kendi listesi; çapraz tablo, karşılaştırma ve
 *  alan daraltma YOK (sunucu 400) — teklif tabanıyla aynı sınırlar. */
export const TALEP: Taban = 'talep'
export const TALEP_VARSAYILAN_OLCU = 'talep_kalem_sayisi'
/** Kendi listesiyle çalışan tür (teklif, talep): çapraz tablo, karşılaştırma ve alan daraltma gönderilmez. */
export const darTaban = (t: Taban): boolean => t === TEKLIF || t === TALEP
export const varsayilanOlcu = (t: Taban): string => (t === TEKLIF ? TEKLIF_VARSAYILAN_OLCU : t === TALEP ? TALEP_VARSAYILAN_OLCU : 'harcama')
/** Kayıtlı tanımdaki grafik seçimi (sunucu beyaz listesi `rapor_motoru.GRAFIKLER`); yok/null = yalnız tablo. */
export type Grafik = 'cubuk' | 'cizgi' | 'yigilmis' | 'isi'
export const GRAFIK_TURLERI: readonly Grafik[] = ['cubuk', 'cizgi', 'yigilmis', 'isi']
export interface Aralik {
  bas: string
  bit: string
}
export interface Tanim {
  taban: Taban
  gruplar: string[]
  olculer: string[]
  siralama: { alan: string; yon: 'azalan' | 'artan' }
  pivot: { satir: string; sutun: string; deger: string } | null
  karsilastirma: { c1: Aralik; c2: Aralik; olcu?: string } | null
  /** Tur 39 U2: rapor motorunun `donem` (bas/bit, dönem tarihi; teklifte teklif tarihi). Yoksa/null = eski davranış.
   *  Aralık seçiliyken yıl süzgeci GÖNDERİLMEZ (aralık yıl yerine geçer — Ürünler ile aynı kural). */
  donem?: Aralik | null
  suzgec?: { firma: number | null; yil: number | null; f: string[] }
  /** satır sınırı (yoksa tüm satırlar — Tur 51-A; en çok 5000) — Tur 41: kayıtta korunur (eskiden okunurken düşüyordu) */
  limit?: number
  /** yalnız görünüm: çalıştırma isteğine GİTMEZ (sonucu değiştirmez), kayıtta saklanır */
  grafik?: Grafik | null
}

export const BOS_TANIM: Tanim = {
  taban: 'firma',
  gruplar: [],
  olculer: ['harcama'],
  siralama: { alan: 'olcu:harcama', yon: 'azalan' },
  pivot: null,
  karsilastirma: null,
}

/** Hazır şablonlar — yalnız motorun bugün çalıştırabildiği tanımlar (kilitli ölçü/taban kullanan şablon YOK). */
export const SABLONLAR: { key: string; title: string; sub: string; tanim: Tanim }[] = [
  {
    key: 'firma-ay',
    title: 'Firma × ay harcama',
    sub: 'Pivot: satır firma, sütun ay · para birimi başına toplam',
    tanim: { ...BOS_TANIM, pivot: { satir: 'firma', sutun: 'ay', deger: 'harcama' } },
  },
  {
    key: 'tedarikci-firma',
    title: 'Tedarikçi harcaması, firmaya göre',
    sub: 'Firma grupları + ara toplam · OTIF ve teslim süresi',
    tanim: { ...BOS_TANIM, taban: 'tedarikci', gruplar: ['firma'], olculer: ['harcama', 'otif', 'teslim_suresi'] },
  },
  {
    key: 'siparis-listesi',
    title: 'Sipariş listesi',
    sub: 'Her satır bir sipariş · tedarikçiye göre grup',
    tanim: { ...BOS_TANIM, taban: 'siparis', gruplar: ['tedarikci'], olculer: ['harcama', 'kalem_sayisi'] },
  },
  {
    key: 'urun-kategori',
    title: 'Ürün harcaması, kategoriye göre',
    sub: 'Kategori grupları · ürün satırları',
    tanim: { ...BOS_TANIM, taban: 'urun', gruplar: ['kategori'], olculer: ['harcama', 'siparis_sayisi'] },
  },
]

/** Kayıt gövdesi: çalıştırma tanımı + grafik seçimi (seçim yoksa alan gönderilmez → sunucuda null = yalnız tablo). */
export function kayitTanimi(json: string, grafik: Grafik | null | undefined): Record<string, unknown> {
  const t = JSON.parse(json) as Record<string, unknown>
  return grafik ? { ...t, grafik } : t
}

/** Tanımdan süzgeç hariç her şey — süzgeç kabuğun adresinden (firma, yıl, f) gelir. Tarih aralığı (`donem`) varsa
 *  yıl gönderilmez (aralık yıl yerine geçer). */
export function tanimJson(t: Tanim, suzgec: { firma: number | null; yil: number | null; f: string[] }): string {
  const teklif = darTaban(t.taban)
  const donem = t.donem ?? null
  const sz = donem ? { ...suzgec, yil: null } : suzgec
  const out: Record<string, unknown> = {
    taban: t.taban,
    gruplar: t.gruplar,
    olculer: t.olculer,
    siralama: t.siralama,
    // alan süzgeci sipariş alanıdır: teklif tabanında GİTMEZ (sunucu 400) — ekran bunu "Uygulanmayan süzgeç" diye söyler
    // Tur 77: tesis süzgeci bu türlerde de uygulanır (sunucu `_teklif_alanlari`), yalnız o gider
    suzgec: teklif ? { ...sz, f: sz.f.filter((x) => x.startsWith('tesis:')) } : sz,
  }
  if (donem) out.donem = donem
  if (typeof t.limit === 'number') out.limit = t.limit
  if (t.pivot && !teklif) out.pivot = t.pivot
  if (t.karsilastirma && !teklif) out.karsilastirma = t.karsilastirma
  return JSON.stringify(out)
}

export function tanimOku(v: unknown): Tanim | null {
  const o = obj(v)
  if (!o) return null
  const taban = str(o.taban)
  if (!taban || !(TABAN_ADLARI as readonly string[]).includes(taban)) return null
  const s = obj(o.siralama)
  const p = obj(o.pivot)
  const k = obj(o.karsilastirma)
  const aralik = (x: unknown): Aralik | null => {
    const a = obj(x)
    const bas = str(a?.bas)
    const bit = str(a?.bit)
    return bas && bit ? { bas, bit } : null
  }
  const c1 = aralik(k?.c1)
  const c2 = aralik(k?.c2)
  const sz = obj(o.suzgec)
  const g = str(o.grafik)
  return {
    taban: taban as Taban,
    gruplar: Array.isArray(o.gruplar) ? o.gruplar.filter((x): x is string => typeof x === 'string') : [],
    olculer: Array.isArray(o.olculer) ? o.olculer.filter((x): x is string => typeof x === 'string') : [varsayilanOlcu(taban as Taban)],
    siralama: { alan: str(s?.alan) ?? 'olcu:harcama', yon: s?.yon === 'artan' ? 'artan' : 'azalan' },
    pivot: p && str(p.satir) && str(p.sutun) ? { satir: String(p.satir), sutun: String(p.sutun), deger: str(p.deger) ?? 'harcama' } : null,
    karsilastirma: c1 && c2 ? { c1, c2, olcu: str(k?.olcu) ?? undefined } : null,
    donem: aralik(o.donem),
    grafik: g && (GRAFIK_TURLERI as readonly string[]).includes(g) ? (g as Grafik) : null,
    ...(num(o.limit) !== null ? { limit: num(o.limit) as number } : {}),
    suzgec: sz
      ? {
          firma: num(sz.firma),
          yil: num(sz.yil),
          f: Array.isArray(sz.f) ? sz.f.filter((x): x is string => typeof x === 'string') : [],
        }
      : undefined,
  }
}

// ── Katalog ─────────────────────────────────────────────────────────────────

export interface Secenek {
  key: string
  title: string
  kilitli: string | null
  bicim?: string | null
  additive?: boolean
  /** sütun kuralı bu tabanın kayıtlarını gizliyor (sunucu `kapsam_disi.neden`): seçilebilir, sonucu "kapsam dışı" */
  kapsamDisi?: string | null
  /** boyut kaynağı: 'standart' ya da içeri aktarılan dosyanın serbest alanı */
  kaynak?: string | null
}
export interface Katalog {
  tabanlar: Secenek[]
  boyutlar: Secenek[]
  olculer: Secenek[]
  /** teklif tabanının KENDİ beyaz listesi (sipariş boyut/ölçüsü bu tabanda gönderilemez); eski sunucuda null */
  teklif: { boyutlar: Secenek[]; olculer: Secenek[]; kurKurali: string | null } | null
  /** Tur 41: talep tabanının KENDİ listesi; eski sunucuda ya da ekran kapalıysa null */
  talep: { boyutlar: Secenek[]; olculer: Secenek[]; kural: string | null } | null
  yetkiNotu: string | null
  /** Tur 49-Q: bu kullanıcıya SEÇİLEMEYEN alanlar + nedeni (yetki, yüklenmemiş veri) — salt bilgi; eski sunucuda [] */
  gorunmeyen: Gorunmeyen[]
}
/** Sunucu `gorunmeyen`: `grup` = hangi tabanın seçicisinde görünür (siparis = sipariş/kalem/ürün/tedarikçi/firma). */
export interface Gorunmeyen {
  tur: 'boyut' | 'olcu'
  key: string
  title: string
  grup: 'siparis' | 'teklif' | 'talep' | 'hepsi'
  neden: string
}

/** Tabanın seçenekleri: teklif tabanında yalnız teklif boyut/ölçüleri, diğerlerinde sipariş boyut/ölçüleri. */
export function tabanSecenekleri(k: Katalog, taban: Taban): { boyutlar: Secenek[]; olculer: Secenek[] } {
  if (taban === TEKLIF) return k.teklif ? { boyutlar: k.teklif.boyutlar, olculer: k.teklif.olculer } : { boyutlar: [], olculer: [] }
  if (taban === TALEP) return k.talep ? { boyutlar: k.talep.boyutlar, olculer: k.talep.olculer } : { boyutlar: [], olculer: [] }
  return { boyutlar: k.boyutlar, olculer: k.olculer }
}

/** Taban değişince tanım YENİ tabanın beyaz listesine indirgenir: geçersiz grup/ölçü düşer, ölçü kalmazsa tabanın
 *  varsayılanı; teklif tabanında pivot ve karşılaştırma kapanır. Sunucuya karışık tanım gitmez. */
export function tabanDegistir(t: Tanim, taban: Taban, k: Katalog): Tanim {
  const sec = tabanSecenekleri(k, taban)
  const boyut = new Set(sec.boyutlar.map((b) => b.key))
  const olcu = new Set(sec.olculer.filter((o) => !o.kilitli).map((o) => o.key))
  const kalan = t.olculer.filter((o) => olcu.has(o))
  const olculer = kalan.length ? kalan : [varsayilanOlcu(taban)]
  const alan = t.siralama.alan.startsWith('olcu:') && !olculer.includes(t.siralama.alan.slice(5)) ? `olcu:${olculer[0]}` : t.siralama.alan
  const teklif = darTaban(taban)
  return {
    ...t,
    taban,
    gruplar: t.gruplar.filter((g) => boyut.has(g)),
    olculer,
    siralama: { ...t.siralama, alan },
    pivot: teklif ? null : t.pivot,
    karsilastirma: teklif ? null : t.karsilastirma,
  }
}

export function katalogOku(v: unknown): Katalog | null {
  const o = obj(v)
  if (!o) return null
  const sec = (x: Obj, key = 'key'): Secenek => ({
    key: String(x[key] ?? ''),
    title: str(x.title) ?? String(x[key] ?? ''),
    kilitli: str(x.kilitli),
    bicim: str(x.bicim),
    additive: bool(x.additive) ?? undefined,
    kapsamDisi: str(obj(x.kapsam_disi)?.neden),
    kaynak: str(x.source),
  })
  const tk = obj(o.teklif)
  const tl = obj(o.talep)
  return {
    tabanlar: arr(o.tabanlar).map((x) => sec(x)),
    boyutlar: arr(o.boyutlar).map((x) => sec(x, 'dim')),
    olculer: arr(o.olculer).map((x) => sec(x)),
    teklif: tk ? { boyutlar: arr(tk.boyutlar).map((x) => sec(x, 'dim')), olculer: arr(tk.olculer).map((x) => sec(x)), kurKurali: str(tk.kur_kurali) } : null,
    talep: tl ? { boyutlar: arr(tl.boyutlar).map((x) => sec(x, 'dim')), olculer: arr(tl.olculer).map((x) => sec(x)), kural: str(tl.kural) } : null,
    yetkiNotu: str(o.yetki_notu),
    gorunmeyen: arr(o.gorunmeyen).flatMap((x): Gorunmeyen[] => {
      const tur = x.tur === 'boyut' || x.tur === 'olcu' ? x.tur : null
      const grup = x.grup === 'siparis' || x.grup === 'teklif' || x.grup === 'talep' || x.grup === 'hepsi' ? x.grup : null
      const neden = str(x.neden)
      return tur && grup && neden ? [{ tur, grup, neden, key: String(x.key ?? ''), title: str(x.title) ?? String(x.key ?? '') }] : []
    }),
  }
}

// ── Sonuç ───────────────────────────────────────────────────────────────────

export interface Olcu {
  key: string
  title: string
  bicim: string | null
  additive: boolean
  /** Tur 63-E: kisa/ad/aciklama (eski yanıtta başlıktan türetilir) */
  kisa?: string
  ad?: string
  aciklama?: string | null
}
export interface Satir {
  tur: 'grup' | 'satir'
  /** Tur 63-H: satırın taban anahtarı (sunucu `anahtar`: ürün/tedarikçi/sipariş/kalem kimliği) — rapordan çıkarmanın
   *  hedefi; eski yanıtta yok */
  anahtar?: string | number | null
  seviye: number
  etiket: string
  hucreler: Record<string, unknown>
  degerler: Record<string, number | null>
  /** ölçü başına kaç kayıttan hesaplandı (sunucu `n`); eski yanıtta boş nesne */
  n: Record<string, number | null>
  kalem: number | null
  satir: number | null
  /** birimi satıra göre değişen sayının birimi (miktar, ortalama birim fiyat — sunucu `olcu_birimleri`); yoksa boş */
  birimler: Record<string, OlcuBirimi>
}
export interface OlcuBirimi {
  birim: string | null
  pb: string | null
  /** birim karışık / yok: değer verilmedi, nedeni — Türkçe metin (birimlerOku MIKTAR_NEDEN_METNI ile çevirir) */
  neden: string | null
  /** Tur 63-E: nedenin makine KODU (sunucu `olcu_birimleri[..].neden`) — hücre yalnız "veri yok", metin ipucunda */
  kod?: string | null
}
/** Tur 63-E: sütun başlığının üç alanı (kisaltmalar.ts) — ekranda kisa, ipucunda ad + açıklama. Eski yanıtta türetilir. */
export interface BaslikAlani {
  kisa?: string
  ad?: string
  aciklama?: string | null
}
export const basligi = (x: { title: string } & BaslikAlani): Baslik => baslikOku(x)
export interface ParaBirimi {
  pb: string
  tutar: number | null
  tl: number | null
  kalem: number | null
  kurYok: number
  /** teklif tabanı: 10× şüpheli / belirsiz teklif sayısı (tutar ve TRY toplamından HARİÇ) */
  supheli?: number
  belirsiz?: number
}
export interface Pivot {
  satirTitle: string
  sutunTitle: string
  /** boyut anahtarları (ör. 'firma', 'ay'); eski yanıtta yoksa null */
  satirDim: string | null
  sutunDim: string | null
  deger: Olcu
  sutunlar: { etiket: string; toplam: number | null }[]
  satirlar: { etiket: string; toplam: number | null; hucreler: (number | null)[] }[]
  toplam: number | null
  kesilen: number
  /** Tur 60-D: satırın tamamı ve sunucunun satır sınırı (ilk `satirSiniri` satır gönderilir); eski yanıtta yoksa null */
  satirToplam: number | null
  satirSiniri: number | null
  /** sınır dışında kalan sütun sayısı (sunucu ilk `sutunSiniri` sütunu gönderir; toplamlar tümünden) */
  kesilenSutun: number
  sutunSiniri: number | null
  paraBirimleri: ParaBirimi[]
}
export interface Karsilastirma {
  boyut: string
  olcu: Olcu
  c1: Aralik
  c2: Aralik
  kilit: string | null
  satirlar: { etiket: string; c1: number | null; c2: number | null; fark: number | null; degisim: number | null }[]
  toplam: { c1: number | null; c2: number | null; fark: number | null; degisim: number | null }
  /** dönem başına dayanak: kalem, ölçünün hesaplandığı kayıt (n), kur yok (TRY toplamından hariç) */
  donem: { c1: DonemDayanak; c2: DonemDayanak }
  toplanabilir: boolean
}
export interface DonemDayanak {
  kalem: number | null
  n: number | null
  kurYok: number
}
export interface Sonuc {
  ad: string
  tabanTitle: string
  /** kayıt birimi: sipariş tabanlarında 'kalem', teklif tabanında 'teklif', talep tabanında 'talep' (talep kalemi) */
  kayitBirimi: 'kalem' | 'teklif' | 'talep'
  /** sütun kuralı tabanın kayıtlarını gizliyor: sayılar yok (0 değil), neden sunucudan */
  kapsamDisi: { tur: string; neden: string } | null
  /** görünür kapsamda hiç teklif kaydı yok (0 teklif sayılmaz) */
  veriYok: string | null
  sutunlar: ({ key: string; title: string; tur: string } & BaslikAlani)[]
  gruplar: ({ dim: string; title: string } & BaslikAlani)[]
  olculer: Olcu[]
  satirlar: Satir[]
  toplam: { degerler: Record<string, number | null>; n: Record<string, number | null>; kalem: number | null; siparis: number | null; satir: number | null; birimler: Record<string, OlcuBirimi> }
  paraBirimleri: ParaBirimi[]
  pivot: Pivot | null
  karsilastirma: Karsilastirma | null
  dayanak: Obj
  uyarilar: string[]
  /** tablo filtresi (`tf`) ile çalıştırmada sunucu tavanı (D2: `tablo_filtresi.tavan_asildi` / `tavan`); yoksa null */
  tabloFiltresi: { tavanAsildi: boolean; tavan: number | null } | null
}

/** Miktar nedeni sözlüğü ortak yerde (Teklifler sayfası da aynısını okur) — burada yeniden dışa verilir. */
export { MIKTAR_NEDEN_METNI, miktarNedenMetni }

/** Çapraz tablo satır kesme işareti (Tur 60-D, BORC B4): sunucu ilk `satirSiniri` satırı gönderir — "ilk N / toplam M"
 *  açıkça yazılır (sessiz kesme yok). Çapraz tablo Excel dosyasına yazılmaz; tümü için süzgeç ya da satır boyutu daraltılır. */
export const pivotSatirNotu = (p: { kesilen: number; satirToplam: number | null; satirSiniri: number | null; satirlar: unknown[] }): string => {
  if (p.kesilen <= 0) return ''
  const toplam = p.satirToplam ?? p.satirlar.length + p.kesilen
  const ilk = p.satirSiniri ?? p.satirlar.length
  return `İlk ${fmtInt(ilk)} / toplam ${fmtInt(toplam)} satır gösteriliyor — kalan ${fmtInt(p.kesilen)} satırı görmek için süzgeç ekleyin ya da satır boyutunu değiştirin (çapraz tablo Excel dosyasına yazılmaz); toplamlar tümünden.`
}

/** Çapraz tablo sütun kesme notu (Tur 42): sunucu ilk `sutunSiniri` sütunu gönderir; kalan sayılır, toplamlar tümünden. */
export const pivotSutunNotu = (p: { kesilenSutun: number; sutunSiniri: number | null }): string =>
  p.kesilenSutun > 0
    ? ` ${fmtInt(p.kesilenSutun)} sütun daha${p.sutunSiniri !== null ? ` (ilk ${fmtInt(p.sutunSiniri)} sütun gösteriliyor)` : ''} — daraltmak için süzgeç ekleyin ya da sütun boyutunu değiştirin; toplamlar tümünden.`
    : ''

const birimlerOku = (v: unknown): Record<string, OlcuBirimi> =>
  Object.fromEntries(
    Object.entries(obj(v) ?? {}).map(([k, x]) => {
      const o = obj(x) ?? {}
      return [k, { birim: str(o.birim), pb: str(o.para_birimi), neden: miktarNedenMetni(o.neden), kod: str(o.neden) }]
    }),
  )
const degerler = (v: unknown): Record<string, number | null> => {
  const o = obj(v) ?? {}
  return Object.fromEntries(Object.entries(o).map(([k, x]) => [k, num(x)]))
}
const baslikAlani = (x: Obj): BaslikAlani => {
  const b = baslikOku({ title: str(x.title) ?? '', kisa: x.kisa, ad: x.ad, aciklama: x.aciklama })
  return { kisa: b.kisa, ad: b.ad, aciklama: b.aciklama }
}
const olcuOku = (x: Obj): Olcu => ({
  key: String(x.key ?? ''),
  title: str(x.title) ?? '',
  bicim: str(x.bicim),
  additive: bool(x.additive) === true,
  ...baslikAlani(x),
})
const pbOku = (v: unknown): ParaBirimi[] =>
  arr(v).map((p) => ({
    pb: str(p.para_birimi) ?? '—',
    tutar: num(p.tutar),
    tl: num(p.tl),
    kalem: num(p.kalem),
    kurYok: num(p.kur_yok) ?? 0,
    ...(p.supheli !== undefined ? { supheli: num(p.supheli) ?? 0 } : {}),
    ...(p.belirsiz !== undefined ? { belirsiz: num(p.belirsiz) ?? 0 } : {}),
  }))

export function sonucOku(v: unknown): Sonuc | null {
  const o = obj(v)
  if (!o || !Array.isArray(o.satirlar)) return null
  const t = obj(o.toplam) ?? {}
  const p = obj(o.pivot)
  const k = obj(o.karsilastirma)
  const kt = obj(k?.toplam) ?? {}
  const kd = obj(o.kapsam_disi)
  const tfo = obj(o.tablo_filtresi)
  return {
    tabloFiltresi: tfo ? { tavanAsildi: tfo.tavan_asildi === true, tavan: num(tfo.tavan) } : null,
    ad: str(o.ad) ?? 'Rapor',
    tabanTitle: str(obj(o.taban)?.title) ?? '',
    kayitBirimi: o.kayit_birimi === 'teklif' ? 'teklif' : o.kayit_birimi === 'talep' ? 'talep' : 'kalem',
    kapsamDisi: kd ? { tur: str(kd.tur) ?? 'teklif', neden: str(kd.neden) ?? 'veri yetkiniz bu kayıtları kapsamıyor' } : null,
    veriYok: str(o.veri_yok),
    sutunlar: arr(o.sutunlar).map((c) => ({ key: String(c.key), title: str(c.title) ?? '', tur: str(c.tur) ?? 'text', ...baslikAlani(c) })),
    gruplar: arr(o.gruplar).map((g) => ({ dim: String(g.dim), title: str(g.title) ?? '', ...baslikAlani(g) })),
    olculer: arr(o.olculer).map(olcuOku),
    satirlar: arr(o.satirlar).map((s) => ({
      tur: s.tur === 'grup' ? 'grup' : 'satir',
      anahtar: typeof s.anahtar === 'number' || typeof s.anahtar === 'string' ? s.anahtar : null,
      seviye: num(s.seviye) ?? 0,
      etiket: str(s.etiket) ?? '(boş)',
      hucreler: obj(s.hucreler) ?? {},
      degerler: degerler(s.degerler),
      n: degerler(s.n),
      kalem: num(s.kalem),
      satir: num(s.satir),
      birimler: birimlerOku(s.olcu_birimleri),
    })),
    toplam: { degerler: degerler(t.degerler), n: degerler(t.n), kalem: num(t.kalem), siparis: num(t.siparis), satir: num(t.satir), birimler: birimlerOku(t.olcu_birimleri) },
    paraBirimleri: pbOku(o.para_birimleri),
    pivot: p
      ? {
          satirTitle: str(obj(p.satir)?.title) ?? '',
          sutunTitle: str(obj(p.sutun)?.title) ?? '',
          satirDim: str(obj(p.satir)?.dim),
          sutunDim: str(obj(p.sutun)?.dim),
          deger: olcuOku(obj(p.deger) ?? {}),
          sutunlar: arr(p.sutunlar).map((c) => ({ etiket: str(c.etiket) ?? '(boş)', toplam: num(c.toplam) })),
          satirlar: arr(p.satirlar).map((r) => ({
            etiket: str(r.etiket) ?? '(boş)',
            toplam: num(r.toplam),
            hucreler: Array.isArray(r.hucreler) ? r.hucreler.map(num) : [],
          })),
          toplam: num(p.toplam),
          kesilen: num(p.kesilen_satir) ?? 0,
          satirToplam: num(p.satir_toplam),
          satirSiniri: num(p.satir_siniri),
          kesilenSutun: num(p.kesilen_sutun) ?? 0,
          sutunSiniri: num(p.sutun_siniri),
          paraBirimleri: pbOku(p.para_birimleri),
        }
      : null,
    karsilastirma: k
      ? {
          boyut: str(k.boyut) ?? '',
          olcu: olcuOku(obj(k.olcu) ?? {}),
          c1: { bas: str(obj(k.c1)?.bas) ?? '', bit: str(obj(k.c1)?.bit) ?? '' },
          c2: { bas: str(obj(k.c2)?.bas) ?? '', bit: str(obj(k.c2)?.bit) ?? '' },
          kilit: str(k.kilit),
          satirlar: arr(k.satirlar).map((r) => ({
            etiket: str(r.etiket) ?? '(boş)',
            c1: num(r.c1),
            c2: num(r.c2),
            fark: num(r.fark),
            degisim: num(r.degisim_pct),
          })),
          toplam: { c1: num(kt.c1), c2: num(kt.c2), fark: num(kt.fark), degisim: num(kt.degisim_pct) },
          donem: {
            c1: { kalem: num(kt.kalem_c1), n: num(kt.n_c1), kurYok: num(kt.kur_yok_c1) ?? 0 },
            c2: { kalem: num(kt.kalem_c2), n: num(kt.n_c2), kurYok: num(kt.kur_yok_c2) ?? 0 },
          },
          toplanabilir: bool(k.toplanabilir) === true,
        }
      : null,
    dayanak: obj(o.dayanak) ?? {},
    uyarilar: Array.isArray(o.uyarilar) ? o.uyarilar.filter((x): x is string => typeof x === 'string') : [],
  }
}

/** Para birimi adı: sunucunun 'TL' normali ve boş → TRY (kur kuralıyla aynı). */
export const paraBirimiAdi = (pb: string | null | undefined): string => (!pb || pb === 'TRY' ? 'TL' : pb)

/** Para — HER ZAMAN birimiyle ("373,9 Mn TRY", "4.098 TRY", "2,0 Mn EUR"); birimsiz para yazılmaz. */
export function fmtPara(v: number | null | undefined, pb: string | null | undefined): string {
  const s = fmtScaled(v)
  return s ? [s.value, s.scale, paraBirimiAdi(pb)].filter(Boolean).join(' ') : 'veri yok'
}

/** Birimi satıra göre değişen sayı biçimleri (Tur 41, B'nin motor ölçüleri): toplanmaz, karşılaştırılmaz, çapraz
 *  tabloya girmez (sunucu 400 — dönemler/hücreler arası birim farkı). */
export const BIRIMLI_BICIMLER: readonly string[] = ['miktar', 'birim_fiyat']
const BIRIMLI_ANAHTAR = ['miktar', 'ort_birim_fiyat']
export const birimliOlcu = (key: string, bicim?: string | null): boolean => BIRIMLI_BICIMLER.includes(bicim ?? '') || BIRIMLI_ANAHTAR.includes(key)
const sayiFmt = new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 3 })

/** Ölçü değeri — veri yoksa "veri yok" (0 değil). Para ölçüsü TRY (kur çevrimli) birimiyle, yüzde, gün, sayı.
 *  Miktar yuvarlanmaz (≤3 ondalık) ve birimiyle; ortalama birim fiyat "para birimi / birim" ile — birim bilinmiyorsa
 *  birim uydurulmaz: değer yoksa sunucunun nedeni, varsa "(birim yok)". */
/** Vade (gün) — 0 gün = PEŞİN (sunucu icgoru.vade_gun "PEŞİN" → 0; ortalama hesabı değişmez). TEK biçimleyici: 0 →
 *  "Peşin", boş → null (çağıran "—"/veri yok yazar), diğer → gün sayısı (birimsiz). Sunucu eşi hazir_raporlar.vade_hucresi. */
export const VADE_PESIN = 'Peşin'
export function fmtVade(v: unknown): string | null {
  if (typeof v !== 'number' || !Number.isFinite(v)) return null
  return v === 0 ? VADE_PESIN : Number.isInteger(v) ? fmtInt(v) : fmtOne(v)
}

export function fmtOlcu(v: number | null | undefined, bicim: string | null, birim?: OlcuBirimi | null): string {
  if (bicim === 'miktar' || bicim === 'birim_fiyat') {
    if (v === null || v === undefined) return birim?.neden && birim.neden !== 'veri yok' ? `veri yok · ${birim.neden}` : 'veri yok'
    const deger = bicim === 'miktar' ? sayiFmt.format(v) : (fmtAnlamli(v) ?? '')
    const b = bicim === 'miktar' ? birim?.birim : birim?.birim && birim?.pb ? `${paraBirimiAdi(birim.pb)} / ${birim.birim}` : null
    return b ? `${deger} ${b}` : `${deger} (birim yok)`
  }
  if (v === null || v === undefined) return 'veri yok'
  if (bicim === 'para') return fmtPara(v, 'TL')
  if (bicim === 'yuzde') return fmtPct(v) ?? 'veri yok'
  if (bicim === 'gun') return `${fmtOne(v) ?? '—'} gün`
  if (bicim === 'vade') return v === 0 ? VADE_PESIN : `${fmtVade(v) ?? '—'} gün`
  return fmtInt(v) ?? 'veri yok'
}

/** Tablo hücresi. Para sütunu kendi para biriminde tutulur (ör. kalem tutarı): birim satırın para birimi
 *  hücresinden gelir; satırda para birimi yoksa birim uydurulmaz, "para birimi yok" yazılır. */
export function fmtHucre(v: unknown, tur: string, pb?: unknown): string {
  if (v === null || v === undefined || v === '') return '—'
  if (tur === 'money' && typeof v === 'number') {
    const s = fmtScaled(v)
    if (!s) return '—'
    return typeof pb === 'string' ? fmtPara(v, pb) : `${[s.value, s.scale].filter(Boolean).join(' ')} (para birimi yok)`
  }
  if (tur === 'date' && typeof v === 'string') return v.slice(0, 10).split('-').reverse().join('.')
  return String(v)
}

/** "TRY 1.000, 20 EUR" — para birimi başına tutar sözlüğü ({pb: tutar}); boşsa ''. */
function pbTutarlari(v: unknown): string {
  return Object.entries(obj(v) ?? {})
    .map(([pb, t]) => fmtPara(num(t), pb))
    .join(', ')
}

/** Teklif tabanı dayanağı: teklif sayısı; kur yok / tutar boş / 10× şüpheli / 10× belirsiz (her biri AYRI sayılır,
 *  tutar ve TRY toplamından hariç); kur kuralı ve 10× kuralı METNİ (sunucudan) — ekran ve baskı aynı metni gösterir. */
export function teklifDayanakMetni(s: Sonuc): string {
  const d = s.dayanak
  const n = (k: string) => num(d[k]) ?? 0
  const parca = [
    `${fmtInt(n('satir'))} satır${n('kesilen_satir') ? ` (${fmtInt(n('kesilen_satir'))} satır sınır dışında; toplamlar tümünden)` : ''}`,
    `${fmtInt(n('teklif'))} teklif`,
  ]
  if (n('kur_yok')) parca.push(`${fmtInt(n('kur_yok'))} teklif kur yok, TL toplamından hariç`)
  if (n('tutar_bos')) parca.push(`${fmtInt(n('tutar_bos'))} teklifte tutar boş, hariç`)
  const sup = pbTutarlari(d.supheli_tutar)
  const bel = pbTutarlari(d.belirsiz_tutar)
  parca.push(`10× şüpheli ${fmtInt(n('supheli_teklif'))} teklif${sup ? ` (${sup})` : ''}`)
  parca.push(`10× belirsiz (az örnek) ${fmtInt(n('belirsiz_teklif'))} teklif${bel ? ` (${bel})` : ''} — ikisi de teklif sayısında var, tutar ve TL toplamından hariç`)
  const pb = s.paraBirimleri.filter((p) => p.pb !== 'TL')
  if (pb.length) parca.push(`döviz: ${pb.map((p) => `${fmtPara(p.tutar, p.pb)} (${fmtInt(p.kalem)} teklif)`).join(', ')}`)
  const yetki = str(d.yetki)
  if (yetki) parca.push(`yetki: ${yetki}`)
  const kur = str(d.kur_kurali)
  const suphe = str(d.suphe_kurali)
  return `Dayanak: ${parca.join(' · ')}.${kur ? ` Kur kuralı — ${kur}` : ''}${suphe ? ` 10× kuralı — ${suphe}.` : ''}`
}

/** Dayanak satırı (baskıda da basılır): kaç kayıt, hariç tutulanlar, yetki notu. */
/** Talep tabanı dayanağı (Tur 41): talep kalemi, talep, siparişe dönen; tarih/bekleme veri yok AYRI sayılır (0 değil). */
export function talepDayanakMetni(s: Sonuc): string {
  const d = s.dayanak
  const n = (k: string) => num(d[k]) ?? 0
  const parca = [
    `${fmtInt(n('satir'))} satır${n('kesilen_satir') ? ` (${fmtInt(n('kesilen_satir'))} satır sınır dışında; toplamlar tümünden)` : ''}`,
    `${fmtInt(n('talep_kalem'))} talep kalemi · ${fmtInt(n('talep'))} talep · siparişe dönen ${fmtInt(n('siparise_donen'))} kalem`,
  ]
  if (n('talep_tarihi_yok')) parca.push(`${fmtInt(n('talep_tarihi_yok'))} kalemde talep tarihi yok`)
  if (n('bekleme_veri_yok')) parca.push(`bekleme günü ${fmtInt(n('bekleme_veri_yok'))} kalemde veri yok (ortalamaya girmez)`)
  const yetki = str(d.yetki)
  if (yetki) parca.push(`yetki: ${yetki}`)
  const kural = str(d.talep_kurali)
  return `Dayanak: ${parca.join(' · ')}.${kural ? ` ${kural}` : ''}`
}

export function dayanakMetni(s: Sonuc): string {
  if (s.kayitBirimi === 'teklif') return teklifDayanakMetni(s)
  if (s.kayitBirimi === 'talep') return talepDayanakMetni(s)
  const d = s.dayanak
  const n = (k: string) => num(d[k]) ?? 0
  const parca = [
    `${fmtInt(n('satir'))} satır${n('kesilen_satir') ? ` (${fmtInt(n('kesilen_satir'))} satır sınır dışında; toplamlar tümünden)` : ''}`,
    `${fmtInt(n('kalem'))} kalem · ${fmtInt(n('siparis'))} sipariş`,
    'TL toplamları sipariş günü kuruyla',
  ]
  // sayı başına kaç kayıttan (madde 8: sunucu `n` taşıyordu, ekran göstermiyordu)
  const olcuN = s.olculer.map((m) => `${m.title} ${s.toplam.n[m.key] == null ? 'veri yok' : `${fmtInt(s.toplam.n[m.key])} kayıttan`}`)
  if (olcuN.length) parca.push(`sayıların dayanağı: ${olcuN.join(', ')}`)
  const secili = new Set(s.olculer.map((m) => m.key))
  if (secili.has('otif') && n('teslim_durumu_yok')) parca.push(`tam teslim %: ${fmtInt(n('teslim_durumu_yok'))} kalemde teslim durumu yok, hariç`)
  if (secili.has('teslim_suresi')) {
    const ts = [
      n('teslim_tarihi_yok') ? `${fmtInt(n('teslim_tarihi_yok'))} teslim tarihi yok` : '',
      n('teslim_negatif') ? `${fmtInt(n('teslim_negatif'))} tutarsız tarih (stok girişi onaydan önce)` : '',
      n('teslim_365_ustu') ? `${fmtInt(n('teslim_365_ustu'))} 365 gün üstü` : '',
    ].filter(Boolean)
    if (ts.length) parca.push(`teslim süresi dışı: ${ts.join(', ')}`)
  }
  if (n('kur_yok')) parca.push(`${fmtInt(n('kur_yok'))} kalem kur yok, TL toplamından hariç`)
  if (n('tutar_bos')) parca.push(`${fmtInt(n('tutar_bos'))} kalemde tutar boş, hariç`)
  if (n('kalemsiz_siparis')) parca.push(`${fmtInt(n('kalemsiz_siparis'))} kalemsiz sipariş rapora girmez`)
  const pb = s.paraBirimleri.filter((p) => p.pb !== 'TL')
  if (pb.length) parca.push(`döviz: ${pb.map((p) => `${fmtPara(p.tutar, p.pb)} (${fmtInt(p.kalem)} kalem)`).join(', ')}`)
  // Tur 42 O42: teklif sayıları ve düşük güvenli tasarruf gerekçesi sunucudan — ekranda da görünür
  const teklifKurali = str(d.teklif_olcu_kurali)
  if (teklifKurali) parca.push(teklifKurali)
  const dusukGuven = str(d.dusuk_guven_notu)
  if (dusukGuven) parca.push(dusukGuven)
  const yetki = str(d.yetki)
  if (yetki) parca.push(`yetki: ${yetki}`)
  return `Dayanak: ${parca.join(' · ')}.`
}

/** Karşılaştırmanın dayanağı (baskıda her sayfanın altında): dönem başına kalem, sayının kaç kayıttan
 *  hesaplandığı ve kur yok kalem; fark kuralı; yetki notu. Mesaj 31 karar 8: Önceki · Bu · Fark (Bu − Önceki) · %. */
export function karsilastirmaDayanak(s: Sonuc): string {
  const k = s.karsilastirma
  if (!k) return ''
  const donem = (ad: string, d: DonemDayanak) =>
    `${ad} ${fmtInt(d.kalem ?? 0)} kalem${d.n !== null && d.n !== d.kalem ? ` (sayı ${fmtInt(d.n)} kayıttan)` : ''}${d.kurYok ? `, ${fmtInt(d.kurYok)} kalem kur yok, TL toplamından hariç` : ''}`
  const yetki = str(s.dayanak.yetki)
  return `Dayanak: ${donem('Önceki dönem', k.donem.c1)} · ${donem('Bu dönem', k.donem.c2)}. Her dönem kendi aralığıyla sayılır. Fark = Bu − Önceki; bir tarafta veri yoksa fark çizilmez (—).${yetki ? ` Yetki: ${yetki}.` : ''}`
}

/** Sunucunun karşılaştırma kilit metni ("Ç1 döneminde veri yok …") sade kelimeyle. */
export function karsilastirmaKilidi(kilit: string | null): string | null {
  return kilit ? kilit.replace(/^Ç1\b/, 'Önceki dönemde').replace(/^Ç2\b/, 'Bu dönemde').replace(' döneminde veri yok', ' veri yok') : null
}

/** Baskıda satır kesildiyse dayanağa giden parça: "ilk 50 / 3.226 satır" (sonraki sayfada "51–100 / 3.226 satır"; basılanlar
 *  ardışık değilse `baslangic` null: "27 / 3.226 satır"); kesilmediyse null. */
export function baskiSatirNotu(basilan: number, toplam: number, baslangic: number | null = 0): string | null {
  if (basilan >= toplam) return null
  if (baslangic === null) return `${fmtInt(basilan)} / ${fmtInt(toplam)} satır`
  return baslangic > 0 ? `${fmtInt(baslangic + 1)}–${fmtInt(baslangic + basilan)} / ${fmtInt(toplam)} satır` : `ilk ${fmtInt(basilan)} / ${fmtInt(toplam)} satır`
}

/** Baskının tek satırlık dayanağı (kurucu sonucu): kaç kayıttan · ek parçalar (kesilen satır, tablo filtresi) · süzgeç · kaç ölçü veri yok; kur yok varsa eklenir. */
export function baskiDayanakMetni(s: Sonuc, ekler: readonly (string | null)[] = []): string {
  const n = (k: string) => num(s.dayanak[k]) ?? 0
  const kayit = s.kayitBirimi === 'teklif' ? n('teklif') : s.kayitBirimi === 'talep' ? n('talep_kalem') : n('kalem')
  const veriYok = s.olculer.filter((m) => s.toplam.n[m.key] == null).length
  return [`${fmtInt(kayit)} kayıttan`, ...ekler.filter((e): e is string => !!e), suzgecMetni(s), ...(n('kur_yok') ? [`kur yok ${fmtInt(n('kur_yok'))}`] : []), `${fmtInt(veriYok)} veri yok`].join(' · ')
}

export function suzgecMetni(s: Sonuc): string {
  const o = obj(s.dayanak.suzgec) ?? {}
  const e = Object.entries(o).map(([k, v]) => `${k.replace(/^süzgeç: /, '')} ${String(v)}`)
  return e.length ? `Süzgeç: ${e.join(' · ')}` : 'Süzgeç: yok (yetkinizdeki tüm kayıtlar)'
}
