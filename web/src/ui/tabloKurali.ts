/**
 * Tablo filtresi (Mesaj 30) — saf mantık: sütun kataloğu, `tf` parametresi, görünür sütun listesi.
 * Sunucu sözleşmesi: `tf=<anahtar>:<op>:<değer>` tekrarlı; alanlar arası VE; `in`/`nin` değerleri `|` ile, boş öğe =
 * "(boş)" kovası; değerdeki `|` ve `\` ters bölüyle kaçılır (alan süzgeci `f` ile AYNI kural — testte eşitliği sınanır).
 * Bu dosya iş alanı kelimesi içermez: sütun adları, grupları ve hazır setler çağırandan (katalogdan) gelir.
 */

import { turDavranisi } from './sutunTurleri'

/** Filtre çekirdeğinin türleri (sunucu `tablo_filtre` ile aynı anlam). */
export type FiltreTuru = 'metin' | 'sayi' | 'para' | 'tarih' | 'durum' | 'evet_hayir'
/**
 * Sütun türü (Mesaj 37 — tek tanım): `metin · kod · sayi · tutar · tarih · durum · not` (+ `evet_hayir`).
 * `para` = `tutar`ın eski adı (geriye uyum; sunucu kataloğu hâlâ `para` gönderebilir). Davranış eşlemesi `sutunTurleri.ts`.
 */
export type SutunTuru = FiltreTuru | 'kod' | 'not' | 'tutar'

/** Sütun türünün filtre çekirdeğindeki karşılığı: kod/not → metin, tutar → para (koşullar, kovalar, kur yok aynı).
 *  TEK kaynak `sutunTurleri.TUR_DAVRANISI[tür].filtreTuru` (Mesaj 37 karar 4). */
export function filtreTuru(t: SutunTuru): FiltreTuru {
  return turDavranisi(t).filtreTuru
}

export interface KatalogSutun {
  anahtar: string
  ad: string
  /** Tur 63-E EK-2: tablo başlığı (sunucu kısa adı, ≤ 15); `ad` tam ad — sütun seçici, filtre, ipucu */
  kisa?: string
  grup: string
  tur: SutunTuru
  varsayilanGorunur: boolean
  filtrelenir: boolean
  siralanir: boolean
  veriYok: boolean
  kaynakBaslik?: string
  kural?: string
  /** Süzgeç'te (`?f=`) karşılığı olan alan adı — "tüm sayfaya uygula" terfisi bununla yazılır; yoksa terfi yok */
  suzgecAnahtari?: string
  /** Tur 46-D: "termini geçmiş" (gecikmiş açık kalem) yalnız bu işaretli termin sütununda sunulur (sunucu `termin`) */
  termin?: boolean
  /** Tur 48-E: durum sütunu değer → okunur ad (çip ve hücre metni); çağıranın kataloğundan gelir, DURUM_ETIKETI'nden önce */
  etiketler?: Readonly<Record<string, string>>
}
export interface KatalogGrup {
  anahtar: string
  ad: string
}
export interface Katalog {
  tablo: string
  gruplar: KatalogGrup[]
  sutunlar: KatalogSutun[]
}

const TURLER: readonly SutunTuru[] = ['metin', 'kod', 'sayi', 'tutar', 'para', 'tarih', 'durum', 'not', 'evet_hayir']
const str = (v: unknown) => (typeof v === 'string' && v !== '' ? v : null)

/** Sunucu kataloğu → tip; bozuk sütun atlanır (sessiz değil: sayısı `atlanan`da). Biçim tümden bozuksa null. */
export function parseKatalog(raw: unknown): Katalog | null {
  if (!raw || typeof raw !== 'object') return null
  const o = raw as Record<string, unknown>
  if (!Array.isArray(o.sutunlar)) return null
  const gruplar = (Array.isArray(o.gruplar) ? o.gruplar : [])
    .map((g) => (g && typeof g === 'object' ? (g as Record<string, unknown>) : {}))
    .map((g) => ({ anahtar: str(g.anahtar), ad: str(g.ad) }))
    .filter((g): g is KatalogGrup => g.anahtar !== null && g.ad !== null)
  const sutunlar: KatalogSutun[] = []
  for (const s of o.sutunlar as unknown[]) {
    if (!s || typeof s !== 'object') continue
    const r = s as Record<string, unknown>
    const anahtar = str(r.anahtar)
    const ad = str(r.ad)
    const tur = TURLER.includes(r.tur as SutunTuru) ? (r.tur as SutunTuru) : null
    if (!anahtar || !ad || !tur) continue
    sutunlar.push({
      anahtar,
      ad,
      grup: str(r.grup) ?? 'diger',
      tur,
      varsayilanGorunur: r.varsayilan_gorunur === true,
      filtrelenir: r.filtrelenir === true,
      siralanir: r.siralanir === true,
      veriYok: r.veri_yok === true,
      ...(str(r.kisa) ? { kisa: str(r.kisa)! } : {}),
      ...(str(r.kaynak_baslik) ? { kaynakBaslik: str(r.kaynak_baslik)! } : {}),
      ...(r.termin === true ? { termin: true } : {}),
      ...(str(r.kural) ? { kural: str(r.kural)! } : {}),
      ...(str(r.suzgec_anahtari) ? { suzgecAnahtari: str(r.suzgec_anahtari)! } : {}),
    })
  }
  if (sutunlar.length === 0) return null
  return { tablo: str(o.tablo) ?? '', gruplar, sutunlar }
}

// ── tf ────────────────────────────────────────────────────────────────────────────────────────────────

