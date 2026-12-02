import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { useLocation, useSearchParams } from 'react-router'
import { useApiGet } from '../api/query'
import {
  Bilgi,
  Button,
  Chip,
  ConditionList,
  DateRange,
  DismissChip,
  FacetChoiceList,
  FacetFieldList,
  FacetSheet,
  FacetValuePicker,
  FilterBar as DuiFilterBar,
  Icon,
  MQ_PHONE,
  PersonaBand,
  Swatch,
  fmtAmount,
  fmtDec,
  fmtPct,
  sayiGirdisi,
  useMedia,
  type FacetField,
  type FacetValue,
  type FilterBarChip,
  type SeriesTone,
} from '../ui'
import { useCurrentUser } from '../auth/MeContext'
import { TESIS_ALANI, tesisSecimi, useFilters, useTesisListesi } from './filters'
import { yearOptions, type Company } from './FilterBar'
import { BenimDugmesi, BenimPanelSatiri, GozuyleSecici, adKodu, benimSecimi } from './BenimVerilerim'
import {
  ALAN_TURLERI,
  DEGERSIZ,
  GORELI,
  KOSUL_ADI,
  TUR_ISARETI,
  TUR_KOSULLARI,
  VARSAYILAN_KOSUL,
  boslukKirp,
  formatF,
  kosulMetni,
  listeMetni,
  secimAnahtari,
  secimBos,
  secimCumlesi,
  yazSuzgecler,
  type AlanSecimi,
  type AlanTuru,
  type Kosul,
} from './suzgec'

/**
 * Süzgeç v2 (Mesaj 34, Tur 46-B): panel üç sütun — alan · koşul · değer (telefonda tek sütun alt sayfa). Firma ve Yıl
 * panelin ilk iki bölümü (Tur 6 K2); ardından sipariş düzeyi, kalem düzeyi ve içeri aktarılmış alanlar, türü küçük
 * işaretle. Koşul sözlüğü türe göre (liste · metin · sayı/para · tarih), Mesaj 30 tablo filtresiyle aynı. Klasik
 * seçimde alan içinde VEYA; alanlar ve koşullu süzgeçler arası VE. Her çipte o çipe kadar kalan sipariş sayısı (huni).
 */

// ── Sunucu gövdelerinin çalışma anı süzgeçleri (şemada gövde tipi yok) ────────────────────────────
export interface AlanBilgisi {
  field: string
  label: string
  group: 'taninan' | 'serbest'
  level: 'siparis' | 'kalem'
  unit: string
  filled: number
  total: number
  pct: number | null
  distinct_values: number
  /** SOZLESME Tur 46: liste · metin · sayi · para · tarih (eski yanıtta yok → liste) */
  tur: AlanTuru
}

export function parseFields(raw: unknown): { fields: AlanBilgisi[]; hidden: { field: string; label: string }[] } {
  const out: AlanBilgisi[] = []
  const hidden: { field: string; label: string }[] = []
  if (!raw || typeof raw !== 'object') return { fields: out, hidden }
  const { fields, hidden_empty } = raw as { fields?: unknown; hidden_empty?: unknown }
  if (Array.isArray(fields)) {
    for (const f of fields) {
      if (!f || typeof f !== 'object') continue
      const o = f as Record<string, unknown>
      if (typeof o.field !== 'string' || typeof o.label !== 'string') continue
      out.push({
        field: o.field,
        label: o.label,
        group: o.group === 'serbest' ? 'serbest' : 'taninan',
        level: o.level === 'kalem' ? 'kalem' : 'siparis',
        unit: typeof o.unit === 'string' ? o.unit : 'kayıt',
        filled: typeof o.filled === 'number' ? o.filled : 0,
        total: typeof o.total === 'number' ? o.total : 0,
        pct: typeof o.pct === 'number' ? o.pct : null,
        distinct_values: typeof o.distinct_values === 'number' ? o.distinct_values : 0,
        tur: (ALAN_TURLERI as readonly unknown[]).includes(o.tur) ? (o.tur as AlanTuru) : 'liste',
      })
    }
  }
  if (Array.isArray(hidden_empty)) {
    for (const h of hidden_empty) {
      if (h && typeof h === 'object' && typeof (h as { field?: unknown }).field === 'string') {
        const { field, label } = h as { field: string; label?: unknown }
        hidden.push({ field, label: typeof label === 'string' ? label : field })
      }
    }
  }
  return { fields: out, hidden }
}

export interface DegerListesi {
  label: string
  total: number
  values: FacetValue[]
  empty: { count: number; share: number | null }
  dominant: { label: string; share: number } | null
  truncated: boolean
  distinct: number
  level: 'siparis' | 'kalem'
}

export function parseValues(raw: unknown): DegerListesi | null {
  if (!raw || typeof raw !== 'object') return null
  const o = raw as Record<string, unknown>
  if (!Array.isArray(o.values) || typeof o.total !== 'number') return null
  const values: FacetValue[] = []
  for (const v of o.values) {
    if (!v || typeof v !== 'object') continue
    const x = v as Record<string, unknown>
    if (typeof x.value !== 'string' || typeof x.count !== 'number') continue
    const label = typeof x.label === 'string' && x.label ? x.label : x.value
    values.push({ key: x.value, label, code: label !== x.value ? x.value : undefined, count: x.count, share: typeof x.share === 'number' ? x.share : null })
  }
  const e = (o.empty ?? {}) as Record<string, unknown>
  const d = o.dominant as Record<string, unknown> | null
  return {
    label: typeof o.label === 'string' ? o.label : '',
    total: o.total,
    values,
    empty: { count: typeof e.count === 'number' ? e.count : 0, share: typeof e.share === 'number' ? e.share : null },
    dominant: d && typeof d.share === 'number' && typeof d.label === 'string' ? { label: d.label, share: d.share } : null,
    truncated: o.truncated === true,
    distinct: typeof o.distinct_values === 'number' ? o.distinct_values : values.length,
    level: o.level === 'kalem' ? 'kalem' : 'siparis',
  }
}

export interface SayiOzeti {
  orders: number
  base: number
  filters: { field: string; label: string; text: string; valueLabels: string[]; empty: boolean; level?: 'siparis' | 'kalem' }[]
  without: { kind: string; field: string; label: string; orders: number }[]
  /** Tur 46-A/D: iptal dışı kalem (kalem süzgecinde yalnız eşleşen) · TL tutar (yoksa null = veri yok) · kur yok kalem */
  kalem: number | null
  tutarTry: number | null
  kurYok: number
  /** Tur 46-D (KAPI eki): tutarı boş kalem — tutara girmez, sayılır */
  tutarBos: number
  /** `?adim=1`: çip sırasıyla kümülatif sipariş (huni); istenmediyse null */
  adimlar: number[] | null
}

