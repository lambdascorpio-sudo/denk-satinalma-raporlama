/**
 * İçeri Aktar — sunucu gövdelerinin okunması (şemada gövde tipi yok: FastAPI dict).
 * Kaynak sözleşme: app/routers/import_.py + app/services/importer.py + app/services/zenginlestirme.py.
 * Alan yoksa null/boş döner; UYDURULMAZ.
 */
import { arr, num, obj, str, type Obj } from '../yonetim/istek'
import { turuCoz, type AlanTuru } from './izgaraKurallari'
import { kaynakEtiketi } from './etiketler'
import { parseSihirbaz } from './sihirbaz'
import type { SihirbazVerisi } from '../../api/sihirbaz'
import { parseAkilli, parseKapi, parseKontrol, type AkilliOnizleme, type Kapi, type KontrolToplami } from './akilli'

export interface Alan {
  key: string
  label: string
  required: boolean
  /** tanınan alan (importer.RECOGNIZED_FIELDS; data-types'ta `extra` taşır) */
  taninan: boolean
  /** Tur 25A: hücre denetiminin kural türü — veri türü tablosundaki `kind`tan; sunucu vermezse yok (sütun türüne düşülür) */
  tur?: AlanTuru | null
  /**
   * Tur 25A EK: alanın KAYNAĞI (importer.ALAN_KAYNAGI) — `dosya` bu raporda beklenir · `baska_rapor` başka rapordan gelir ·
   * `hesaplanir` başka alanlardan hesaplanır. Sunucu vermezse `dosya` (geri uyumlu). Sayaç ("N kaldı") yalnız `dosya`dan.
   */
  kaynak?: AlanKaynagi
  /** sunucunun kısa etiketi (alanın yanında); istemci metin üretmez */
  kaynakNotu?: string | null
  /** `baska_rapor` ise hangi rapordan (veri türü anahtarı ya da sunucunun rapor adı) */
  baskaRaporTuru?: string | null
}
export type AlanKaynagi = 'dosya' | 'baska_rapor' | 'hesaplanir'
const KAYNAKLAR: readonly AlanKaynagi[] = ['dosya', 'baska_rapor', 'hesaplanir']
/** Alanın kaynağı; bilinmeyen/eksik değer `dosya` (beklenen) sayılır — sayaç küçülmez, alan saklanmaz. */
export const alanKaynagi = (f: Pick<Alan, 'kaynak'>): AlanKaynagi => f.kaynak ?? 'dosya'
export interface VeriTuru {
  key: string
  label: string
  fields: Alan[]
}

export function parseDataTypes(raw: unknown): VeriTuru[] {
  const o = obj(raw)
  if (!o) return []
  return Object.entries(o).flatMap(([key, v]) => {
    const d = obj(v)
    const f = obj(d?.fields)
    if (!d || !f) return []
    return [
      {
        key,
        label: str(d.label) ?? key,
        fields: Object.entries(f).map(([fk, fv]) => ({
          key: fk,
          label: str(obj(fv)?.label) ?? fk,
          required: obj(fv)?.required === true,
          taninan: typeof obj(fv)?.extra === 'string',
          tur: turuCoz(obj(fv)?.kind),
          kaynak: KAYNAKLAR.find((k) => k === obj(fv)?.kaynak) ?? 'dosya',
          kaynakNotu: str(obj(fv)?.kaynak_notu) ?? null,
          baskaRaporTuru: str(obj(fv)?.baska_rapor_turu) ?? null,
        })),
      },
    ]
  })
}

export interface Uyari {
  text: string
}

/** Okuma uyarıları: binlik belirsizliği ("1.234") ve tırnak hatası. */
export function parseUyarilar(raw: unknown, headers: string[]): Uyari[] {
  return arr(raw).flatMap((u) => {
    const o = obj(u)
    if (!o) return []
    if (o.tur === 'binlik') {
      const c = num(o.sutun)
      const ad = c !== null ? (headers[c] ?? `${c + 1}. sütun`) : 'bir sütun'
      return [{ text: `${ad}: ${num(o.sayi) ?? '?'} hücrede “1.234” biçimi — binlik mi ondalık mı belirsiz; bu değerler karar verilmeden yazılmaz.` }]
    }
    const neden = str(o.neden)
    return neden ? [{ text: neden }] : []
  })
}