export const GORELI_TARIH = ['bu_ay', 'son_30', 'bu_ceyrek', 'bu_yil', 'gecen_yil', 'termin_gecmis'] as const
export type GoreliTarih = (typeof GORELI_TARIH)[number]
export const LISTE_OP = ['in', 'nin'] as const
export const METIN_OP = ['icerir', 'baslar', 'esit', 'esit_degil'] as const
export const SAYI_OP = ['esit', 'esit_degil', 'gt', 'ge', 'lt', 'le', 'arasinda'] as const
export const DEGERSIZ_OP = ['bos', 'dolu', ...GORELI_TARIH] as const
export type FiltreOp = (typeof LISTE_OP)[number] | (typeof METIN_OP)[number] | (typeof SAYI_OP)[number] | (typeof DEGERSIZ_OP)[number]
const TUM_OP: readonly string[] = [...LISTE_OP, ...METIN_OP, ...SAYI_OP, ...DEGERSIZ_OP]

export interface TabloFiltresi {
  anahtar: string
  op: FiltreOp
  /** in/nin: dolu değerler · tek değerli op: [x] · arasinda: [a, b] · bos/dolu/göreli: [] */
  degerler: string[]
  /** yalnız in/nin: "(boş)" kovası */
  bos?: boolean
}

/** Para sütununda kuru olmayan satırların kovası (sözleşme: ayrıca seçilir). */
export const KUR_YOK = '(kur yok)'

const ANAHTAR = /^(alan:)?[a-z0-9_]{1,64}$/

export function kacir(v: string): string {
  return v.replace(/\\/g, '\\\\').replace(/\|/g, '\\|')
}

export function ayir(metin: string): string[] {
  const out: string[] = []
  let cur = ''
  for (let i = 0; i < metin.length; i++) {
    const ch = metin[i]
    if (ch === '\\' && i + 1 < metin.length && (metin[i + 1] === '|' || metin[i + 1] === '\\')) {
      cur += metin[i + 1]
      i++
    } else if (ch === '|') {
      out.push(cur)
      cur = ''
    } else cur += ch
  }
  out.push(cur)
  return out
}

export function formatTf(f: TabloFiltresi): string {
  let deger = ''
  if (f.op === 'in' || f.op === 'nin') deger = [...f.degerler.map(kacir), ...(f.bos ? [''] : [])].join('|')
  else if (f.op === 'arasinda') deger = f.degerler.slice(0, 2).map(kacir).join('|')
  else if (!(DEGERSIZ_OP as readonly string[]).includes(f.op)) deger = kacir(f.degerler[0] ?? '')
  return `${f.anahtar}:${f.op}:${deger}`
}

/** Tek tf → koşul; biçim bozuksa null (adreste kalır, API'ye gitmez). */
export function parseTf(raw: string): TabloFiltresi | null {
  // Sunucu `tf_parcala`: en çok TF_UZUNLUK KOD NOKTASI (Python len) — `.length` UTF-16 birimi sayar, BMP dışında ayrışır
  // (.length ≥ kod noktası sayısı: yalnız sınırı aşan metin kod noktasıyla sayılır).
  if (raw.length > TF_UZUNLUK && Array.from(raw).length > TF_UZUNLUK) return null
  const onek = raw.startsWith('alan:') ? 5 : 0
  const i = raw.indexOf(':', onek)
  if (i < 0) return null
  const anahtar = raw.slice(0, i)
  if (!ANAHTAR.test(anahtar)) return null
  const kalan = raw.slice(i + 1)
  const j = kalan.indexOf(':')
  const op = j < 0 ? kalan : kalan.slice(0, j)
  const deger = j < 0 ? '' : kalan.slice(j + 1)
  if (!TUM_OP.includes(op)) return null
  const o = op as FiltreOp
  if (o === 'in' || o === 'nin') {
    const parcalar = ayir(deger)
    // Sunucu `kosul_kur`: en çok 200 değer HAM parça sayısıyla (yinelenen ve boş dahil) — aşan tf sunucuda 400, burada uygulanmaz.
    if (parcalar.length > DEGER_EN_COK) return null
    const degerler: string[] = []
    let bos = false
    for (const v of parcalar) {
      if (v === '') bos = true
      else if (!degerler.includes(v)) degerler.push(v)
    }
    return bos ? { anahtar, op: o, degerler, bos } : { anahtar, op: o, degerler }
  }
  if ((DEGERSIZ_OP as readonly string[]).includes(o)) return { anahtar, op: o, degerler: [] }
  if (o === 'arasinda') {
    const p = ayir(deger)
    if (p.length !== 2 || !p[0] || !p[1]) return null
    return { anahtar, op: o, degerler: p }
  }
  const tek = ayir(deger).join('|')
  if (!tek) return null
  return { anahtar, op: o, degerler: [tek] }
}

/** Adresteki tf'ler → anahtar başına tek koşul (aynı anahtar tekrar ederse sonuncu geçerli), ilk görülme sırasıyla. */
export function tfListesi(raws: readonly string[]): TabloFiltresi[] {
  const m = new Map<string, TabloFiltresi>()
  for (const r of raws) {
    const f = parseTf(r)
    if (f) m.set(f.anahtar, f)
  }
  return [...m.values()]
}

// ── Görünen metin ─────────────────────────────────────────────────────────────────────────────────────