export function parseCount(raw: unknown): SayiOzeti | null {
  if (!raw || typeof raw !== 'object') return null
  const o = raw as Record<string, unknown>
  if (typeof o.orders !== 'number') return null
  const filters: SayiOzeti['filters'] = []
  for (const f of Array.isArray(o.filters) ? o.filters : []) {
    if (!f || typeof f !== 'object') continue
    const x = f as Record<string, unknown>
    if (typeof x.field !== 'string' || typeof x.label !== 'string') continue
    const vl = Array.isArray(x.value_labels) ? x.value_labels.filter((s): s is string => typeof s === 'string') : []
    filters.push({
      field: x.field,
      label: x.label,
      text: typeof x.text === 'string' ? x.text : '',
      valueLabels: vl,
      empty: x.empty === true,
      level: x.level === 'kalem' ? 'kalem' : x.level === 'siparis' ? 'siparis' : undefined,
    })
  }
  const without: SayiOzeti['without'] = []
  for (const w of Array.isArray(o.without) ? o.without : []) {
    if (!w || typeof w !== 'object') continue
    const x = w as Record<string, unknown>
    if (typeof x.field === 'string' && typeof x.label === 'string' && typeof x.orders === 'number' && typeof x.kind === 'string') {
      without.push({ kind: x.kind, field: x.field, label: x.label, orders: x.orders })
    }
  }
  const adimlar = Array.isArray(o.adimlar)
    ? o.adimlar.map((a) => (a && typeof a === 'object' && typeof (a as { orders?: unknown }).orders === 'number' ? (a as { orders: number }).orders : null))
    : null
  return {
    orders: o.orders,
    base: typeof o.base_orders === 'number' ? o.base_orders : o.orders,
    filters,
    without,
    kalem: typeof o.kalem === 'number' ? o.kalem : null,
    tutarTry: typeof o.tutar_try === 'number' ? o.tutar_try : null,
    kurYok: typeof o.kur_yok === 'number' ? o.kur_yok : 0,
    tutarBos: typeof o.tutar_bos === 'number' ? o.tutar_bos : 0,
    adimlar: adimlar && adimlar.every((x): x is number => x !== null) ? adimlar : null,
  }
}

/** Bant sayıları (karar 8): "318 sipariş · 1.204 kalem · 7,8 Mn TL" — tutar yoksa "veri yok", kur yok kalem notu. */
export function bantMetni(s: SayiOzeti): string {
  const p = [`${s.orders.toLocaleString('tr-TR')} sipariş`]
  if (s.kalem !== null) p.push(`${s.kalem.toLocaleString('tr-TR')} kalem`)
  p.push(s.tutarTry === null ? 'tutar veri yok' : (fmtAmount(s.tutarTry, 'TL') ?? 'tutar veri yok'))
  if (s.kurYok > 0) p.push(`kur yok ${s.kurYok.toLocaleString('tr-TR')} kalem`)
  if (s.tutarBos > 0) p.push(`${s.tutarBos.toLocaleString('tr-TR')} kalemde tutar yok`)
  return p.join(' · ')
}

export function alanMeta(f: AlanBilgisi): string {
  const pct = f.pct === null ? '' : ` · %${fmtDec(Math.round(f.pct), 0) ?? ''} dolu`
  return `${f.distinct_values.toLocaleString('tr-TR')} değer${pct}`
}

/** Çipin değer metni: sunucu etiketleri (tedarikçi adı gibi) varsa onlar, yoksa ham değer. Koşulluda "PO001 hariç" vb. */
export function cipMetni(s: AlanSecimi, etiketler?: string[], tur?: AlanTuru): string {
  if (s.op) return kosulMetni(s, tur, etiketler)
  const v = etiketler && etiketler.length === s.degerler.length ? etiketler : s.degerler
  return listeMetni(v, s.bos)
}

/**
 * Huni (karar 2): her çipe kadar kalan sipariş — Tur 46-D: TEK istekten (`/api/filters/count?adim=1` → `adimlar`,
 * `f` sırasıyla kümülatif). Çip başına istek yok. Hesaplanırken `null` (eski sayı yok).
 */
/**
 * Süzgeç sayımı (`/api/filters/count?adim=1`) — çubuk (sayı + huni) ve SuzgecKapsami (kapsam cümlesi, 0 kayıt) AYNI
 * react-query anahtarını kullanır: tek istek (Tur 47-C; önceden SuzgecKapsami `adim`sız ayrı istek atıyordu).
 */
export function useSuzgecSayimi() {
  const { suzgec, apiQuery } = useFilters()
  return useApiGet('/api/filters/count', { query: { ...apiQuery, adim: true } }, { enabled: suzgec.f.length > 0 })
}

function huniOku(q: { data: unknown; isError: boolean; isFetching: boolean; refetch: () => unknown }, n: number) {
  const a = q.isFetching ? null : (parseCount(q.data)?.adimlar ?? null)
  const sayilar = Array.from({ length: n }, (_, i) => (a && a.length === n ? (a[i] ?? null) : null))
  return { sayilar, hata: q.isError, yenile: () => void q.refetch() }
}

// ── Taslak (açık alanın koşulu ve değeri) ───────────────────────────────────────────────────────
interface Taslak {
  op: Kosul
  secili: Set<string>
  bos: boolean
  /** tek değer / alt sınır (sayıda kullanıcının yazdığı "10.000", tarihte ISO) */
  a: string
  /** üst sınır */
  b: string
}

const sayisal = (tur: AlanTuru) => tur === 'sayi' || tur === 'para'
const NF = new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 4 })
const yazilim = (tur: AlanTuru, v: string) => (sayisal(tur) && v !== '' && Number.isFinite(Number(v)) ? NF.format(Number(v)) : v)

function taslakKur(s: AlanSecimi | undefined, tur: AlanTuru): Taslak {
  if (!s) return { op: VARSAYILAN_KOSUL[tur], secili: new Set(), bos: false, a: '', b: '' }
  const op: Kosul = s.op ?? 'in'
  if (op === 'in' || op === 'nin') return { op, secili: new Set(s.degerler), bos: s.bos, a: '', b: '' }
  return { op, secili: new Set(), bos: false, a: yazilim(tur, s.degerler[0] ?? ''), b: yazilim(tur, s.degerler[1] ?? '') }
}

/** Taslak → seçim; eksik/geçersiz (sayı değil, boş metin) → null. Sayı API'ye DÜZ gider ("10.000" → 10000). */
function taslakSecim(alan: string, tur: AlanTuru, t: Taslak): AlanSecimi | null {
  if (t.op === 'in' || t.op === 'nin') {
    const s: AlanSecimi = t.op === 'nin' ? { alan, degerler: [...t.secili], bos: t.bos, op: 'nin' } : { alan, degerler: [...t.secili], bos: t.bos }
    return secimBos(s) ? null : s
  }
  if (DEGERSIZ.includes(t.op)) return { alan, degerler: [], bos: false, op: t.op }
  const norm = (v: string) => (sayisal(tur) ? sayiGirdisi(v) : tur === 'tarih' ? v || null : boslukKirp(v) || null)
  if (t.op === 'arasinda') {
    const x = norm(t.a)
    const y = norm(t.b)
    return x && y ? { alan, degerler: [x, y], bos: false, op: 'arasinda' } : null
  }
  const x = norm(t.a)
  return x ? { alan, degerler: [x], bos: false, op: t.op } : null
}

const HARIC_KURALI = '“şunlar hariç”: seçilen değerler dışındaki her şey, (boş) dahil. Boşları da çıkarmak için (boş) satırını da işaretleyin.'

// ── Bileşen ─────────────────────────────────────────────────────────────────────────────────────
type Kaynak = 'cip' | 'liste'
type Adim = null | { step: 'alan' } | { step: 'deger'; alan: string } | { step: 'firma'; from: Kaynak } | { step: 'tesis'; from: Kaynak } | { step: 'yil'; from: Kaynak }