export interface Onizleme {
  headers: string[]
  /** başlıksız sütun (boş ya da harf/rakamsız başlık): serbest alan olarak SAKLANMAZ (importer: "başlıksız") */
  basliksiz: boolean[]
  rows: string[][]
  total: number | null
  sheets: string[]
  sheet: string | null
  suggested: Record<string, Record<string, number | null>>
  /** Tur 4 eşleme detektörü: şüpheli/belirsiz eşleme adayları (veri türü → liste). Sunucu vermezse boş. */
  supheli: Record<string, SupheliEsleme[]>
  uyarilar: Uyari[]
  /** yalnız pano */
  ilkSatirBaslik: boolean | null
  turOnerisi: { tur: string; dataType: string | null; anahtarTur: string | null; anahtarSutun: number | null; gerekce: string | null } | null
  /** Tur 14 (Mesaj 13): tanıma kademeleri · K3 tür · K2 profil · K1 dosya zekâsı (sunucu vermezse null) */
  akilli?: AkilliOnizleme
  /** Tur 16F: sunucu önbelleğindeki yükleme — aynı dosyanın sonraki önizlemesi dosyayı yeniden göndermez (yoksa null) */
  yukleme?: string | null
  /** Tur 20B (Mesaj 16): eşleme sihirbazı verisi — sunucu vermezse / `sihirbaz_hata` doluysa null (bölümler gizlenir) */
  sihirbaz?: SihirbazVerisi | null
}

export interface SupheliEsleme {
  alan: string
  tur: string
  sutun: number | null
  baslik: string | null
  onerildi: boolean
  neden: string | null
}

/** `suspect_mappings`: {veri_türü: {alan: {tur, sutun, baslik, onerildi, neden}}} */
export function parseSupheli(v: unknown): Record<string, SupheliEsleme[]> {
  const out: Record<string, SupheliEsleme[]> = {}
  for (const [dt, m] of Object.entries(obj(v) ?? {})) {
    const list: SupheliEsleme[] = []
    for (const [alan, x] of Object.entries(obj(m) ?? {})) {
      const e = obj(x)
      if (!e) continue
      list.push({ alan, tur: str(e.tur) ?? 'bilinmiyor', sutun: num(e.sutun), baslik: str(e.baslik), onerildi: e.onerildi === true, neden: str(e.neden) })
    }
    if (list.length) out[dt] = list
  }
  return out
}

export function parsePreview(raw: unknown): Onizleme | null {
  const o = obj(raw)
  if (!o || !Array.isArray(o.headers)) return null
  const ham = arr(o.headers).map((h) => str(h))
  const headers = ham.map((h, i) => (h !== null && h.trim() ? h : `${i + 1}. sütun`))
  const basliksiz = ham.map((h) => h === null || !/[\p{L}\p{N}]/u.test(h))
  const sug: Onizleme['suggested'] = {}
  for (const [dt, m] of Object.entries(obj(o.suggested_mappings) ?? {})) {
    const mm = obj(m)
    if (!mm) continue
    sug[dt] = Object.fromEntries(Object.entries(mm).map(([f, v]) => [f, num(v)]))
  }
  const t = obj(o.tur_onerisi)
  const an = obj(t?.anahtar)
  return {
    headers,
    basliksiz,
    rows: arr(o.preview_rows).map((r) => arr(r).map((c) => str(c) ?? '')),
    total: num(o.total_rows),
    sheets: arr(o.sheets).flatMap((s) => (typeof s === 'string' ? [s] : [])),
    sheet: str(o.sheet),
    suggested: sug,
    supheli: parseSupheli(o.suspect_mappings),
    uyarilar: parseUyarilar(o.uyarilar, headers),
    ilkSatirBaslik: typeof obj(o.baslik)?.ilk_satir_baslik === 'boolean' ? (obj(o.baslik)!.ilk_satir_baslik as boolean) : null,
    turOnerisi: t
      ? { tur: str(t.tur) ?? 'belirsiz', dataType: str(t.data_type), anahtarTur: str(an?.tur), anahtarSutun: num(an?.sutun), gerekce: str(t.gerekce) }
      : null,
    akilli: parseAkilli(o),
    yukleme: str(o.yukleme_belirteci),
    sihirbaz: parseSihirbaz(o),
  }
}