export const OP_ETIKET: Record<string, string> = {
  esit: '=',
  esit_degil: '≠',
  gt: '>',
  ge: '≥',
  lt: '<',
  le: '≤',
  icerir: 'içerir',
  baslar: 'ile başlar',
}
export const GORELI_ETIKET: Record<string, string> = {
  bu_ay: 'Bu ay',
  son_30: 'Son 30 gün',
  bu_ceyrek: 'Bu çeyrek',
  bu_yil: 'Bu yıl',
  gecen_yil: 'Geçen yıl',
}

const NF = new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 4 })
export function sayiMetni(v: string): string {
  const n = Number(v)
  return v !== '' && Number.isFinite(n) ? NF.format(n) : v
}
function isoTr(v: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(v)
  return m ? `${m[3]}.${m[2]}.${m[1]}` : v
}
/**
 * Durum sütunlarının sunucu KODU → okunur ad (yalnız gösterim; sunucu değeri, `tf` ve Excel değişmez). Sunucu
 * `tablo_filtre.KALEM_DURUMU` / `TALEP_DURUMU` ile aynı sözlük; değer listesi sunucudan `ad` getirirse o önce gelir.
 */
export const DURUM_ETIKETI: Readonly<Record<string, Readonly<Record<string, string>>>> = {
  line_status: { acik: 'Açık', kapandi: 'Kapandı', iptal: 'İptal' },
  // Tur 49-Z: kural dışı siparişe dönen talep (sipariş ayrıntısı gizli) — tablo_filtre.TALEP_DURUMU ile aynı ad
  durum: { bekliyor: 'Bekliyor', siparise_dondu: 'Siparişe döndü', siparise_dondu_yetki_disi: 'Siparişe döndü · yetki dışı sipariş' },
  // teklif grubu sipariş bağı (quotes.link_status; Excel export._LINK_TR ile aynı ad)
  link_status: {
    linked: 'Bağlı',
    no_order: 'Bağlantı yok',
    split_order: 'Bölünmüş sipariş',
    evrak_disi: 'Evrak dışı',
    yetki_disi: 'Siparişe döndü · yetki dışı',
  },
}
/** Durum sütunu değerinin okunur adı; sözlükte yoksa değerin kendisi. */
export function durumEtiketi(anahtar: string | undefined, v: string): string {
  return (anahtar !== undefined ? DURUM_ETIKETI[anahtar]?.[v] : undefined) ?? v
}

type EtiketliSutun = Pick<KatalogSutun, 'tur'> & { anahtar?: string; etiketler?: KatalogSutun['etiketler'] }

function degerMetni(v: string, s?: EtiketliSutun): string {
  if (!s) return v
  const tur = filtreTuru(s.tur)
  if (tur === 'durum') return s.etiketler?.[v] ?? durumEtiketi(s.anahtar, v)
  if (tur === 'sayi' || tur === 'para') return sayiMetni(v)
  if (tur === 'tarih') return isoTr(v)
  return v
}

/** Çip metni: "Ad: değer" · "Ad: 3 seçili" · "Ad > 100.000" · "Ad: boş". `goreli` çağıranın ek etiketleri (ör. alan özel). */
export function filtreEtiketi(f: TabloFiltresi, s?: Pick<KatalogSutun, 'ad'> & EtiketliSutun, goreli: Record<string, string> = {}): string {
  const ad = s?.ad ?? f.anahtar
  const dm = (v: string) => degerMetni(v, s)
  switch (f.op) {
    case 'in':
    case 'nin': {
      const n = f.degerler.length + (f.bos ? 1 : 0)
      const tek = n === 1 ? (f.degerler[0] !== undefined ? dm(f.degerler[0]) : '(boş)') : `${n} seçili`
      return f.op === 'nin' ? `${ad}: ${tek} hariç` : `${ad}: ${tek}`
    }
    case 'bos':
      return `${ad}: boş`
    case 'dolu':
      return `${ad}: boş değil`
    case 'arasinda':
      return `${ad}: ${dm(f.degerler[0] ?? '')} – ${dm(f.degerler[1] ?? '')}`
    case 'icerir':
    case 'baslar':
      return `${ad} ${OP_ETIKET[f.op]} “${f.degerler[0] ?? ''}”`
    default:
      if (f.op in OP_ETIKET) return `${ad} ${OP_ETIKET[f.op]} ${dm(f.degerler[0] ?? '')}`
      return `${ad}: ${goreli[f.op] ?? GORELI_ETIKET[f.op] ?? f.op}`
  }
}

// ── Görünür sütunlar ──────────────────────────────────────────────────────────────────────────────────

export function varsayilanSutunlar(k: Katalog): string[] {
  const v = k.sutunlar.filter((s) => s.varsayilanGorunur).map((s) => s.anahtar)
  const ilk = k.sutunlar[0]?.anahtar
  return ilk && !v.includes(ilk) ? [ilk, ...v] : v
}

/** `sutunlar=a,b` → geçerli anahtarlar, tekrarsız; ilk sütun (katalogdaki ilk) her zaman başta ve görünür. */
export function sutunlarCoz(raw: string | null, k: Katalog): string[] {
  if (raw === null || raw === '') return varsayilanSutunlar(k)
  const gecerli = new Set(k.sutunlar.map((s) => s.anahtar))
  const ilk = k.sutunlar[0]!.anahtar
  const out = [ilk]
  for (const a of raw.split(',')) if (gecerli.has(a) && !out.includes(a)) out.push(a)
  return out
}

/** Varsayılanla aynıysa null (adresten kalkar). */
export function sutunlarYaz(liste: readonly string[], k: Katalog): string | null {
  const v = varsayilanSutunlar(k)
  return liste.length === v.length && liste.every((a, i) => a === v[i]) ? null : liste.join(',')
}