/** Firma/Yıl bölümlerinin alan listesindeki anahtarları (alan adlarıyla çakışmaz). */
const FIRMA = '__firma'
const TESIS = '__tesis'
/** Seçili tesis listede yok: kimlik gösterilmez, yetki mi kayıt mı olduğu da söylenmez (sunucu ayrımı sızdırmaz). */
export const TESIS_BILINMEZ = 'Yetkisiz ya da bulunamayan tesis'
const YIL = '__yil'

/**
 * Sayfa süzgeci çipi (Tur 10 T10B2): KPI kartının (ya da sekmenin) URL süzgeci — ör. `sekme=gecikmis`. Etkin süzgeç
 * satırında firma/yıl/alan çipleriyle AYNI dilde durur, rozet sayısına girer, "Temizle" onu da kaldırır (`params` silinir).
 */
export interface SayfaCipi {
  key: string
  label: string
  value: string
  /** çip kaldırılınca (ya da Temizle'de) URL'den silinecek parametreler */
  params: string[]
}

/** Ekran → kısmi uygulama notu (süzgeç bu ekranda kısmen uygulanıyorsa). Uyarı şeridi (SuzgecKapsami) ve şeridin (i)'si okur. */
export const SUZGEC_KISMI: Record<string, string> = {}

export interface SuzgecParcalari {
  /** üst çubukta aramanın yanındaki "Süzgeç" düğmesi + paneli (etkin süzgeç sayısı rozetli) */
  dugme: ReactNode
  /**
   * kişi bandı (Benim verilerim açıkken) + 40 px "Etkin süzgeç · tüm panel" satırı. Tur 48-K: Özet kısayolları
   * (Benim verilerim · Bir satınalmacının gözüyle) da bu şeritte; çip ve kısayol yoksa null — satır AÇILMAZ.
   */
  satir: ReactNode | null
  /** firma + yıl + alan kuralları (+ okunamayan); veri yetkisi ve yetki kilidi girmez */
  etkinSayi: number
}

/**
 * Tek "Süzgeç" paneli (Tur 6 K2 → Mesaj 34): ilk iki bölüm Firma ve Yıl, ardından alanlar. Mesaj 10: düğme üst
 * çubukta, çipler ayrı "Etkin süzgeç" satırında ve bu satır yalnız gösterilecek çip varken açılır. Satırda ETKİN
 * çipler: firma · yıl · alan kuralları (sayılı, kalem rozetli; bu ekranda uygulanamayan kesikli) · (kilitli) veri
 * yetkisi. Çip tıklanınca ilgili bölüm açılır, "×" kaldırır.
 */