/** Zorunlu alanlarının hepsi önerilen, en çok alanı eşlenen tür; yoksa ilk tür. */
export function bestType(types: VeriTuru[], sug: Onizleme['suggested']): string | null {
  let best: { k: string; n: number } | null = null
  for (const t of types) {
    const m = sug[t.key] ?? {}
    if (t.fields.some((f) => f.required && m[f.key] == null)) continue
    const n = Object.values(m).filter((v) => v != null).length
    if (!best || n > best.n) best = { k: t.key, n }
  }
  return best?.k ?? types[0]?.key ?? null
}

/**
 * Başlıklara en çok uyan tür (T11C): önerilen alan sayısı en yüksek olan; eşitlikte zorunluları tam önerilen (bestType)
 * öne geçer. Zorunlu alanı tanınmayan dosya da doğru türe önerilir (ör. tedarikçi sütunu farklı adlı sipariş dökümü).
 * Öneri seçim DEĞİLDİR: tür adımında kullanıcı seçer. Hiç öneri yoksa bestType'a düşer.
 */
export function enUyanTur(types: VeriTuru[], sug: Onizleme['suggested']): string | null {
  const tam = bestType(types, sug)
  let best: { k: string; n: number } | null = null
  for (const t of types) {
    const n = Object.values(sug[t.key] ?? {}).filter((v) => v != null).length
    if (!best || n > best.n || (n === best.n && t.key === tam)) best = { k: t.key, n }
  }
  return best && best.n > 0 ? best.k : tam
}

/** Önerilen eşleme (alan → sütun) → sütun → alan. */
export function invertMapping(m: Record<string, number | null> | undefined): Record<number, string> {
  const out: Record<number, string> = {}
  for (const [f, c] of Object.entries(m ?? {})) if (c != null && out[c] === undefined) out[c] = f
  return out
}

export function toMapping(byCol: Record<number, string>): Record<string, number> {
  const out: Record<string, number> = {}
  for (const [c, f] of Object.entries(byCol)) if (f) out[f] = Number(c)
  return out
}

// ── Kuru çalıştırma / uygulama sonucu (apply_mapping) ─────────────────────────

export const KALITE: Record<string, string> = {
  tesis_kalem_eslesmedi: 'tesis bilgisi kaleme eşlenemedi',
  placeholder_date: 'yer tutucu tarih (ör. 01.01.1975) → veri yok',
  unparsed_date: 'okunamayan tarih',
  future_date: 'bir yıldan ileri tarih',
  unparsed_number: 'okunamayan sayı',
  negative_amount: 'eksi tutar',
  ambiguous_number: '“1.234” belirsiz sayı → yazılmaz',
  unknown_status: 'tanınmayan sipariş / teslim / fatura durumu → durum boş, ham değer saklandı',
  numara_cakismasi: 'aynı numara farklı tedarikçide (yazım farkı) → satır yazılmadı',
  gecersiz_vkn: 'geçersiz/yer tutucu vergi no — tedarikçi cari kod/ad ile ayrıldı',
  tam_mukerrer: 'bütün sütunları önceki satırla aynı satır — silinmedi, yazıldı',
  kdv_orani_yok: 'KDV dahil ama KDV oranı/tutarı yok — fark doğrulanamaz; dökümde “Fatura KDV Oranı” sütunu önerilir',
  tesis_kodu_bos: 'tesis kodu boş satır — kalem atanmamış kaldı',
  tesis_kolonu_bos: 'Tesis Kodu sütununda geçerli kod yok — sütun yok sayıldı',
  tesis_firma_bos: 'firmanın Tesis Kodu hücrelerinde geçerli kod yok — sütun o firma için yok sayıldı',
  tesis_kodu_gecersiz: 'geçersiz tesis kodu — kalem atanmamış kaldı',
  tesis_kodu_sifir: 'tesis kodu 0 olan satır — tesis açıldı, kaynakta "tesis yok" anlamına gelebilir',
  tesis_aciklama_kodsuz: 'tesis açıklaması var, kodu yok — bu satırdan tesis açılmadı',
  tesis_korunamadi: 'eski tesis bilgisi korunamadı — kalem ya da satır atanmamış kaldı',
  aciklama_celiskili: 'aynı firma/tesis için dosyada farklı açıklamalar — hiçbiri yazılmadı',
  aciklama_degisti: 'firma/tesis açıklaması dosyadaki tek değerle güncellendi',
}