export interface HazirSet {
  ad: string
  /** bu gruplardaki sütunlar (ilk sütun her zaman eklenir); verilmezse `sutunlar` */
  gruplar?: string[]
  sutunlar?: string[]
  /** true: katalogdaki tüm sütunlar */
  tumu?: boolean
}

export function hazirSetSutunlari(h: HazirSet, k: Katalog): string[] {
  const ilk = k.sutunlar[0]!.anahtar
  const sec = h.tumu
    ? k.sutunlar.map((s) => s.anahtar)
    : h.gruplar
      ? k.sutunlar.filter((s) => h.gruplar!.includes(s.grup)).map((s) => s.anahtar)
      : h.sutunlar
        ? h.sutunlar.filter((a) => k.sutunlar.some((s) => s.anahtar === a))
        : varsayilanSutunlar(k)
  return [ilk, ...sec.filter((a) => a !== ilk)]
}

// ── İstemci kuralı (tam veri istemcide tutulan tablolar) ─────────────────────────────────────────────────
// Sunucu `tablo_filtre.uyar` / `normal` / `kova` / `deger_listesi` / `_goreli` ve `arama.katla` ile BİREBİR aynı anlam:
// aynı sütunda VEYA, sütunlar arası VE · "(boş)" kovası · Türkçe katlama · "(kur yok)" · göreli tarih. TEK istemci
// kuralı: çekmece tabloları (`ui/TabloFiltre` FiltreliTotalList) ve sayfa tabloları (`tabloFiltreBag` FiltreliDataTable)
// buradan süzer. Eşitlik testi (`src/test/tf-esitlik.json`, vitest m30y3 + pytest test_tablo_filtre_istemci_esitlik)
// aynı veri + aynı tf ile iki tarafı da aynı satırlara bağlar.

const BOSLUK_KIRP = /^[ \t\n\r\v\f\u00a0\u2007\u202f\u3000\ufeff]+|[ \t\n\r\v\f\u00a0\u2007\u202f\u3000\ufeff]+$/g
const KATLA_OZEL: Record<string, string> = {
  ı: 'i', İ: 'i', I: 'i', ß: 'ss', æ: 'ae', Æ: 'ae', ø: 'o', Ø: 'o', đ: 'd', Đ: 'd', ł: 'l', Ł: 'l', œ: 'oe', Œ: 'oe', þ: 'th', ð: 'd',
}
const BIRLESEN = /\p{M}/u
const HARF_RAKAM = /[\p{L}\p{N}]/u
/** Sunucu `MIN_GERCEK_TARIH`: daha eski tarih yer tutucudur ("veri yok"). */
export const MIN_GERCEK_TARIH = '1990-01-01'
export const ESIKLER = [10_000, 100_000, 1_000_000, 10_000_000] as const
export const DEGER_EN_COK = 200
/** Sunucu `tablo_filtre.TF_UZUNLUK` (tek tf, kod noktası) ve `TF_EN_COK` (istek başına tf sayısı; aşan istek 400). */
export const TF_UZUNLUK = 8000
export const TF_EN_COK = 30
const EVET_HAYIR_AD: Record<string, string> = { '1': 'Evet', '0': 'Hayır' }

function boslukKirp(s: string): string {
  return s.replace(BOSLUK_KIRP, '')
}

/** Sunucu `arama.katla`: büyük/küçük ve Türkçe/aksanlı harf farkı yok; noktalama boşluğa, çoklu boşluk teke. */
export function tfKatla(v: unknown): string {
  if (v === null || v === undefined) return ''
  const s = String(v).normalize('NFC')
  let out = ''
  for (const c of s) {
    let h = KATLA_OZEL[c]
    if (h === undefined) {
      let ayrik = ''
      for (const x of c.normalize('NFKD')) if (!BIRLESEN.test(x)) ayrik += x
      h = [...ayrik.toLowerCase()].filter((x) => HARF_RAKAM.test(x)).join('')
    }
    out += h || (BIRLESEN.test(c) ? '' : ' ')
  }
  return out.split(/\s+/).filter(Boolean).join(' ')
}

/** Python `repr(float)`: üstel yazım 1e-04'ten küçük ve 1e16'dan büyükte, üs en az iki hane (`1e-05`, `1.5e+16`). */
function pyFloatRepr(x: number): string {
  if (Number.isNaN(x)) return 'nan'
  if (!Number.isFinite(x)) return x > 0 ? 'inf' : '-inf'
  const [m, e] = x.toExponential().split('e') as [string, string]
  const us = Number(e)
  if (us >= -4 && us < 16) return String(x) // JS sabit yazımı [-7, 21) aralığında; Python'unki [-4, 16)
  return `${m}e${us < 0 ? '-' : '+'}${String(Math.abs(us)).padStart(2, '0')}`
}

/** Sunucu `str(int(x))` / `repr(x)`: tam sayı değerli sayı tam hanesiyle (1e21 → 1000…0), kesirli Python yazımıyla. */
function pySayiMetni(x: number): string {
  return Number.isInteger(x) ? BigInt(x).toString() : pyFloatRepr(x)
}

/** Python `str(v)` (tf karşılaştırmasında görülen biçim): sayı Python yazımıyla, mantıksal True/False. */
function pyStr(v: unknown): string {
  if (typeof v === 'number') return pySayiMetni(v)
  if (typeof v === 'boolean') return v ? 'True' : 'False'
  return String(v)
}