export function useSuzgecCubugu({
  companies,
  companiesPending,
  companiesError,
  firmaRenk,
  sayfaCipleri = [],
}: {
  companies: Company[]
  companiesPending: boolean
  companiesError: boolean
  /** firma kimliği → X7 firma rengi (çipte renk karesi); rengi olmayan firmada kare çizilmez */
  firmaRenk?: Map<number, SeriesTone>
  /** sayfanın kart/sekme süzgeci çipleri (useSayfaCipi) — etkin süzgeç sayılır */
  sayfaCipleri?: SayfaCipi[]
}): SuzgecParcalari {
  const { firma, tesis, yil, setFirma, setTesis, setYil, suzgec } = useFilters()
  const me = useCurrentUser()
  const phone = useMedia(MQ_PHONE)
  const ekran = useLocation().pathname.split('/').filter(Boolean)[0] ?? ''
  const [, setSp] = useSearchParams()
  const [adim, setAdim] = useState<Adim>(null)
  const [taslak, setTaslak] = useState<Taslak>({ op: 'in', secili: new Set(), bos: false, a: '', b: '' })
  /** açık alanda düzenlenen mevcut seçimin anahtarı (yoksa yeni çip) */
  const [duzenlenen, setDuzenlenen] = useState<string | null>(null)
  const kapsam = useMemo(() => ({ company_id: firma ?? undefined, year: yil ?? undefined }), [firma, yil])
  const aktif = suzgec.secimler.length > 0 || suzgec.bozuk.length > 0
  const firmaAdi = (id: number) => companies.find((c) => c.id === id)?.label ?? `Firma #${id}`
  // Tek firmaya yetkili izleyici: sunucu yalnız o firmayı listeler → seçim yok, çip kilitli.
  const tekFirma = me.role !== 'admin' && !companiesPending && companies.length === 1 ? companies[0] : undefined
  const firmaKilitli = tekFirma !== undefined && (firma === null || firma === tekFirma.id)
  const firmaTon = firma !== null ? firmaRenk?.get(firma) : undefined
  const kilitTon = tekFirma ? firmaRenk?.get(tekFirma.id) : undefined
  // Tur 47-O: kendi adları kişi izni istemez (47-L, BenimVerilerim `kullanilabilir`) — izinsiz kullanıcıda da "Benim" çipi
  const benimAdlari = me.satinalmaciAdlari ?? []

  // alan bilgisi (ad, tür, düzey): süzgeçsiz liste — çipin türü kendi kapsamında boş kalsa da bilinir (useFilters ile ortak)
  const alanlarQ = useApiGet('/api/filters/fields', { query: kapsam }, { enabled: adim !== null || aktif })
  // Tur 90-A: menüdeki alanlar ve değer sayıları DİĞER çiplerle (Benim verilerim dahil) ölçülür — kendini seçen kullanıcı
  // başkalarının alanlarını/sayılarını görmez (sunucu: alanın kendi çipi kendini daraltmaz, /values ile aynı)
  const menuQ = useApiGet('/api/filters/fields', { query: { ...kapsam, f: suzgec.f.length ? suzgec.f : undefined } }, { enabled: adim !== null && suzgec.f.length > 0 })
  // Tur 77: tesis listesi yalnız panel açıkken ya da tesis seçiliyken istenir; kapı kapalıyken bölüm hiç çizilmez
  const tesisListesi = useTesisListesi(firma, yil, adim !== null || tesis !== null)
  const tesisSeciliAdi = tesis !== null ? tesisListesi.tesisler.find((t) => t.id === tesis)?.etiket : undefined
  // Çipin metni: liste gelmeden hüküm yok; listede yoksa kimlik yazılmaz
  const tesisCipAdi = tesisSeciliAdi ?? (tesisListesi.bekliyor ? '…' : TESIS_BILINMEZ)
  // Tur 77 (KAPI): listede yok diye süzgeç DÜŞMEZ. Düşseydi adres başka, ekran başka olurdu: yetkisiz tesis süzgeçsiz tüm
  // listeye dönerdi. Süzgeç kalır, sunucu 403 döner, ekran "Tesis süzgecini kaldır" der. Yalnız kapı kapalıyken düşer; firma
  // değişiminde `setFirma` aynı yazımda temizler. Geçmişe yeni adım yazılmaz: geri tuşu yine aynı yere düşerdi.
  const tesisKapiKapali = tesis !== null && tesisListesi.yuklendi && !tesisListesi.acik
  useEffect(() => {
    if (tesisKapiKapali) setTesis(null, { replace: true })
  }, [tesisKapiKapali, setTesis])
  const alanlar = useMemo(() => parseFields(alanlarQ.data), [alanlarQ.data])
  const menuSuzgecli = suzgec.f.length > 0
  const menu = useMemo(() => (menuSuzgecli ? parseFields(menuQ.data) : alanlar), [menuSuzgecli, menuQ.data, alanlar])
  const menuDurum = menuSuzgecli ? menuQ : alanlarQ
  const sayiQ = useSuzgecSayimi()
  const sayi = useMemo(() => parseCount(sayiQ.data), [sayiQ.data])
  const huni = huniOku(sayiQ, suzgec.f.length)

  const alanAdi = useCallback(
    (alan: string) =>
      alanlar.fields.find((f) => f.field === alan)?.label ??
      alanlar.hidden.find((f) => f.field === alan)?.label ??
      sayi?.filters.find((f) => f.field === alan)?.label ??
      alan.replace(/^alan:/, ''),
    [alanlar, sayi],
  )
  const alanBilgisi = (alan: string) => alanlar.fields.find((f) => f.field === alan)
  const turu = (alan: string): AlanTuru => alanBilgisi(alan)?.tur ?? 'liste'
  const kalemMi = (alan: string) => (alanBilgisi(alan)?.level ?? sayi?.filters.find((f) => f.field === alan)?.level) === 'kalem'

  const secilenAlan = adim?.step === 'deger' ? adim.alan : null
  const secilenTur: AlanTuru = secilenAlan ? turu(secilenAlan) : 'liste'
  const listeKosulu = taslak.op === 'in' || taslak.op === 'nin'
  const taslakS = secilenAlan ? taslakSecim(secilenAlan, secilenTur, taslak) : null
  // Taslakla sayı ("Uygula · N sipariş"): düzenlenen çip yerine taslak; diğer API'ye giden çipler aynen
  const digerF = useMemo(
    () => suzgec.giden.filter((s) => secimAnahtari(s) !== duzenlenen).map(formatF),
    [suzgec.giden, duzenlenen],
  )
  // elle useMemo YOK: taslakS her çizimde yeni nesne (React Compiler preserve-manual-memoization); dizi yalnız sorgu anahtarına gider
  const taslakF = taslakS ? [...digerF, formatF(taslakS)] : digerF
  const degerQ = useApiGet(
    '/api/filters/values',
    { query: { ...kapsam, field: secilenAlan ?? '', f: suzgec.f.length ? suzgec.f : undefined } },
    { enabled: secilenAlan !== null && secilenTur === 'liste' },
  )
  const degerler = useMemo(() => parseValues(degerQ.data), [degerQ.data])
  const taslakQ = useApiGet('/api/filters/count', { query: { ...kapsam, f: taslakF.length ? taslakF : undefined } }, { enabled: secilenAlan !== null })
  const taslakSayi = parseCount(taslakQ.data)?.orders
  const oncekiQ = useApiGet('/api/filters/count', { query: { ...kapsam, f: digerF.length ? digerF : undefined } }, { enabled: secilenAlan !== null })
  const oncekiSayi = parseCount(oncekiQ.data)?.orders

  const kapat = useCallback(() => setAdim(null), [])

  function alanAc(alan: string, anahtar?: string) {
    if (alan === FIRMA) return setAdim({ step: 'firma', from: 'liste' })
    if (alan === TESIS) return setAdim({ step: 'tesis', from: 'liste' })
    if (alan === YIL) return setAdim({ step: 'yil', from: 'liste' })
    const mevcut = anahtar
      ? suzgec.secimler.find((s) => secimAnahtari(s) === anahtar)
      : (suzgec.secimler.find((s) => s.alan === alan && (!s.op || s.op === 'nin')) ?? suzgec.secimler.find((s) => s.alan === alan))
    setTaslak(taslakKur(mevcut, turu(alan)))
    setDuzenlenen(mevcut ? secimAnahtari(mevcut) : null)
    setAdim({ step: 'deger', alan })
  }

  /** Çubuğun yazımı: verilen seçimler TAM (koşullu dahil) + okunamayan girdiler korunur. */
  function yaz(secimler: AlanSecimi[], bozukKalsin = true) {
    setSp((prev) => {
      const next = yazSuzgecler(prev, secimler)
      if (bozukKalsin) for (const b of suzgec.bozuk) next.append('f', b)
      return next
    })
  }

  /** Temizle: firma, yıl ve alan süzgeçleri tek adımda (kilitli veri yetkisi süzgeç değildir, kalır). */
  function temizle() {
    setSp((prev) => {
      const next = new URLSearchParams(prev)
      next.delete('f')
      next.delete('firma')
      next.delete('yil')
      next.delete('sayfa')
      for (const c of sayfaCipleri) for (const k of c.params) next.delete(k)
      return next
    })
  }

  function uygula() {
    if (!secilenAlan) return
    const yeni = [...suzgec.secimler]
    const idx = duzenlenen !== null ? yeni.findIndex((s) => secimAnahtari(s) === duzenlenen) : -1
    if (idx >= 0) {
      if (taslakS) yeni[idx] = taslakS
      else yeni.splice(idx, 1)
    } else if (taslakS) yeni.push(taslakS)
    yaz(yeni)
    setAdim(null)
  }

  function kaldir(anahtar: string) {
    yaz(suzgec.secimler.filter((s) => secimAnahtari(s) !== anahtar))
  }

  /** Firma/Yıl seçimi anında uygulanır; çipten açıldıysa panel kapanır, listeden gelindiyse listeye dönülür. */
  function kapsamSec(from: Kaynak, sec: () => void) {
    sec()
    setAdim(from === 'cip' ? null : { step: 'alan' })
  }

  // ── Liste değeri seçimi (masaüstü: koşul sütunu; telefon: satırdaki "hariç" düğmesi — karar 7) ──
  function degerSec(k: string) {
    setTaslak((t) => {
      if (phone && t.op === 'nin') return { ...t, op: 'in', secili: new Set([k]) }
      const n = new Set(t.secili)
      if (n.has(k)) n.delete(k)
      else n.add(k)
      return { ...t, secili: n }
    })
  }
  function haricSec(k: string) {
    setTaslak((t) => {
      if (t.op !== 'nin') return { ...t, op: 'nin', secili: new Set([k]) }
      const n = new Set(t.secili)
      if (n.has(k)) n.delete(k)
      else n.add(k)
      return { ...t, secili: n }
    })
  }

  const yillar = yearOptions(new Date().getFullYear(), yil)
  const firmaSayisi = `${companies.length.toLocaleString('tr-TR')} firma`
  const tesisSayisi = `${tesisListesi.tesisler.length.toLocaleString('tr-TR')} tesis`
  // çipi olan alan kendi kapsamında boşalsa da menüde kalır (çip düzenlenebilsin); sıra süzgeçsiz listedeki gibi
  const menudeki = new Set(menu.fields.map((f) => f.field))
  const genelAlanlar = alanlar.fields.filter(
    (f) => f.field !== TESIS_ALANI && (menudeki.has(f.field) || suzgec.secimler.some((s) => s.alan === f.field)),
  ).map((f) => menu.fields.find((m) => m.field === f.field) ?? f)
  const menuGizli = menu.hidden.filter((h) => !genelAlanlar.some((g) => g.field === h.field))
  const aktifAlanMetni = (alan: string) => {
    const s = suzgec.secimler.find((x) => x.alan === alan)
    return s ? cipMetni(s, undefined, turu(alan)) : undefined
  }
  const alanListesi: FacetField[] = [
    ...(firmaKilitli
      ? []
      : [{ key: FIRMA, label: firma !== null ? firmaAdi(firma) : 'Tüm firmalar', meta: companiesPending ? '…' : firmaSayisi, group: FIRMA, active: firma !== null, mark: TUR_ISARETI.liste }]),
    ...(tesisListesi.acik && tesisListesi.tesisler.length > 0
      ? [{ key: TESIS, label: tesis !== null ? tesisCipAdi : 'Tüm tesisler', meta: tesisSayisi, group: TESIS, active: tesis !== null, mark: TUR_ISARETI.liste }]
      : []),
    { key: YIL, label: yil !== null ? String(yil) : 'Tüm yıllar', meta: `${yillar.length} yıl`, group: YIL, active: yil !== null, mark: TUR_ISARETI.liste },
    ...genelAlanlar.map((f) => ({
      key: f.field,
      label: f.label,
      meta: aktifAlanMetni(f.field) ?? alanMeta(f),
      group: f.group === 'serbest' ? 'serbest' : f.level === 'kalem' ? 'kalem' : 'siparis',
      active: suzgec.secimler.some((s) => s.alan === f.field),
      mark: TUR_ISARETI[f.tur],
      current: f.field === secilenAlan,
    })),
  ]

  const baslik =
    adim?.step === 'deger'
      ? alanAdi(adim.alan)
      : adim?.step === 'firma'
        ? 'Firma'
        : adim?.step === 'tesis'
          ? 'Tesis'
          : adim?.step === 'yil'
            ? 'Yıl'
            : `Süzgeç ekle${sayi ? ` · ${sayi.orders.toLocaleString('tr-TR')} sipariş` : ''}`

  const notlar: string[] = []
  if (degerler?.dominant) {
    notlar.push(`Tek değer baskın: ${degerler.dominant.label} ${fmtPct(degerler.dominant.share * 100) ?? ''}. Çubuklar gerçek oranı gösterir; küçük değer en az 1 px ve sayısıyla.`)
  }
  if (degerler?.level === 'kalem') {
    notlar.push('Kalem alanı: eşleşen kalemi olan sipariş seçilir; bir sipariş birden çok değerde sayılabilir.')
  }

  // Süzgeç sayısı (mesaj8 K2): firma + yıl + alan kuralları; veri yetkisi ve yetki kilidi sayıya GİRMEZ
  const etkinSayi = (firma !== null && !firmaKilitli ? 1 : 0) + (yil !== null ? 1 : 0) + suzgec.secimler.length + suzgec.bozuk.length + sayfaCipleri.length

  // Huni satırı (karar 2): "2.241 → Tutar 1.163 → PO001 hariç 176 sipariş"
  const huniMetni =
    suzgec.giden.length > 0 && sayi
      ? [
          sayi.base.toLocaleString('tr-TR'),
          ...suzgec.giden.map((s, i) => {
            const ad = benimSecimi(s, benimAdlari) ? 'Benim verilerim' : s.op === 'nin' ? cipMetni(s, undefined, turu(s.alan)) : alanAdi(s.alan)
            const n = huni.sayilar[i]
            return `${ad} ${n === null || n === undefined ? '…' : n.toLocaleString('tr-TR')}`
          }),
        ].join(' → ') + ' sipariş'
      : undefined

  // ── Değer sütunu (türe ve koşula göre) ──
  const birim = secilenTur === 'para' ? ' TL' : ''
  const sayiKutusu = (deger: string, set: (v: string) => void, ad: string, autoFocus?: boolean) => (
    <input
      className="dui-textinput"
      inputMode="decimal"
      aria-label={ad}
      placeholder={secilenTur === 'para' ? '10.000' : 'sayı'}
      value={deger}
      autoFocus={autoFocus}
      aria-invalid={deger !== '' && sayiGirdisi(deger) === null ? true : undefined}
      onChange={(e) => set(e.target.value)}
      onKeyDown={(e) => {
        if (e.key === 'Enter' && taslakS) uygula()
      }}
    />
  )
  const metinKutusu = (deger: string, set: (v: string) => void) => (
    <input className="dui-textinput" aria-label="Değer" value={deger} autoFocus onChange={(e) => set(e.target.value)} />
  )
  const setA = (v: string) => setTaslak((t) => ({ ...t, a: v }))
  const setB = (v: string) => setTaslak((t) => ({ ...t, b: v }))

  let degerSutunu: ReactNode = null
  if (secilenAlan) {
    if (listeKosulu) {
      degerSutunu =
        degerQ.isPending ? (
          <p className="dui-facet__note">Değerler yükleniyor…</p>
        ) : degerQ.isError || !degerler ? (
          <p role="alert" className="dui-field__error">
            Değer listesi alınamadı
          </p>
        ) : (
          <>
            <FacetValuePicker
              onBack={phone ? () => setAdim({ step: 'alan' }) : undefined}
              subtitle={`sipariş sayısı · mevcut Firma ve Yıl${suzgec.gecerli.some((s) => s.alan !== secilenAlan) ? ' ve diğer süzgeçlerle' : ' süzgeciyle'} · ${degerler.total.toLocaleString('tr-TR')} sipariş`}
              values={degerler.values}
              empty={{ label: '(boş)', hint: `— ${degerler.label.toLocaleLowerCase('tr-TR')} yok`, zeroHint: 'bu dönemde boş yok', ...degerler.empty }}
              selected={phone && taslak.op === 'nin' ? new Set() : taslak.secili}
              emptySelected={taslak.bos}
              onToggle={degerSec}
              onToggleEmpty={() => setTaslak((t) => ({ ...t, bos: !t.bos }))}
              onExclude={phone ? haricSec : undefined}
              excluded={taslak.op === 'nin' ? taslak.secili : undefined}
              notes={notlar}
              truncatedNote={
                degerler.truncated
                  ? `İlk ${degerler.values.length.toLocaleString('tr-TR')} değer gösteriliyor (toplam ${degerler.distinct.toLocaleString('tr-TR')}); aramayla daraltın.`
                  : undefined
              }
            />
            {(taslak.op === 'nin' || phone) && (
              <p className="dui-facet__rule" data-testid="haric-kurali">
                {HARIC_KURALI}
              </p>
            )}
          </>
        )
    } else if (DEGERSIZ.includes(taslak.op)) {
      degerSutunu = (
        <p className="dui-facet__note">
          {GORELI.includes(taslak.op)
            ? 'Kayan tarih: veri tarihine göre (son içeri aktarma). Görünüme kaydedilince her açılışta yeniden hesaplanır.'
            : taslak.op === 'bos'
              ? 'Yalnız bu alanı boş olan kayıtlar kalır.'
              : 'Yalnız bu alanı dolu olan kayıtlar kalır.'}
        </p>
      )
    } else if (taslak.op === 'arasinda') {
      degerSutunu = (
        <>
          <div className="dui-facet__range">
            {secilenTur === 'tarih' ? (
              <DateRange satirIci bas={taslak.a} onBas={setA} bit={taslak.b} onBit={setB} />
            ) : (
              <>
                {sayiKutusu(taslak.a, setA, 'Alt sınır', true)}
                <span aria-hidden="true">–</span>
                {sayiKutusu(taslak.b, setB, 'Üst sınır')}
              </>
            )}
            {birim && <span className="dui-facet__code">TL</span>}
          </div>
          <p className="dui-facet__note">İki uç dahil.{secilenTur === 'para' ? ' Kur yoksa kalem hiçbir tutar koşuluna girmez.' : ''}</p>
        </>
      )
    } else if (sayisal(secilenTur) || secilenTur === 'tarih') {
      degerSutunu = (
        <div className="dui-facet__range">
          {secilenTur === 'tarih' ? <DateRange satirIci kip="tek" bas={taslak.a} onBas={setA} /> : sayiKutusu(taslak.a, setA, 'Değer', true)}
          {birim && <span className="dui-facet__code">TL</span>}
        </div>
      )
    } else {
      degerSutunu = (
        <>
          {metinKutusu(taslak.a, setA)}
          <p className="dui-facet__note">Büyük-küçük harf ve Türkçe karakter fark etmez.</p>
        </>
      )
    }
  }

  const kosulSutunu = secilenAlan ? (
    <ConditionList
      name="Koşul"
      options={TUR_KOSULLARI[secilenTur].map((k) => ({ key: k, label: KOSUL_ADI[k] }))}
      selected={taslak.op}
      onPick={(k) => setTaslak((t) => ({ ...t, op: k as Kosul }))}
      note={kalemMi(secilenAlan) ? 'Kalem düzeyi: siparişin herhangi bir kalemi uyarsa sipariş kalır.' : undefined}
    />
  ) : null

  const alanSutunu = (
    <>
      <FacetFieldList
        ust={<BenimPanelSatiri />}
        fields={alanListesi}
        groups={[
          { key: FIRMA, title: 'Firma' },
          { key: TESIS, title: 'Tesis' },
          { key: YIL, title: 'Yıl' },
          { key: 'siparis', title: 'Sipariş · bütün sipariş' },
          { key: 'kalem', title: 'Kalem · herhangi bir kalemi uyan' },
          { key: 'serbest', title: 'Dosyanızdaki diğer alanlar' },
        ]}
        countText={alanlarQ.isSuccess && menuDurum.isSuccess ? `${genelAlanlar.length} alan` : undefined}
        footnote={
          menuGizli.length ? `Değeri olmayan alanlar listelenmez: ${menuGizli.map((h) => h.label).join(', ')} bu kapsamda boş.` : undefined
        }
        onPick={(k) => alanAc(k)}
      />
      {firmaKilitli && tekFirma && (
        <p className="dui-facet__note">
          <Icon name="lock" /> Firma: {tekFirma.label} — yetkiniz tek firmayı kapsıyor; yalnız yönetici değiştirir.
        </p>
      )}
      {companiesError && (
        <p role="alert" className="dui-field__error">
          Firma listesi alınamadı
        </p>
      )}
      {alanlarQ.isPending || menuDurum.isPending ? (
        <p className="dui-facet__note">Alanlar yükleniyor…</p>
      ) : alanlarQ.isError || menuDurum.isError ? (
        <p role="alert" className="dui-field__error">
          Alan listesi alınamadı
        </p>
      ) : null}
    </>
  )

  const taslakSonuc =
    secilenAlan && taslakS && taslakSayi !== undefined
      ? `Bu koşulla ${taslakSayi.toLocaleString('tr-TR')} sipariş kalır${oncekiSayi !== undefined ? ` · ${oncekiSayi.toLocaleString('tr-TR')} → ${taslakSayi.toLocaleString('tr-TR')}` : ''}`
      : null

  const giris = (
    <span className="dui-facet-anchor">
      <Button
        icon="filter"
        data-facet-trigger=""
        aria-expanded={adim !== null}
        aria-label={etkinSayi ? `Süzgeç · ${etkinSayi} etkin` : 'Süzgeç'}
        className={etkinSayi ? 'dui-btn--on' : undefined}
        onClick={() => setAdim(adim ? null : { step: 'alan' })}
      >
        <span className="dui-sikisir">Süzgeç</span>
        {etkinSayi > 0 && <span className="dui-count dui-num">{etkinSayi}</span>}
      </Button>
      <FacetSheet
        open={adim !== null}
        title={baslik}
        onClose={kapat}
        wide={adim?.step === 'deger'}
        footer={
          adim?.step === 'deger' ? (
            <>
              {huniMetni && <span className="dui-facet__funnel dui-num">{huniMetni}</span>}
              <Button onClick={() => setAdim({ step: 'alan' })}>Vazgeç</Button>
              <Button variant="primary" onClick={uygula} disabled={taslakS !== null && taslakQ.isPending}>
                {taslakS === null
                  ? duzenlenen !== null || listeKosulu
                    ? 'Süzgeci kaldır'
                    : 'Uygula'
                  : `Uygula${taslakSayi !== undefined ? ` · ${taslakSayi.toLocaleString('tr-TR')} sipariş` : ''}`}
              </Button>
            </>
          ) : adim?.step === 'alan' && huniMetni ? (
            <span className="dui-facet__funnel dui-num">{huniMetni}</span>
          ) : undefined
        }
      >
        {adim?.step === 'alan' && alanSutunu}
        {adim?.step === 'firma' && (
          <FacetChoiceList
            name="Firma"
            searchLabel="Firma ara"
            onBack={() => setAdim({ step: 'alan' })}
            subtitle={companiesError ? 'Firma listesi alınamadı' : 'Yalnız yetkili olduğunuz firmalar listelenir.'}
            selected={firma !== null ? String(firma) : ''}
            options={[
              { key: '', label: 'Tüm firmalar', meta: firmaSayisi },
              ...(firma !== null && !companies.some((c) => c.id === firma) ? [{ key: String(firma), label: `Firma #${firma}` }] : []),
              ...companies.map((c) => ({ key: String(c.id), label: c.label })),
            ]}
            onPick={(k) =>
              kapsamSec(adim.from, () => {
                // Tur 77: firma değişince tesis düşer (`setFirma`); yalnız tesisin kendi firması seçildiyse kalır
                const firmasi = tesisListesi.tesisler.find((t) => t.id === tesis)?.companyId ?? null
                setFirma(k ? Number(k) : null, { tesisKalsin: Boolean(k) && firmasi === Number(k) })
              })
            }
          />
        )}
        {adim?.step === 'tesis' && (
          <FacetChoiceList
            name="Tesis"
            searchLabel="Tesis ara"
            onBack={() => setAdim({ step: 'alan' })}
            subtitle={
              tesisListesi.hata
                ? 'Tesis listesi alınamadı'
                : firma !== null
                  ? 'Seçili firmanın tesisleri. Yalnız yetkili olduğunuz tesisler listelenir.'
                  : 'Yalnız yetkili olduğunuz tesisler listelenir.'
            }
            selected={tesis !== null ? String(tesis) : ''}
            options={[
              { key: '', label: 'Tüm tesisler', meta: tesisSayisi },
              ...tesisListesi.tesisler.map((t) => ({ key: String(t.id), label: t.etiket, meta: t.kalem !== null ? `${t.kalem.toLocaleString('tr-TR')} kalem` : undefined })),
            ]}
            onPick={(k) => kapsamSec(adim.from, () => setTesis(k ? Number(k) : null))}
          />
        )}
        {adim?.step === 'yil' && (
          <FacetChoiceList
            name="Yıl"
            onBack={() => setAdim({ step: 'alan' })}
            selected={yil !== null ? String(yil) : ''}
            options={[{ key: '', label: 'Tüm yıllar' }, ...yillar.map((y) => ({ key: String(y), label: String(y) }))]}
            onPick={(k) => kapsamSec(adim.from, () => setYil(k ? Number(k) : null))}
          />
        )}
        {adim?.step === 'deger' && (
          <div className="dui-facet__cols">
            {!phone && <div className="dui-facet__col dui-facet__col--alan">{alanSutunu}</div>}
            <div className="dui-facet__col dui-facet__col--kosul">
              {phone && (
                <p className="dui-facet__sub">{kalemMi(adim.alan) ? 'kalem düzeyi · herhangi bir kalemi uyan sipariş kalır' : 'sipariş düzeyi'}</p>
              )}
              {kosulSutunu}
            </div>
            <div className="dui-facet__col dui-facet__col--deger">
              {degerSutunu}
              {taslakSonuc && (
                <p className="dui-facet__note dui-num" role="status">
                  {taslakSonuc}
                </p>
              )}
            </div>
          </div>
        )}
      </FacetSheet>
    </span>
  )

  // Tur 6 H6: çubuk TEK SATIR — çipler sırayla, sığmayanlar "+N"de (panel açılır); kilitli çipler hep görünür
  const cipler: FilterBarChip[] = []
  // Tur 32-B (Mesaj 22): profil kapsamı tek kilitli "Kapsam: …" çipinde (üst çubukta, KapsamCipi). Sunucu kapsamı
  // bildiriyorsa eski kilitli firma / "· yetki" çipleri çizilmez (aynı bilgi iki kez yazılmaz); eski yanıtta sürer.
  const profilKapsami = me.kapsamKisitli !== undefined
  if (firmaKilitli && tekFirma && !profilKapsami) {
    const metin = `Firma: ${tekFirma.label} · yetki`
    cipler.push({
      key: 'firma-kilit',
      pinned: true,
      node: (
        <span className="dui-chip-lock" title={`${metin} — yalnız yönetici değiştirir`} data-testid="firma-kilit">
          <Chip icon="lock" active>
            {kilitTon !== undefined && <Swatch tone={kilitTon} />}
            <span className="dui-chip-lock__text">{metin}</span>
          </Chip>
        </span>
      ),
    })
  } else if (firma !== null) {
    cipler.push({
      key: 'firma',
      node: (
        <DismissChip
          label="Firma"
          lead={firmaTon !== undefined ? <Swatch tone={firmaTon} /> : undefined}
          value={firmaAdi(firma)}
          onOpen={() => setAdim({ step: 'firma', from: 'cip' })}
          onRemove={() => setFirma(null)}
        />
      ),
    })
  }
  if (yil !== null) {
    cipler.push({
      key: 'yil',
      node: <DismissChip label="Yıl" value={String(yil)} onOpen={() => setAdim({ step: 'yil', from: 'cip' })} onRemove={() => setYil(null)} />,
    })
  }
  // Tur 10 T10B2: kart/sekme süzgeci — diğer çiplerle aynı dil; "×" yalnız kendi parametrelerini siler
  for (const c of sayfaCipleri) {
    cipler.push({
      key: `sayfa-${c.key}`,
      node: (
        <DismissChip
          label={c.label}
          value={c.value}
          onRemove={() =>
            setSp((prev) => {
              const next = new URLSearchParams(prev)
              for (const k of c.params) next.delete(k)
              return next
            })
          }
        />
      ),
    })
  }
  let benimVar = false
  const tesisCipi = tesisSecimi(suzgec.secimler)?.secim
  for (const s of suzgec.secimler) {
    const anahtar = secimAnahtari(s)
    const uygulanmadi = suzgec.uygulanmayan.includes(s)
    const uygulanamaz = suzgec.uygulanamaz.includes(s)
    const sira = suzgec.giden.indexOf(s)
    const et = s.op ? undefined : sayi?.filters.find((f) => f.field === s.alan)?.valueLabels
    const benim = benimSecimi(s, benimAdlari)
    if (benim) benimVar = true
    const n = sira >= 0 ? (huni.hata ? 'hata' : (huni.sayilar[sira] ?? null)) : undefined
    // Tur 77: seçicinin yazdığı tesis çipi hazır etiketi gösterir, tıklanınca Tesis bölümü açılır; firma çipinin hemen ardında
    const tesisCip = s === tesisCipi && !uygulanmadi
    cipler.splice(tesisCip ? cipler.findIndex((c) => c.key.startsWith('firma')) + 1 : cipler.length, 0, {
      key: `alan-${anahtar}`,
      node: (
        <DismissChip
          label={benim ? 'Benim verilerim' : alanAdi(s.alan)}
          value={benim ? adKodu(s.degerler) : tesisCip ? tesisCipAdi : cipMetni(s, et, turu(s.alan))}
          onOpen={uygulanmadi ? undefined : tesisCip ? () => setAdim({ step: 'tesis', from: 'cip' }) : () => alanAc(s.alan, anahtar)}
          onRemove={() => kaldir(anahtar)}
          broken={uygulanmadi}
          brokenNote={uygulanmadi ? 'Bu alan bu kapsamda yok — süzgeç uygulanmadı' : undefined}
          inapplicable={uygulanamaz}
          inapplicableNote={uygulanamaz ? 'Bu sayfa bu çipi uygulayamaz — yok sayıldı' : undefined}
          badge={kalemMi(s.alan) && !tesisCip ? 'kalem' : undefined}
          count={n}
          countTitle={typeof n === 'number' ? `bu çipe kadar kalan: ${n.toLocaleString('tr-TR')} sipariş` : undefined}
        />
      ),
    })
  }
  for (const b of suzgec.bozuk) {
    cipler.push({
      key: `bozuk-${b}`,
      node: (
        <DismissChip
          label="Süzgeç"
          value={b.length > 30 ? `${b.slice(0, 30)}…` : b}
          broken
          brokenNote="Biçimi okunamadı — uygulanmadı"
          onRemove={() =>
            setSp((prev) => {
              const next = new URLSearchParams(prev)
              const kalan = next.getAll('f').filter((x) => x !== b)
              next.delete('f')
              for (const x of kalan) next.append('f', x)
              return next
            })
          }
        />
      ),
    })
  }
  // Sütun bazlı veri yetkisi (Tur 5 F, filtre-gelismis): kilitli çip — kaldırılamaz, yalnız yönetici değiştirir; "+N"e girmez
  // Tur 47-M: değerler TEK TEK dökülmez (kısıtlı kullanıcıda çubuk taşıyordu) — en çok iki değer, fazlası sayı; tam liste ipucunda
  for (const k of profilKapsami ? [] : (me.veriYetkisi ?? [])) {
    const tam = `${k.label}: ${k.values.map((v) => v.label).join(', ')} · yetki`
    const metin = `${k.label}: ${kisaListe(k.values.map((v) => v.label), 'değer')} · yetki`
    cipler.push({
      key: `yetki-${k.field}`,
      pinned: true,
      node: (
        <span className="dui-chip-lock" title={`${tam} — yalnız yönetici değiştirir`} data-testid="yetki-cipi">
          <Chip icon="lock" active>
            <span className="dui-chip-lock__text">{metin}</span>
          </Chip>
        </span>
      ),
    })
  }

  // Temizle yalnız ≥1 kaldırılabilir çip varken (kilitli firma/veri yetkisi süzgeç değildir)
  const temizlenebilir = cipler.some((c) => !c.pinned)

  // Tur 6 H7: alan süzgecinin sonuç sayısı çubuğun sağ ucunda küçük metin (tam metin ipucunda); hesaplanırken ya da
  // sayım başarısızken eski sayı GÖSTERİLMEZ (Mesaj 34 durumlar: "sayılıyor" · "sayılar alınamadı").
  const sayiMetni =
    suzgec.f.length > 0
      ? sayiQ.isError
        ? 'sayılar alınamadı'
        : sayi && !sayiQ.isFetching
          ? `${sayi.orders.toLocaleString('tr-TR')} / ${sayi.base.toLocaleString('tr-TR')} sipariş`
          : 'sayılıyor'
      : undefined
  const sayiIpucu = sayiMetni && sayi ? `${sayiMetni} · süzgeç: ${kapsamCumlesi(suzgec.giden, sayi, alanAdi, turu)}` : undefined

  const kalanCip = suzgec.secimler.length - 1
  const bant =
    benimVar ? (
      <PersonaBand
        title="Benim verilerim"
        who={`${me.username} olarak satınalmacı`}
        code={adKodu(benimAdlari)}
        stats={
          sayiQ.isError
            ? 'sayılar alınamadı'
            : sayi && !sayiQ.isFetching
              ? `${bantMetni(sayi)}${kalanCip > 0 ? ` · + ${kalanCip} çip` : ''}`
              : 'sayılıyor'
        }
        onClose={() => kaldir(secimAnahtari(suzgec.secimler.find((s) => benimSecimi(s, benimAdlari)) as AlanSecimi))}
      />
    ) : null

  // Tur 48-K (karar 2026-10-12): ayrı "Kapsam …" satırı KALKTI — kapsam çiplerden okunur. Özet kısayolları (Benim
  // verilerim: kişi izni VEYA kendi adı tanımlı, Tur 47-O; Gözüyle: yalnız kişi izni — koşullar bileşenlerin içinde,
  // değişmedi) şeritte çiplerin sağında, sayımın solunda. Şeritte görünmeyen bilgi (kalem düzeyi, uygulanamayan çip,
  // kısmi) yalnız varsa şeridin (i)'sinde, kapsam cümlesiyle birlikte.
  const kisayol = ekran === 'ozet' && (me.kisiIzni === true || benimAdlari.length > 0)
  const kalemVar = suzgec.giden.some((s) => kalemMi(s.alan))
  const uygulanamazAdlar = suzgec.uygulanamaz.map((s) => alanAdi(s.alan))
  const kismi = suzgec.secimler.length > 0 ? SUZGEC_KISMI[ekran] : undefined
  const kapsamMetni = [
    ...suzgec.giden.filter((s) => benimSecimi(s, benimAdlari)).map((s) => `Satınalmacı: ${me.username} (${s.degerler.join(', ')})`),
    kapsamCumlesi(
      suzgec.giden.filter((s) => !benimSecimi(s, benimAdlari)),
      sayi,
      alanAdi,
      turu,
    ),
  ]
    .filter(Boolean)
    .join(' · ')
  const kapsamBilgisi =
    kalemVar || uygulanamazAdlar.length > 0 || kismi ? (
      <Bilgi label="Etkin süzgeç: kapsam notu" title="Kapsam" align="end" testId="suzgec-kapsam-bilgi">
        <span className="dui-stack">
          {kapsamMetni && <span>Kapsam: {kapsamMetni}</span>}
          {kalemVar && <span>Kalem düzeyi: eşleşen kalemler.</span>}
          {uygulanamazAdlar.length > 0 && <span>Bu sayfa {uygulanamazAdlar.join(', ')} çipini uygulayamaz; sayılar bu çip olmadan.</span>}
          {kismi && <span>{kismi}</span>}
        </span>
      </Bilgi>
    ) : null

  const kuyruk =
    kapsamBilgisi || huni.hata || temizlenebilir || kisayol ? (
      <>
        {kapsamBilgisi}
        {huni.hata && (
          <button type="button" className="dui-fbar__clear dui-fbar__clear--simge" aria-label="Tekrar dene" title="Tekrar dene" onClick={huni.yenile}>
            <Icon name="refresh-cw" size={14} />
            <span className="dui-fbar__clear-metin">Tekrar dene</span>
          </button>
        )}
        {temizlenebilir && (
          <button type="button" className="dui-fbar__clear" onClick={temizle}>
            Temizle
          </button>
        )}
        {kisayol && (
          <>
            <BenimDugmesi />
            <GozuyleSecici />
          </>
        )}
      </>
    ) : undefined

  // Mesaj 10: satır yalnız gösterilecek çip varken (etkin süzgeç ya da kilitli yetki çipi); Tur 48-K: Özet'te kısayol
  // sahibi kullanıcıda süzgeçsiz de — o hâlde "Etkin süzgeç" etiketi YOK (boş metin değil, yalnız kısayol)
  const satir =
    cipler.length > 0 || kisayol ? (
      <>
        {bant}
        <DuiFilterBar
          lead={
            cipler.length > 0 ? (
              <>
                <span className="dui-fbar__label">Etkin süzgeç</span> <span className="dui-fbar__label dui-fbar__scope">tüm panel</span>
              </>
            ) : undefined
          }
          chips={cipler}
          onMore={() => setAdim({ step: 'alan' })}
          moreLabel={(n) => `${n} süzgeç daha`}
          note={sayiMetni}
          noteTitle={sayiIpucu}
          tail={kuyruk}
        />
      </>
    ) : null

  return { dugme: giris, satir, etkinSayi }
}

/** Tur 47-M: kilitli yetki / kapsam çipinde liste sınırı — en çok bu kadar değer adıyla yazılır, fazlası "N <birim>". */
export const KAPSAM_LISTE_SINIRI = 2
export function kisaListe(degerler: readonly string[], birim: string): string {
  return degerler.length <= KAPSAM_LISTE_SINIRI ? degerler.join(', ') : `${degerler.length.toLocaleString('tr-TR')} ${birim}`
}

/** Dayanak/KPI/0 kayıt/kapsam cümlesi: "Evrak tipi = PO002 · Tutar: 10.000–50.000 TL" (etiketler sunucudan). */
export function kapsamCumlesi(secimler: AlanSecimi[], sayi: SayiOzeti | null, alanAdi: (a: string) => string, turu?: (a: string) => AlanTuru): string {
  return secimler
    .map((s) => {
      const f = sayi?.filters.find((x) => x.field === s.alan)
      const et = !s.op && f && f.valueLabels.length === s.degerler.length ? f.valueLabels : undefined
      return secimCumlesi(f?.label ?? alanAdi(s.alan), s, turu?.(s.alan), et)
    })
    .join(' · ')
}