export interface Sonuc {
  dryRun: boolean
  total: number | null
  inserted: number | null
  updated: number | null
  skipped: number | null
  errors: { row: number | null; error: string }[]
  partial: boolean
  stoppedEarly: boolean
  quality: { cat: string; label: string; fields: { field: string; n: number }[]; examples: string[] }[]
  freeFields: string[]
  freeDropped: string[]
  emptyUnmapped: string[]
  backup: string | null
  runId: number | null
  runError: string | null
  /** Tur 80-A: aynı içerik daha önce yüklendiyse sunucunun uyarı metni; işlem yine çalışır */
  ayniDosya: string | null
  /** Sipariş türlerinde kalem yenileme: mevcut siparişin kalemleri dosyadakiyle değiştirilir (sunucu vermezse null). */
  kalem: { siparis: number; silinen: number | null; eklenen: number | null; korunamadi: number | null } | null
  /** Tur 31E: dosyadaki sipariş veritabanındakinden AZ kalemli → dosyada olmayan silinecek/silinen kalem (sunucu vermezse null) */
  kalemKaybi: { kalem: number; siparis: number; ornekler: string[] } | null
  /** Tur 17A: sipariş türünde eklenen/güncellenen sayısı TEKİL SİPARİŞTİR (kalem ayrı: kalem.eklenen) */
  sayacBirimi: 'siparis' | 'talep' | null
  /** 17I: talep türünde yazılan / silinen talep kalemi (sayaç tekil talep) */
  talepKalem: { eklenen: number | null; silinen: number | null } | null
  /** Tur 17A H3: 'tümünü yaz' kapsamı — dosyadaki firma(lar) ve silinen (kuru çalıştırmada silinecek) sipariş/kalem */
  replaceKapsami: { birim: string; firmalar: string[]; kayit: number; kalem: number | null } | null
  /** T12D: teklif birleştirme özeti (quote_groups_replaced / quotes_deleted / quotes_inserted); anahtar yoksa null */
  teklif: { grup: number; silinen: number | null; eklenen: number | null; korunamadi: number | null; aynen: number } | null
  /** T12D: boş VKN/kodu dosyadan doldurulan tedarikçi alanı + dolu değer farklı olduğu için yazılmayan (çatışma) */
  tedarikci: { doldurulan: number; catisma: number } | null
  /** Tur 82: aday önekli tedarikçi (cari) kodu taşıyan satır — kod eşlemede kullanılmadı; anahtar yoksa null */
  adayCari: { sayi: number; onekler: string[] } | null
  /** Tur 14G K9: güvenlik kapısı (aynı profilin önceki yüklemesiyle) · K1 kontrol toplamı; sunucu vermezse null */
  kapi: Kapi | null
  kontrol: KontrolToplami | null
  /** K1: bilerek ayıklanan (toplam / alt bilgi) satır — `skipped` içinde sayılır ama "yazılmayacak" uyarısına girmez */
  ayiklanan: number
}

const labelList = (x: unknown) =>
  arr(x).flatMap((v) => {
    if (typeof v === 'string') return [v]
    const o = obj(v)
    const s = str(o?.label) ?? str(o?.key) ?? str(o?.header) ?? str(o?.baslik)
    return s ? [s] : []
  })