const PY_FLOAT = /^[+-]?(?:(?:\d(?:_?\d)*)?\.\d(?:_?\d)*|\d(?:_?\d)*\.?)(?:[eE][+-]?\d(?:_?\d)*)?$/
const TR_SAYI = /^(?:-?\d{1,3}(?:\.\d{3})*(?:,\d+)?|-?\d+,\d+)$/

/** Sunucu `_sayi`: sayı ya da null; sonsuz/NaN sayı değil; "1.234,5" Türkçe yazım. */
export function tfSayi(v: unknown): number | null {
  if (v === null || v === undefined) return null
  if (typeof v === 'boolean') return v ? 1 : 0
  if (typeof v === 'number') return Number.isFinite(v) ? v : null
  const s = boslukKirp(String(v))
  if (!s) return null
  if (PY_FLOAT.test(s)) {
    const x = Number(s.replace(/_/g, ''))
    return Number.isFinite(x) ? x : null
  }
  if (TR_SAYI.test(s)) {
    const x = Number(s.replace(/\./g, '').replace(',', '.'))
    return Number.isFinite(x) ? x : null
  }
  return null
}

const artikYil = (y: number) => (y % 4 === 0 && y % 100 !== 0) || y % 400 === 0
const iki = (n: number) => String(n).padStart(2, '0')
/** Gün sırası (UTC gün sayısı) → YYYY-AA-GG; 1..9999 yılı dışı null (Python `date` sınırı). */
function gunIso(gun: number): string | null {
  const d = new Date(gun * 86_400_000)
  const y = d.getUTCFullYear()
  if (y < 1 || y > 9999) return null
  return `${String(y).padStart(4, '0')}-${iki(d.getUTCMonth() + 1)}-${iki(d.getUTCDate())}`
}

/**
 * Python 3.11+ `date.fromisoformat` (C gerçeklemesi): UTF-8 bayt uzunluğu 7, 8 ya da 10 · YYYY-AA-GG, YYYYAAGG,
 * YYYY-Www(-G), YYYYWww(G) · ayrıştırılan kısımdan sonraki fazlalık yok sayılır ("20240115 1" → 2024-01-15).
 */
function pyIsoTarih(s: string): string | null {
  try {
    encodeURIComponent(s) // eşsiz vekil (lone surrogate) UTF-8'e çevrilemez → Python da reddeder
  } catch {
    return null
  }
  const bayt = new TextEncoder().encode(s).length
  if (bayt !== 7 && bayt !== 8 && bayt !== 10) return null
  let p = 0
  const rakam = (n: number): number | null => {
    const parca = s.slice(p, p + n)
    if (!new RegExp(`^[0-9]{${n}}$`).test(parca)) return null
    p += n
    return Number(parca)
  }
  const yil = rakam(4)
  if (yil === null) return null
  const ayrac = s[p] === '-'
  if (ayrac) p++
  if (s[p] === 'W') {
    p++
    const hafta = rakam(2)
    if (hafta === null) return null
    let gun = 1
    if (p < bayt) {
      if (ayrac && s[p++] !== '-') return null
      const g = rakam(1)
      if (g === null) return null
      gun = g
    }
    const ocak1 = Date.UTC(yil, 0, 1) / 86_400_000
    const ocak1Gunu = (new Date(ocak1 * 86_400_000).getUTCDay() + 6) % 7 // pazartesi = 0
    if ((hafta <= 0 || hafta >= 53) && !(hafta === 53 && (ocak1Gunu === 3 || (ocak1Gunu === 2 && artikYil(yil))))) return null
    if (gun <= 0 || gun >= 8) return null
    const hafta1Pazartesi = ocak1 - ocak1Gunu + (ocak1Gunu > 3 ? 7 : 0)
    return gunIso(hafta1Pazartesi + (hafta - 1) * 7 + gun - 1)
  }
  const ay = rakam(2)
  if (ay === null) return null
  if (ayrac && s[p++] !== '-') return null
  const gun = rakam(2)
  if (gun === null || yil < 1 || ay < 1 || ay > 12) return null
  if (gun < 1 || gun > [31, artikYil(yil) ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][ay - 1]!) return null
  return `${String(yil).padStart(4, '0')}-${iki(ay)}-${iki(gun)}`
}

/** Sunucu `_tarih`: ilk 10 karakter `date.fromisoformat` ile (YYYY-AA-GG, YYYYAAGG, ISO hafta) ve ≥ 1990-01-01 (yer tutucu tarih "veri yok"). */
export function tfTarih(v: unknown): string | null {
  if (v === null || v === undefined) return null
  const iso = pyIsoTarih([...boslukKirp(pyStr(v))].slice(0, 10).join(''))
  return iso !== null && iso >= MIN_GERCEK_TARIH ? iso : null
}

/** Sunucu `normal`: değerin karşılaştırma biçimi; null = boş (veri yok). */
export function tfNormal(sutunTuru: SutunTuru, v: unknown): string | number | null {
  const tur = filtreTuru(sutunTuru)
  if (v === null || v === undefined) return null
  if (tur === 'sayi' || tur === 'para') return tfSayi(v)
  if (tur === 'tarih') return tfTarih(v)
  if (tur === 'evet_hayir') {
    if (typeof v === 'string') {
      const s = boslukKirp(v)
      if (!s) return null
      const n = tfSayi(s)
      return (n !== null ? n !== 0 : ['evet', 'e', 'true', 'var'].includes(tfKatla(s))) ? '1' : '0'
    }
    return v ? '1' : '0'
  }
  const s = boslukKirp(pyStr(v))
  return s || null
}

/** Sunucu `kova`: değer listesinin ve in/nin karşılaştırmasının anahtarı. */
export function tfKova(n: string | number | null): string {
  if (n === null) return ''
  if (typeof n === 'number') return pySayiMetni(n)
  return n
}

const gunMetni = (d: Date) => d.toISOString().slice(0, 10)
/** Sunucu `_goreli`: göreli tarih → [op, arg] (veri tarihine göre; `ref` YYYY-AA-GG). "termini geçmiş" burada DEĞİL:
 *  tarih karşılaştırması değil açık-kalem kuralıdır (tfHazirla → tfTerminGecmis, Tur 47-C). */
export function tfGoreli(op: string, ref: string): ['arasinda', [string, string]] {
  const [y, m, g] = ref.split('-').map(Number) as [number, number, number]
  const U = (yy: number, mm: number, dd: number) => new Date(Date.UTC(yy, mm, dd))
  let a: Date
  let b: Date
  if (op === 'bu_ay') [a, b] = [U(y, m - 1, 1), U(y, m, 0)]
  else if (op === 'son_30') [a, b] = [U(y, m - 1, g - 29), U(y, m - 1, g)]
  else if (op === 'bu_ceyrek') {
    const c = Math.floor((m - 1) / 3) * 3
    a = U(y, c, 1)
    b = U(y, c + 3, 0)
  } else if (op === 'bu_yil') [a, b] = [U(y, 0, 1), U(y, 11, 31)]
  else [a, b] = [U(y - 1, 0, 1), U(y - 1, 11, 31)]
  return ['arasinda', [gunMetni(a), gunMetni(b)]]
}

export interface HazirKosul {
  anahtar: string
  op: string
  tur: SutunTuru
  /** in/nin: kova kümesi · arasinda: [a, b] · tek değer · bos/dolu: null */
  arg: Set<string> | [string | number, string | number] | string | number | null
}

const KOSUL_OP: readonly string[] = ['in', 'nin', 'icerir', 'baslar', 'esit', 'esit_degil', 'bos', 'dolu']
const SAYISAL_OP: readonly string[] = ['in', 'nin', 'esit', 'esit_degil', 'gt', 'ge', 'lt', 'le', 'arasinda', 'bos', 'dolu']
/** Sunucu `TUR_OPLARI`: sütun türünün kabul ettiği koşullar. */
export const TUR_OPLARI: Readonly<Record<SutunTuru, readonly string[]>> = {
  metin: KOSUL_OP,
  durum: KOSUL_OP,
  evet_hayir: ['in', 'nin', 'esit', 'bos', 'dolu'],
  sayi: SAYISAL_OP,
  para: SAYISAL_OP,
  tarih: [...SAYISAL_OP, ...GORELI_TARIH],
  kod: KOSUL_OP,
  not: KOSUL_OP,
  tutar: SAYISAL_OP,
}

function tekDeger(tur: FiltreTuru, deger: string): string | number | null {
  if (tur === 'sayi' || tur === 'para') return tfSayi(deger)
  if (tur === 'tarih') return /^\d{4}-\d{2}-\d{2}$/.test(boslukKirp(deger)) ? tfTarih(deger) : null
  if (tur === 'evet_hayir') return tfNormal(tur, deger)
  return tfKatla(deger) || null
}

/** Sunucu `kosul_kur`: koşul → hazır argüman; sunucunun 400 vereceği koşul (tür/op uyuşmaz, boş değer) → null. */
export function tfHazirla(s: Pick<KatalogSutun, 'anahtar' | 'tur'> & { filtrelenir?: boolean }, f: TabloFiltresi, ref?: string): HazirKosul | null {
  if (s.filtrelenir === false || !TUR_OPLARI[s.tur].includes(f.op)) return null
  const tur = filtreTuru(s.tur)
  const k = (op: string, arg: HazirKosul['arg']): HazirKosul => ({ anahtar: f.anahtar, op, tur, arg })
  if (f.op === 'termin_gecmis') {
    // Sunucu `kosul_kur`: yalnız termin sütununda (başka tarih sütununda 400); satır kuralı tfSatirUyar'da (açık kalem)
    return s.anahtar === TERMIN_SUTUNU ? k('termin_gecmis', ref ?? bugunIso()) : null
  }
  if ((GORELI_TARIH as readonly string[]).includes(f.op)) {
    const [op, arg] = tfGoreli(f.op, ref ?? bugunIso())
    return k(op, arg)
  }
  if (f.op === 'bos' || f.op === 'dolu') return k(f.op, null)
  if (f.op === 'in' || f.op === 'nin') {
    if (f.degerler.length + (f.bos ? 1 : 0) > DEGER_EN_COK) return null // sunucu: bir sütunda en çok 200 değer (400)
    const kume = new Set<string>()
    for (const ham of [...f.degerler, ...(f.bos ? [''] : [])]) {
      const v = boslukKirp(ham)
      if (tur === 'para' && v === KUR_YOK) kume.add(KUR_YOK)
      else if (!v) kume.add('')
      else {
        const n = tfNormal(tur, v)
        if (n === null) return null
        kume.add(tfKova(n))
      }
    }
    return k(f.op, kume)
  }
  if (f.op === 'arasinda') {
    if (f.degerler.length !== 2) return null // sunucu: arasında iki değer ister (400)
    const a = tekDeger(tur, f.degerler[0] ?? '')
    const b = tekDeger(tur, f.degerler[1] ?? '')
    if (a === null || b === null) return null
    return k(f.op, a <= b ? [a, b] : [b, a])
  }
  if (['gt', 'ge', 'lt', 'le'].includes(f.op) && !['sayi', 'para', 'tarih'].includes(tur)) return null
  const t = tekDeger(tur, f.degerler[0] ?? '')
  return t === null ? null : k(f.op, t)
}