export function parseSonuc(raw: unknown): Sonuc | null {
  const o = obj(raw)
  if (!o) return null
  const quality = Object.entries(obj(o.quality) ?? {}).flatMap(([cat, v]) => {
    const q = obj(v)
    const fields = Object.entries(obj(q?.fields) ?? {}).flatMap(([field, n]) => (num(n) ? [{ field, n: num(n)! }] : []))
    if (fields.length === 0) return []
    const examples = arr(q?.examples)
      .slice(0, 5)
      .map((e) => {
        const eo = obj(e)
        return eo ? [str(eo.row) ? `satır ${str(eo.row)}` : null, str(eo.value)].filter(Boolean).join(' · ') : (str(e) ?? '')
      })
    return [{ cat, label: KALITE[cat] ?? cat, fields, examples }]
  })
  return {
    dryRun: o.dry_run === true,
    total: num(o.total_rows),
    inserted: num(o.inserted),
    updated: num(o.updated),
    skipped: num(o.skipped),
    errors: arr(o.errors).flatMap((e) => {
      const eo = obj(e)
      return eo ? [{ row: num(eo.row), error: str(eo.error) ?? '' }] : []
    }),
    partial: o.partial === true,
    stoppedEarly: o.stopped_early === true,
    quality,
    freeFields: labelList(o.free_fields),
    freeDropped: labelList(o.free_fields_dropped),
    emptyUnmapped: labelList(o.unmapped_empty_columns),
    backup: str(obj(o.backup)?.name),
    runId: num(o.import_run_id),
    runError: str(o.import_run_error),
    ayniDosya: str(obj(o.ayni_dosya)?.mesaj),
    kalem:
      num(o.items_replaced_orders) === null
        ? null
        : { siparis: num(o.items_replaced_orders)!, silinen: num(o.items_deleted), eklenen: num(o.items_inserted), korunamadi: num(o.items_alan_korunamadi) },
    kalemKaybi:
      num(o.kalem_silinen_dosyada_yok) === null
        ? null
        : {
            kalem: num(o.kalem_silinen_dosyada_yok)!,
            siparis: num(o.kalem_azalan_siparis) ?? 0,
            ornekler: arr(o.kalem_azalan_ornekler).flatMap((x) => (str(x) ? [str(x)!] : [])),
          },
    sayacBirimi: o.sayac_birimi === 'siparis' ? 'siparis' : o.sayac_birimi === 'talep' ? 'talep' : null,
    talepKalem:
      num(o.req_items_inserted) === null ? null : { eklenen: num(o.req_items_inserted), silinen: num(o.req_items_deleted) },
    replaceKapsami: parseReplace(o.replace_kapsami),
    teklif:
      num(o.quote_groups_replaced) === null
        ? null
        : {
            grup: num(o.quote_groups_replaced)!,
            silinen: num(o.quotes_deleted),
            eklenen: num(o.quotes_inserted),
            korunamadi: num(o.quotes_alan_korunamadi),
            aynen: num(o.quotes_unchanged) ?? 0,
          },
    tedarikci:
      num(o.tedarikci_doldurulan) === null && num(o.tedarikci_catisma) === null
        ? null
        : { doldurulan: num(o.tedarikci_doldurulan) ?? 0, catisma: num(o.tedarikci_catisma) ?? 0 },
    adayCari:
      num(o.aday_cari_kod) === null
        ? null
        : { sayi: num(o.aday_cari_kod)!, onekler: arr(o.aday_cari_onekleri).flatMap((x) => (str(x) === null ? [] : [str(x)!])) },
    kapi: parseKapi(o.kapi),
    kontrol: parseKontrol(o.kontrol_toplami),
    ayiklanan: num(o.ayiklanan_satir) ?? 0,
  }
}

function parseReplace(x: unknown): Sonuc['replaceKapsami'] {
  const o = obj(x)
  const kayit = num(o?.kayit_silinen)
  if (!o || kayit === null) return null
  return { birim: str(o.birim) ?? 'kayit', firmalar: arr(o.firmalar).flatMap((f) => (str(f) ? [str(f)!] : [])), kayit, kalem: num(o.kalem_silinen) }
}

/** Kısmi içe aktarmada hatalı (atlanacak) satır sayısı — "-1" satırı (50 hata sınırı) sayılmaz. */
export const hataliSatir = (s: Sonuc) => s.errors.filter((e) => e.row !== -1).length

// ── Zenginleştirme ─────────────────────────────────────────────────────────

/** Sunucu anahtar türleri (zenginlestirme.HEDEFLER) — API parametresinin izinli değerleri. */
export const ANAHTARLAR: { value: string; label: string }[] = [
  { value: 'urun_kodu', label: 'ürün / malzeme kodu' },
  { value: 'vkn', label: 'VKN / TCKN' },
  { value: 'tedarikci_kodu', label: 'tedarikçi kodu' },
  { value: 'siparis_no', label: 'sipariş no' },
]