/** Sunucu `uyar`: TEK KOŞUL KURALI. `kurYok`: para sütununda satırın kuru yok. */
export function tfUyar(k: HazirKosul, v: unknown, kurYok?: boolean): boolean {
  const { op, arg } = k
  const tur = filtreTuru(k.tur)
  if (tur === 'para' && kurYok) {
    if (op === 'in') return (arg as Set<string>).has(KUR_YOK)
    if (op === 'nin') return !(arg as Set<string>).has(KUR_YOK)
    return false
  }
  const n = tfNormal(tur, v)
  if (op === 'bos') return n === null
  if (op === 'dolu') return n !== null
  if (op === 'in') return (arg as Set<string>).has(tfKova(n))
  if (op === 'nin') return !(arg as Set<string>).has(tfKova(n))
  if (n === null) return op === 'esit_degil'
  if (tur === 'metin' || tur === 'durum') {
    const kk = tfKatla(n)
    const a = arg as string
    if (op === 'icerir') return kk.includes(a)
    if (op === 'baslar') return kk.startsWith(a)
    if (op === 'esit') return kk === a
    if (op === 'esit_degil') return kk !== a
    return false
  }
  if (tur === 'evet_hayir') return op === 'esit' && n === arg
  const a = arg as string | number
  if (op === 'esit') return n === a
  if (op === 'esit_degil') return n !== a
  if (op === 'gt') return n > a
  if (op === 'ge') return n >= a
  if (op === 'lt') return n < a
  if (op === 'le') return n <= a
  if (op === 'arasinda') {
    const [x, y] = arg as [string | number, string | number]
    return x <= n && n <= y
  }
  return false
}

/** Satırın bir sütundaki değeri (ve para sütununda kur yok bayrağı) — çağıran verir. */
export interface TfOkuyucu<T> {
  deger: (row: T, anahtar: string) => unknown
  kurYok?: (row: T, anahtar: string) => boolean
}

/** tf listesi → hazır koşullar; sunucunun reddedeceği (bilinmeyen sütun, tür uyuşmazlığı) `gecersiz`de, uygulanmaz. */
export function tfKosullari(
  katalog: Pick<Katalog, 'sutunlar'>,
  filtreler: readonly TabloFiltresi[],
  ref?: string,
): { kosullar: HazirKosul[]; gecersiz: TabloFiltresi[] } {
  // Sunucu `tf_coz`: TF_EN_COK'tan fazla tf → isteğin TAMAMI 400 (hiçbiri uygulanmaz)
  if (filtreler.length > TF_EN_COK) return { kosullar: [], gecersiz: [...filtreler] }
  const by = new Map(katalog.sutunlar.map((s) => [s.anahtar, s]))
  const kosullar: HazirKosul[] = []
  const gecersiz: TabloFiltresi[] = []
  for (const f of filtreler) {
    const s = by.get(f.anahtar)
    const k = s ? tfHazirla(s, f, ref) : null
    if (k) kosullar.push(k)
    else gecersiz.push(f)
  }
  return { kosullar, gecersiz }
}

/** Sunucu `TERMIN_SUTUNU`: "termini geçmiş" yalnız bu sütunda (kalem satırı). */
export const TERMIN_SUTUNU = 'promised_date'
const KAPANDI_DEGERI = 'kapandi'

/**
 * Sunucu `_termin_gecmis_py` (metrikler.termin_gecmis_sql'in eşi; Tur 47): gecikmiş AÇIK kalem — açık = `icgoru._bekleyen`
 * (= ACIK_KALEM: stok girişi boş VEYA teslim durumu 'Kısmen'; iptal/kapandı değil) VE termin < veri tarihi.
 * Satırda stok giriş sütunu yoksa (sunucu: KeyError — sessiz "açık" yok) koşul tutmaz.
 */
export function tfTerminGecmis<T>(row: T, ref: string, oku: TfOkuyucu<T>): boolean {
  const v = oku.deger(row, TERMIN_SUTUNU)
  const t = v === null || v === undefined ? null : pyIsoTarih([...boslukKirp(pyStr(v))].slice(0, 10).join(''))
  if (t === null || !(t < ref)) return false
  const st = oku.deger(row, 'stock_entry_date')
  if (st === undefined) return false
  const stokBos = st === null || boslukKirp(pyStr(st)) === ''
  const ds = oku.deger(row, 'delivery_status')
  const durum = oku.deger(row, 'line_status')
  return (stokBos || ds === 'Kısmen') && durum !== 'iptal' && durum !== KAPANDI_DEGERI
}

/** Sunucu `satir_uyar`: aynı sütunun koşulları VEYA, farklı sütunlar VE; `haric` sütun atlanır (değer listesi). */
export function tfSatirUyar<T>(row: T, kosullar: readonly HazirKosul[], oku: TfOkuyucu<T>, haric?: string): boolean {
  const gruplar = new Map<string, HazirKosul[]>()
  for (const k of kosullar) if (k.anahtar !== haric) gruplar.set(k.anahtar, [...(gruplar.get(k.anahtar) ?? []), k])
  for (const [anahtar, grup] of gruplar) {
    const v = oku.deger(row, anahtar)
    const ky = oku.kurYok?.(row, anahtar)
    if (!grup.some((k) => (k.op === 'termin_gecmis' ? tfTerminGecmis(row, k.arg as string, oku) : tfUyar(k, v, ky)))) return false
  }
  return true
}