export interface Zengin {
  satir: number | null
  anahtar: { etiket: string | null; baslik: string | null; hedef: string | null }
  eslesen: number | null
  eslesmeOrani: number | null
  eslesmeyen: { sayi: number | null; liste: { satir: number | null; anahtar: string; oneri: string | null }[] }
  belirsiz: number | null
  anahtarsiz: number | null
  icCeliski: number | null
  catisma: { sayi: number | null; liste: { satir: number | null; anahtar: string; alan: string; eski: string; yeni: string; kaynak: string | null; karar: string | null }[] }
  alanlar: { sutun: number | null; baslik: string; alan: string | null; tur: string | null; yazilabilir: boolean; neden: string | null }[]
  degisecek: number | null
  degisen: number | null
  hatalar: { satir: number | null; hata: string }[]
  kapsam: { analizler: { title: string; once: string | null; sonra: string | null }[]; alanlar: { label: string; once: number | null; sonra: number | null }[] } | null
  kural: string | null
  backup: string | null
}

const txt = (x: unknown) => (x === null || x === undefined ? '' : typeof x === 'object' ? JSON.stringify(x) : String(x))

export function parseZengin(raw: unknown): Zengin | null {
  const o = obj(raw)
  if (!o || !obj(o.anahtar)) return null
  const a = obj(o.anahtar)!
  const em = obj(o.eslesmeyen)
  const ca = obj(o.catisma)
  const k = obj(o.kapsam)
  const fark = obj(k?.fark) ?? k
  return {
    satir: num(o.satir),
    anahtar: { etiket: str(a.etiket), baslik: str(a.baslik), hedef: str(a.hedef) },
    eslesen: num(o.eslesen),
    eslesmeOrani: num(o.eslesme_orani_pct),
    eslesmeyen: {
      sayi: num(em?.sayi),
      liste: arr(em?.liste).flatMap((e) => {
        const eo = obj(e)
        if (!eo) return []
        const on = eo.oneri
        const oneri = on == null ? null : typeof on === 'string' ? on : (str(obj(on)?.anahtar) ?? str(obj(on)?.kod) ?? txt(on))
        return [{ satir: num(eo.satir), anahtar: txt(eo.anahtar), oneri }]
      }),
    },
    belirsiz: num(obj(o.belirsiz)?.sayi),
    anahtarsiz: num(obj(o.anahtarsiz)?.sayi),
    icCeliski: num(obj(o.ic_celiski)?.sayi),
    catisma: {
      sayi: num(ca?.sayi),
      liste: arr(ca?.liste).flatMap((c) => {
        const co = obj(c)
        return co
          ? [{ satir: num(co.satir), anahtar: txt(co.anahtar), alan: txt(co.alan), eski: txt(co.eski), yeni: txt(co.yeni), kaynak: str(co.kaynak), karar: str(co.karar) }]
          : []
      }),
    },
    alanlar: arr(o.alanlar).flatMap((d) => {
      const dd = obj(d)
      return dd ? [{ sutun: num(dd.sutun), baslik: str(dd.baslik) ?? '', alan: str(dd.alan), tur: str(dd.tur), yazilabilir: dd.yazilabilir === true, neden: str(dd.neden) }] : []
    }),
    degisecek: num(o.degisecek_kayit),
    degisen: num(o.degisen_kayit),
    hatalar: arr(o.hatalar).flatMap((h) => {
      const ho = obj(h)
      return ho ? [{ satir: num(ho.satir), hata: str(ho.hata) ?? '' }] : []
    }),
    kapsam: fark
      ? {
          analizler: arr(fark.degisen_analizler).flatMap((x) => {
            const xo = obj(x)
            return xo ? [{ title: str(xo.title) ?? '', once: str(xo.once), sonra: str(xo.sonra) }] : []
          }),
          alanlar: arr(fark.degisen_alanlar).flatMap((x) => {
            const xo = obj(x)
            return xo ? [{ label: str(xo.label) ?? '', once: num(xo.once_pct), sonra: num(xo.sonra_pct) }] : []
          }),
        }
      : null,
    kural: str(o.catisma_kurali),
    backup: str(obj(o.backup)?.name),
  }
}

// ── Yükleme kaydı ───────────────────────────────────────────────────────────