/** Sunucu `tf_python`: satırları tablo filtresiyle süzer (istemci tarafı tek giriş). */
export function tfSuz<T>(rows: readonly T[], kosullar: readonly HazirKosul[], oku: TfOkuyucu<T>, haric?: string): T[] {
  if (kosullar.length === 0) return [...rows]
  return rows.filter((r) => tfSatirUyar(r, kosullar, oku, haric))
}

function ceyrek(xs: number[], p: number): number {
  if (xs.length === 1) return xs[0]!
  const i = (xs.length - 1) * p
  const a = Math.floor(i)
  const b = Math.min(a + 1, xs.length - 1)
  return Number((xs[a]! + (xs[b]! - xs[a]!) * (i - a)).toFixed(4))
}

/** Sunucu `deger_listesi`: (değer, kur yok) çiftlerinden sözleşme biçimi (ham JSON; `parseDegerListesi` okur). */
export function tfDegerListesi(
  s: Pick<KatalogSutun, 'tur'>,
  ciftler: Iterable<readonly [unknown, boolean | undefined]>,
  ara?: string,
  etiketler?: Readonly<Record<string, string>>,
): Record<string, unknown> {
  const sayac = new Map<string, number>()
  let bos = 0
  let kurYok = 0
  const sayilar: number[] = []
  const tur = filtreTuru(s.tur)
  for (const [v, ky] of ciftler) {
    if (tur === 'para' && ky) {
      kurYok++
      continue
    }
    const n = tfNormal(tur, v)
    if (n === null) {
      bos++
      continue
    }
    if (tur === 'sayi' || tur === 'para') sayilar.push(n as number)
    const k = tfKova(n)
    sayac.set(k, (sayac.get(k) ?? 0) + 1)
  }
  const etiket: Readonly<Record<string, string>> = etiketler ?? (tur === 'evet_hayir' ? EVET_HAYIR_AD : {})
  const ka = ara ? tfKatla(ara) : ''
  const liste = [...sayac].filter(([k]) => !ka || tfKatla(k).includes(ka) || tfKatla(etiket[k] ?? '').includes(ka))
  liste.sort((x, y) => y[1] - x[1] || (x[0] < y[0] ? -1 : x[0] > y[0] ? 1 : 0))
  const out: Record<string, unknown> = {
    degerler: liste.slice(0, DEGER_EN_COK).map(([deger, sayi]) => ({ deger, ...(deger in etiket ? { ad: etiket[deger] } : {}), sayi })),
    bos,
    toplam_farkli: liste.length,
    kesik: liste.length > DEGER_EN_COK,
  }
  if (tur === 'sayi' || tur === 'para') {
    const xs = [...sayilar].sort((a, b) => a - b)
    Object.assign(out, {
      min: xs.length ? xs[0] : null,
      max: xs.length ? xs[xs.length - 1] : null,
      ceyrekler: xs.length ? [0.25, 0.5, 0.75].map((p) => ceyrek(xs, p)) : [],
      esikler: [...ESIKLER],
      esik_ustu: ESIKLER.map((e) => xs.filter((x) => x >= e).length),
    })
  }
  if (tur === 'para') out.kur_yok = kurYok
  return out
}

export interface IstemciSutunTanimi {
  anahtar: string
  ad: string
  tur: SutunTuru
  grup?: string
  filtrelenir?: boolean
  gorunur?: boolean
  veriYok?: boolean
  kural?: string
}

/** İstemci tablosunun sütun tanımından katalog (sunucu kataloğu olmayan tablolar). Sıra korunur; ilk sütun sabit. */
export function istemciKatalogu(tablo: string, sutunlar: readonly IstemciSutunTanimi[]): Katalog {
  return {
    tablo,
    gruplar: [],
    sutunlar: sutunlar.map((s) => ({
      anahtar: s.anahtar,
      ad: s.ad,
      grup: s.grup ?? 'diger',
      tur: s.tur,
      varsayilanGorunur: s.gorunur !== false,
      filtrelenir: s.filtrelenir !== false,
      siralanir: false,
      veriYok: s.veriYok === true,
      ...(s.kural ? { kural: s.kural } : {}),
    })),
  }
}

/** Bugünün tarihi (yerel gün) ISO — göreli tarih referansı verilmeyen istemci tablosu için (sunucu `date.today()`). */
export function bugunIso(): string {
  const d = new Date()
  const iki = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${iki(d.getMonth() + 1)}-${iki(d.getDate())}`
}

/** Ekran tablosu satır anahtarı (istemci filtresi → Excel `satir=`): parçalar `|` ile, boş parça boş metin.
 *  Sunucu `export.satir_anahtari` ile AYNI biçim. */
export function satirAnahtari(...parcalar: unknown[]): string {
  return parcalar.map((p) => (p === null || p === undefined ? '' : String(p))).join('|')
}

/** Excel isteğine ekrandaki istemci filtresi: süzülmüşse `satir_suz=dahil` + anahtarlar + okunuş; değilse boş. */
export function excelSatirSuzgeci(anahtarlar: readonly string[] | null, etiketler: readonly string[] = []): Record<string, string | string[]> {
  if (anahtarlar === null) return {}
  return { satir_suz: 'dahil', satir: [...anahtarlar], ...(etiketler.length ? { filtre: [...etiketler] } : {}) }
}