export interface Kayit {
  id: number
  ts: string | null
  kaynak: string
  dataType: string
  mode: string | null
  dryRun: boolean
  satir: number | null
  eklenen: number | null
  guncellenen: number | null
  atlanan: number | null
  hata: number | null
  yedek: string | null
  kullanici: string | null
}

export function parseRuns(raw: unknown): { toplam: number | null; kayitlar: Kayit[] } {
  const o = obj(raw)
  return {
    toplam: num(o?.toplam),
    kayitlar: arr(o?.kayitlar).flatMap((r) => {
      const ro: Obj | null = obj(r)
      const id = num(ro?.id)
      if (!ro || id === null) return []
      return [
        {
          id,
          ts: str(ro.ts),
          kaynak: kaynakEtiketi(str(ro.kaynak_tur), str(ro.kaynak_ad)),
          dataType: str(ro.data_type) ?? '—',
          mode: str(ro.mode),
          dryRun: ro.dry_run === true,
          satir: num(ro.satir),
          eklenen: num(ro.eklenen),
          guncellenen: num(ro.guncellenen),
          atlanan: num(ro.atlanan),
          hata: num(ro.hata),
          yedek: str(ro.yedek_ad),
          kullanici: str(ro.kullanici),
        },
      ]
    }),
  }
}

/** Okunamayan değer (tarih/sayı/belirsiz "1.234") — satır YAZILIR, o alan boş (veri yok) kalır. Hücre sayısı. */
export const OKUNAMAYAN = ['unparsed_date', 'unparsed_number', 'ambiguous_number']
export const okunamayanHucre = (s: Sonuc) =>
  s.quality.filter((q) => OKUNAMAYAN.includes(q.cat)).reduce((t, q) => t + q.fields.reduce((a, f) => a + f.n, 0), 0)

/** Zenginleştirmede yazılmayacak satırlar: eşleşmeyen + belirsiz + anahtarsız + iç çelişki + hatalı. */
export const zenginYazilmayan = (z: Zengin) =>
  (z.eslesmeyen.sayi ?? 0) + (z.belirsiz ?? 0) + (z.anahtarsiz ?? 0) + (z.icCeliski ?? 0) + z.hatalar.length

/** Tur 47 E: teklif birleştirmede aynı fiyat + para birimli eski teklifin yerine AYNEN yazılan satır. Sunucu bunu
 *  `skipped` içinde sayar (eski sayaç uyumu) ama satır YAZILIR — gerçek atlama değildir, onay kapısına girmez. */
export const aynenYazilan = (s: Sonuc) => s.teklif?.aynen ?? 0
/** Gerçekten yazılmayan (atlanan) satır: skipped − aynen yazılan teklif. */
export const gercekAtlanan = (s: Sonuc) => Math.max(0, (s.skipped ?? 0) - aynenYazilan(s))

/** Atlanan satır sayısı sunucudan gelmediyse "bilinmiyor" — sıfır sayılmaz, onay kapısını açar. */
export const atlananBilinmiyor = (s: Sonuc) => s.skipped === null

// ── Kayıtlı eşleme (GET /api/settings/templates) ─────────────────────────────

/** Kayıtlı eşleme. `eslem`: alan → dosyadaki BAŞLIK metni (bu ekranın kaydettiği biçim). Sayı (sütun sırası) taşıyan eski
 *  kayıtlar başlık uyumuna girmez; `eskiBicim` sayısıyla ayrıca söylenir. */
export interface Sablon {
  id: number
  ad: string
  dataType: string
  eslem: Record<string, string>
  eskiBicim: number
  tarih: string | null
}

export function parseSablonlar(raw: unknown): Sablon[] {
  return arr(raw).flatMap((r) => {
    const o = obj(r)
    const id = num(o?.id)
    const ad = str(o?.name)
    const dt = str(o?.data_type)
    if (!o || id === null || !ad || !dt) return []
    const eslem: Record<string, string> = {}
    let eskiBicim = 0
    for (const [k, v] of Object.entries(obj(o.mapping) ?? {})) {
      if (typeof v === 'string' && v.trim()) eslem[k] = v
      else if (v !== null && v !== undefined) eskiBicim += 1
    }
    return [{ id, ad, dataType: dt, eslem, eskiBicim, tarih: str(o.created_at) }]
  })
}
