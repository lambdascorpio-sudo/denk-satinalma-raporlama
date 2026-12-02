import { Fragment, createContext, useContext, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type CSSProperties, type MouseEvent, type ReactNode, type UIEvent } from 'react'
import { Bilgi } from './Bilgi'
import { TabloSatiri, TabloSayfaGezgini, useTabloSayfasi } from './Cells'
import { useHucreVerisi, type VeriSaglayici } from './HucreSecimi'
import { sayiCoz } from './hucreHesap'
import { KaymaGolgeleri, useYatayKayma } from './YatayKayma'
import { Icon } from './Icon'
import { LONG_PRESS_MS } from './PhonePage'
import { NoData } from './StatusBadge'
import { siraTasi } from './useSutunGenislik'
import { KAYDIRMA_PAYI, TABLO_TAVAN, hucreKesmesi, idealGenislik, sutunGenislikleri, turAdi, turDavranisi, turSinifi, type GenislikSonucu } from './sutunTurleri'
import type { SutunTuru } from './tabloKurali'
import { TelefonListeContext } from './Controls'
import { MQ_PHONE, MQ_TABLET_DOWN, asagiKayabilir, useBaskiKipi, gorunurBant, kaydiranAta, sayfaKaydirmasiniDinle, useElementWidth, useKesikBaslik, useMedia } from './useMedia'

export interface Column<T> {
  key: string
  header: string
  cell: (row: T) => ReactNode
  /** verilirse sütun sıralanabilir; null/undefined = veri yok → her yönde EN SONA (0 sayılmaz) */
  sortValue?: (row: T) => string | number | null | undefined
  /** hiza YALNIZ ui içinde (türden türetilir — Tur 56: sayfa sütun başına hiza yazmaz, `tur` verir) */
  align?: 'start' | 'end' | 'center'
  /** CSS grid izi (ör. "120px", "minmax(160px,2fr)") */
  width?: string
  mono?: boolean
  /** sütun önceliği: 3 tablette gizlenir; telefonda yalnız 1 kalır (satır karta döner) */
  priority?: 1 | 2 | 3
  /** telefon kartındaki yeri: 1. satır başlık + rozet, 2. satır değer + ikincil bilgi.
   *  Tabloda en az bir sütun bunu verirse, vermeyenler telefonda gizlenir. */
  /** `alt`: kartın altında tam genişlik, uzun metin alt satıra iner; kartı kuran yerlerden bağımsızdır */
  phoneSlot?: 'title' | 'badge' | 'value' | 'meta' | 'alt' | 'eylem'
  /** sütun tanımı / dayanağı (mesaj18): satırlarda yazılmaz, başlıktaki (i) içinde */
  info?: ReactNode
  /** K7 dar kip rolü (`fit`, <900 px): id = kimlik (2 satır, sonra "…" + title) · value = değer sütunu · status = durum ·
   *  sub = kimlik altında gri alt yazı · detail = yalnız satır ayrıntısında. Rolsüz sütun: sırayla değer → alt yazı → ayrıntı. */
  compact?: 'id' | 'value' | 'status' | 'sub' | 'detail'
  /** hücrenin düz metni (kimlik `title`'ı); verilmezse metin `sortValue` */
  text?: (row: T) => string
  /** Mesaj 37 sütun türü: verilirse hizalama, yazı (Mono) ve genişlik türden gelir (açıkça verilen `align`/`mono`/`width`
   *  yine önceliklidir — geriye uyum). Verilmezse bugünkü davranış. */
  tur?: SutunTuru
}

/** Türü olan sütuna tür davranışını uygular (hiza · Mono · ızgara izi); türsüz sütun olduğu gibi kalır. */
export function turluKolon<C extends { tur?: SutunTuru; align?: 'start' | 'end' | 'center'; mono?: boolean; width?: string }>(c: C): C {
  if (!c.tur) return c
  const t = turDavranisi(c.tur)
  return { ...c, align: c.align ?? t.hiza, mono: c.mono ?? t.mono, width: c.width ?? t.iz }
}

/** Tur 71 (karar: "isimler ortalı, sola yasla"): türden ORTAYA gelen kısa değer sütunu (`durum`) gerçekte ad/metin
 *  taşıyorsa (en uzun değer ≥ 16 harf) sola yaslanır — hiza veriden. Açık `align` verilmiş sütuna dokunulmaz. */
const UZUN_DEGER = 16
export function uzunDegerSola<C extends { tur?: SutunTuru; align?: 'start' | 'end' | 'center'; text?: (row: never) => string }>(c: C, ham: { align?: unknown }, rows: readonly unknown[]): C {
  if (c.tur !== 'durum' || ham.align !== undefined || c.align !== 'center' || !c.text) return c
  const metin = c.text as (row: unknown) => string
  const n = Math.min(rows.length, 300)
  for (let i = 0; i < n; i++) if ((metin(rows[i]) ?? '').length >= UZUN_DEGER) return { ...c, align: 'start' }
  return c
}

/** İzin alt sınırı (px): "120px" → 120, "minmax(160px, 2fr)" → 160; tanınmazsa 120 (genişliksiz sütun). */
function izTabani(iz: string | undefined): number {
  const m = /^(\d+)px$/.exec(iz ?? '') ?? /^minmax\((\d+)px/.exec(iz ?? '')
  return m ? Number(m[1]) : 120
}

/** Ölçüme giren sütun tanımı (işlev kimliği değil varlığı): aynı imza → aynı ölçüm. */
function kolonOlcuImzasi<T>(c: Column<T>): string {
  return [c.key, c.header, c.tur ?? '', c.width ?? '', c.sortValue ? 1 : 0, c.text ? 1 : 0, c.info ? 1 : 0, c.priority ?? ''].join('')
}

/** Aynı öğeleri (aynı sırada) taşıyan yeni dizi gelirse önceki dizi döner — ölçüm satır kümesi değişmedikçe tekrarlanmaz. */
function useSabitDizi<T>(d: readonly T[]): readonly T[] {
  const [s, setS] = useState(d)
  if (s === d) return s
  if (s.length === d.length && s.every((x, i) => x === d[i])) return s
  setS(d)
  return d
}

/** Ölçüm için hücrenin düz metni: `text` > metin `sortValue` > sayı (tr biçimi). */
function olcuMetni<T>(c: Column<T>, r: T): string {
  if (c.text) return c.text(r)
  const v = c.sortValue?.(r)
  if (typeof v === 'string') return v
  if (typeof v === 'number' && Number.isFinite(v)) return v.toLocaleString('tr-TR', { maximumFractionDigits: 2 })
  return ''
}

/** Açık satır: sıralı listedeki yeri ve panelinin ölçülen boyu (px). Dizi satır sırasındadır. */
interface AcikKonum {
  i: number
  h: number
}
/** i. satırın üst kenarı: önceki satırlar + önceki açık panellerin boyu. */
function satirUstu(i: number, rowHeight: number, acik: readonly AcikKonum[]): number {
  let y = i * rowHeight
  for (const a of acik) {
    if (a.i >= i) break
    y += a.h
  }
  return y
}
/** y konumundaki satır; y bir panelin içindeyse o panelin satırı. */
function satirIndeksi(y: number, rowHeight: number, acik: readonly AcikKonum[]): number {
  let ek = 0
  for (const a of acik) {
    const alt = (a.i + 1) * rowHeight + ek
    if (y < alt) break
    if (y < alt + a.h) return a.i
    ek += a.h
  }
  return Math.floor((y - ek) / rowHeight)
}

/** ölçümde örneklenen satır sayısı (sanal listede tüm satırlar çizilmez; ilk N yeter) */
const OLCU_ORNEK = 200

/**
 * Tur 48-D (KAPI 1280 ölçümü: iki liste tablosu 1944/1207 ve 1296/1207 px yatay kayıyordu) — tablo ÇATISI gizlenen
 * sütunu not çipiyle söyler ("N sütun gizli · göster"); DataTable 3. adımı (öncelikle gizle) yalnız bu bağlam varken
 * uygular (çatısız tabloda gizleme sessiz kesme olurdu → kapalı). `goster` = kullanıcı "göster" dedi → gizleme yok, son çare
 * yatay kaydırma. `korunan` = Sütunlar menüsünden açıkça açılan sütun anahtarları (gizlenmez). `bildir` = gizlenen başlıklar.
 */
export interface CatiGizleme {
  goster: boolean
  korunan: ReadonlySet<string>
  bildir: (basliklar: readonly string[]) => void
}
export const CatiGizlemeContext = createContext<CatiGizleme | null>(null)

/**
 * Tur 69-A: telefonda başlık satırı yok (kart düzeni) → sıralama tablo çatısındaki "Sırala" menüsünden. Menü masaüstü
 * başlığıyla AYNI sıralama durumunu sürer: `sec` = o sütunun başlığına tıklamak (aynı sütunda yön döner), `yon` = yönü
 * çevir. `secenekler` yalnız sıralanabilir sütunlar; boşsa menü çizilmez.
 */
export interface TelefonSiralama {
  secenekler: { key: string; ad: string }[]
  sira: { key: string; dir: 'asc' | 'desc' } | null
  sec: (key: string) => void
  yon: () => void
}
/** Çatı (FiltreliTablo) sağlar: telefondaki tablo sıralama durumunu buraya bildirir (null = bildirim yok / kaldırıldı). */
export const TelefonSiralamaContext = createContext<((s: TelefonSiralama | null) => void) | null>(null)

/** Gizleme sırası türden (küçük önce): kod → tarih → not → metin → durum → sayı → tutar — ikincil kimlik/tarih/metin
 *  sütunları sayı/tutardan ÖNCE gider (KAPI). */
const TUR_GIZLEME: Readonly<Record<string, number>> = { kod: 1, tarih: 2, not: 3, metin: 4, durum: 5, evet_hayir: 5, sayi: 6, tutar: 7 }
/**
 * DataTable sütununun gizleme önceliği (saf). İlk sütun ve korunan sütun hiç gizlenmez (`Infinity`). `priority` verilmişse
 * önce o: 3 → 2 → verilmemiş/1; aynı öncelikte tür sırası (TUR_GIZLEME).
 */
export function dataTableGizleme(c: { priority?: 1 | 2 | 3; tur?: SutunTuru | string }, ilk = false, korunan = false): number {
  if (ilk || korunan) return Infinity
  const taban = c.priority === 3 ? 0 : c.priority === 2 ? 10 : 20
  return taban + (TUR_GIZLEME[turAdi(c.tur)] ?? TUR_GIZLEME.metin!)
}

/**
 * Mesaj 37 — DataTable'da 6 adımlı genişlik (masaüstü, saf). Türü verilmiş ve genişliği açıkça VERİLMEMİŞ sütunlar ölçülür
 * (başlık + huni + ok + (i), ilk N satırın metni; tür izinin alt sınırının altına inmez); diğer sütunlar kendi izinde kalır
 * ve alt sınırlarıyla SABİT genişlik olarak hesaba girer (gizlenebilir — Tur 48-F). 3. adım (gizleme) yalnız `gizle` verilince (çatı not çipiyle söylüyorsa — Tur 48-D);
 * sıra `dataTableGizleme`, gizlenen sütunun izi çıkar (`izler` yalnız görünenler). Gizleme kapalıyken sığmayan tablo son
 * çare yatay kayar. `kap` = kaydırma kabının dış genişliği (dikey çubuk payı burada düşülür). Ölçülecek sütun yoksa ve
 * hiçbir sütun gizlenmediyse null (bugünkü düzen).
 */
export function dataTableGenislikleri<T>(
  kolonlar: readonly Column<T>[],
  rows: readonly T[],
  kap: number,
  opts: { selectable?: boolean; huni?: boolean; gizle?: boolean; korunan?: ReadonlySet<string>; elle?: ReadonlySet<string> } = {},
): { izler: string[]; sonuc: GenislikSonucu; ortala: boolean; min: number } | null {
  // Tur 63-A (KAPI canlı: Performans karnesinde başlık "Ta…", sayı sütunları dar, metin sütunu ekranın yarısı) — varsayılan
  // genişlik dengeli: BAŞLIK HİÇBİR SÜTUNDA KESİLMEZ (en az başlık + huni + ok + (i)); türlü sütun sayfanın verdiği iz olsa
  // da içeriğe göre ölçülür (verilen px alt sınırdır); türsüz esnek (fr) sütun metin sayılır → üst sınırlı (360), artan yer
  // tüm ölçülen sütunlara orantılı. Kullanıcının tutamakla verdiği genişlik (`elle`) olduğu gibi kalır.
  const izOf = (c: Column<T>) => turluKolon(c).width
  const esnekIz = (iz: string | undefined) => !!iz && /fr\)?$/.test(iz)
  const pxIz = (iz: string | undefined) => !!iz && /^\d+px$/.test(iz)
  const elle = (c: Column<T>) => !!opts.elle?.has(c.key)
  const uygun = kolonlar.map((c) => !elle(c) && (!!c.tur || esnekIz(c.width)))
  const basMin = (c: Column<T>) => idealGenislik({ baslik: c.header, tur: 'metin', degerler: [], huni: !!opts.huni, ok: !!c.sortValue }) + (c.info ? 18 : 0)
  // türsüz sabit px sütunun izi başlığı kesiyorsa başlık genişliğine çıkar
  const sabitPx = kolonlar.map((c, i) => (uygun[i] || elle(c) || !pxIz(izOf(c)) ? null : Math.max(izTabani(izOf(c)), basMin(c))))
  const yukseldi = kolonlar.some((c, i) => sabitPx[i] !== null && sabitPx[i] !== izTabani(izOf(c)))
  const olculen = uygun.some(Boolean)
  // ölçülecek sütun yok ve gizleme kapalı → bugünkü düzen (sayfanın izleri + minWidth)
  if (!olculen && !opts.gizle && !yukseldi) return null
  const ornek = rows.slice(0, OLCU_ORNEK)
  const n = kolonlar.length + (opts.selectable ? 1 : 0)
  const ic = ROW_PAD + Math.max(0, n - 1) * ROW_GAP + (opts.selectable ? 32 : 0) + KAYDIRMA_PAYI
  // Tur 48-F (KAPI 1366 ölçümü: izleri elle px verilmiş iki tablo 1576/1293 ve 1370/1293 kayıyordu): ölçülmeyen sütun
  // (elle iz ya da türsüz) da sığma hesabına ve 3. adıma girer — genişliği SABİT (px = verilen; minmax/fr = alt sınırı),
  // çizilen izi olduğu gibi kalır (fr esnemeye devam eder). Türsüz sütun gizleme sırasında metin sayılır.
  const olcu = kolonlar.map((c, i) => {
    const gizleme = dataTableGizleme(c, i === 0, !!opts.korunan?.has(c.key))
    if (!uygun[i]) return { anahtar: c.key, tur: c.tur ?? 'metin', ideal: sabitPx[i] ?? izTabani(izOf(c)), gizleme, sabit: true }
    const tur = c.tur ?? 'metin'
    const t = turDavranisi(tur)
    const ideal = idealGenislik({ baslik: c.header, tur, degerler: ornek.map((r) => olcuMetni(c, r)), huni: !!opts.huni, ok: !!c.sortValue }) + (c.info ? 18 : 0)
    // sayfanın verdiği iz (px / minmax alt sınırı) yalnız ALT sınırdır; başlık hiçbir adımda kesilmez
    const verilen = c.width ? izTabani(c.width) : 0
    return { anahtar: c.key, tur, ideal: Math.max(ideal, izTabani(t.iz), verilen), gizleme, alt: Math.max(basMin(c), verilen) }
  })
  const sonuc = sutunGenislikleri(olcu, Math.max(0, kap - ic), TABLO_TAVAN, { gizle: !!opts.gizle })
  // ölçülen sütun yoksa, hiçbir şey gizlenmediyse ve başlık için büyüyen sütun yoksa bugünkü düzen değişmez
  if (!olculen && !sonuc.gizli.length && !yukseldi) return null
  // gizlenen sütunun ızgara aralığı (ROW_GAP) da düşer: kap payı tüm sütunlarla hesaplandı → güvenli tarafta kalır
  const gorunen = kolonlar.filter((c) => !sonuc.gizli.includes(c.key))
  // Tur 54 (karar: "tablolar sağa sola tam oturmuyor" + "ilk açılışta tam genişlikte açılıp sonra daralıyor"): esneyen (fr)
  // iz yoksa artan yer artık ORTALANMAZ — ölçülen izler `minmax(<ölçü>px, <ölçü>fr)` olur: en az ölçülen genişlik, artan
  // yer ölçüyle orantılı paylaşılır → tablo kabın tam genişliğinde, ölçüm öncesi (fr) çizimle aynı dış genişlikte.
  const esneyenVar = gorunen.some((c) => !uygun[kolonlar.indexOf(c)] && /fr\)?$/.test(turluKolon(c).width ?? 'fr'))
  const izler = gorunen.map((c) => {
    const i = kolonlar.indexOf(c)
    if (!uygun[i]) return sabitPx[i] !== null ? `${sabitPx[i]}px` : (turluKolon(c).width ?? 'minmax(120px, 1fr)')
    const g = sonuc.genislik[c.key]
    if (g === undefined) return `${izTabani(turluKolon(c).width)}px`
    return esneyenVar ? `${g}px` : `minmax(${g}px, ${g}fr)`
  })
  const ortala = false
  // en küçük genişlik YALNIZ görünen izlerden (sabit izler `sonuc.toplam` içinde): gizlenen sütunun aralığı/izi sayılırsa
  // tablo kabı taşar (KAPI 1280 ölçümü: 6 sütun gizliyken min 1224 > kap 1207)
  const gorunenN = izler.length + (opts.selectable ? 1 : 0)
  const min = sonuc.toplam + ROW_PAD + Math.max(0, gorunenN - 1) * ROW_GAP + (opts.selectable ? 32 : 0)
  return { izler, sonuc, ortala, min }
}

/**
 * Tur 63-G2 — tablet izi (768–1279 px: ölçüm yok, sayfanın verdiği izler) başlığı KESMEZ: izin alt sınırı en az başlık +
 * huni + ok + (i) (masaüstü ölçümündeki `basMin` ile aynı hesap). Ölçüm: liste tablolarında @768 iki kelimelik başlık 70 px izde,
 * uzun para başlığı 104 px izde kırpılıyordu. `taban` = izin en az genişliği (tablo `min` hesabı).
 */
export function basligaGoreIz(c: { header: string; width?: string; sortValue?: unknown; info?: unknown }, huni: boolean): { iz: string; taban: number } {
  const bas = idealGenislik({ baslik: c.header, tur: 'metin', degerler: [], huni, ok: !!c.sortValue }) + (c.info ? 18 : 0)
  const w = c.width
  const px = w ? /^(\d+)px$/.exec(w) : null
  if (px) {
    const t = Math.max(Number(px[1]), bas)
    return { iz: `${t}px`, taban: t }
  }
  const mm = w ? /^minmax\((\d+)px,\s*(.+)\)$/.exec(w) : null
  if (mm) {
    const t = Math.max(Number(mm[1]), bas)
    return { iz: `minmax(${t}px, ${mm[2]})`, taban: t }
  }
  if (!w) {
    const t = Math.max(120, bas)
    return { iz: `minmax(${t}px, 1fr)`, taban: t }
  }
  return { iz: w, taban: izTabani(w) }
}

/** K7: bu genişliğin altında (px) tablo dar kipe geçer (560/420 çekmece). */
export const DAR_ESIK = 900
/** dar kipte görünen en çok sütun (kimlik + 1–2 değer + durum) ve alt yazıya inen en çok sütun */
const DAR_EN_COK = 4
const ALT_EN_COK = 2

/**
 * K7 tablo kuralı (Mesaj 25): 960 tam tablo; 560/420'de en çok 4 sütun — kimlik + değerler + durum. Gizlenenlerin ilk
 * ikisi kimliğin altında tek satır gri alt yazı, kalanı satıra dokununca açılan ayrıntıda. Genişlik bilinmiyorsa tam.
 */
export function compactColumns<C extends { key: string; compact?: Column<unknown>['compact'] }>(
  columns: readonly C[],
  width: number | null,
): { shown: C[]; sub: C[]; detail: C[]; dar: boolean } {
  if (width === null || width >= DAR_ESIK || columns.length === 0) return { shown: [...columns], sub: [], detail: [], dar: false }
  const kimlik = columns.find((c) => c.compact === 'id') ?? columns[0]!
  const durum = columns.find((c) => c.compact === 'status' && c !== kimlik)
  const yer = DAR_EN_COK - 1 - (durum ? 1 : 0)
  const aday = columns.filter((c) => c !== kimlik && c !== durum)
  const degerler = [...aday.filter((c) => c.compact === 'value'), ...aday.filter((c) => c.compact === undefined)].slice(0, yer)
  const shown = columns.filter((c) => c === kimlik || c === durum || degerler.includes(c))
  const gizli = columns.filter((c) => !shown.includes(c))
  const sub = gizli.filter((c) => c.compact !== 'detail').slice(0, ALT_EN_COK)
  const detail = gizli.filter((c) => !sub.includes(c))
  return { shown, sub, detail, dar: true }
}

function duzMetin<T>(c: Column<T>, r: T): string | undefined {
  if (c.text) return c.text(r)
  const v = c.sortValue?.(r)
  return typeof v === 'string' ? v : undefined
}

export type SortState = { key: string; dir: 'asc' | 'desc' } | null

/** Satır ızgarasının boşluk ve iç kenarı (ui.css `.dui-table__row`: gap 12px, padding 0 16px). */
const ROW_GAP = 12
const ROW_PAD = 32

/**
 * Sütun izlerinin EN AZ genişliği (px): sabit "120px" ve "minmax(140px, 2fr)"ın alt sınırı + boşluklar + kenar.
 * Tablo `minWidth`'i bundan küçükse son sütun kabın dışına taşar (kesilir). Seçim kutusu sütunu dahil değil.
 */
export function minTableWidth(columns: readonly { width?: string }[], opts?: { selectable?: boolean }): number {
  let sum = 0
  for (const c of columns) {
    const w = c.width ?? ''
    const m = /^(\d+)px$/.exec(w) ?? /^minmax\((\d+)px/.exec(w)
    sum += m ? Number(m[1]) : 120 // genişliksiz sütun: minmax(120px, 1fr)
  }
  const n = columns.length + (opts?.selectable ? 1 : 0)
  return sum + (opts?.selectable ? 32 : 0) + Math.max(0, n - 1) * ROW_GAP + ROW_PAD
}

/**
 * Katman (çekmece/diyalog) kapanınca odağı geri ver: açan öğe hâlâ sayfadaysa ona; değilse (ör. açan düğme
 * kayboldu) sayfadaki ilk tabloya — odak `body`'ye düşüp klavye ölmesin (Tur 18 Ş3).
 * Odak zaten sayfada anlamlı bir yerdeyse (kullanıcı başka yere tıkladı) dokunulmaz.
 */
export function restoreFocus(prev: Element | null) {
  const now = document.activeElement
  if (now && now !== document.body && now.isConnected) return
  if (prev instanceof HTMLElement && prev.isConnected && prev !== document.body) {
    // açan öğe bir tablo hücresindeki düğmeyse tablonun kendisine: satır sanal listeden düşünce odak kaybolmasın,
    // j/k/x/Enter etkin satırdan sürsün
    const grid = prev.closest<HTMLElement>('.dui-table[role="grid"]')
    ;(grid ?? prev).focus({ preventScroll: true })
    return
  }
  document.querySelector<HTMLElement>('.dui-table[role="grid"]')?.focus({ preventScroll: true })
}

/** Odak "boşta" mı (hiçbir giriş/düğme odakta değil) — tablo açılışta odak alırken başkasının odağını çalmaz. */
function focusIsIdle(): boolean {
  const a = document.activeElement
  return a === null || a === document.body || a === document.documentElement
}

/** Görünür yükseklik ölçülene kadar (ilk çizim) kullanılan yükseklik — sayfa kipinde pencere bandı, `fill`de kap. */
export const FILL_FALLBACK_H = 480


const COLLATOR = new Intl.Collator('tr-TR', { numeric: true, sensitivity: 'base' })

export function sortRows<T>(rows: readonly T[], col: Column<T> | undefined, dir: 'asc' | 'desc'): T[] {
  if (!col?.sortValue) return [...rows]
  const get = col.sortValue
  const sign = dir === 'asc' ? 1 : -1
  return [...rows].sort((a, b) => {
    const va = get(a)
    const vb = get(b)
    const na = va === null || va === undefined || (typeof va === 'number' && !Number.isFinite(va))
    const nb = vb === null || vb === undefined || (typeof vb === 'number' && !Number.isFinite(vb))
    if (na || nb) return na === nb ? 0 : na ? 1 : -1
    if (typeof va === 'number' && typeof vb === 'number') return (va - vb) * sign
    return COLLATOR.compare(String(va), String(vb)) * sign
  })
}

type TelefonSlotu = NonNullable<Column<unknown>['phoneSlot']>
const TELEFON_ALT_SATIR_H = 100
/**
 * Telefon kartı yerleri (Tur 64-A): sütunlar kullanıcı düzeninden (katalog) gelince `phoneSlot` taşımaz; kartta yalnız
 * durum rozeti kalıyordu. Başlık yeri boşsa sıradaki ilk metin/kod sütunu başlık, ikincisi alt satır, ilk tutar/sayı
 * sütunu değer olur. Verilmiş yerlere dokunulmaz.
 */
export function telefonSlotlari<T>(columns: readonly Column<T>[]): Map<string, TelefonSlotu> {
  const m = new Map<string, TelefonSlotu>()
  for (const c of columns) if (c.phoneSlot) m.set(c.key, c.phoneSlot)
  const dolu = new Set(m.values())
  // hiç yer verilmemiş tablo telefon kartına dönmez (eski düzen) — yalnız yarım kalmış kartı tamamla.
  // `alt` kart kurmaz: tek başına verildiyse tablo eski düzende kalır, o sütun sıradan sütundur.
  if (![...dolu].some((y) => y !== 'alt')) return new Map()
  if (dolu.has('title')) return m
  const bos = columns.filter((c) => !m.has(c.key))
  // Tur 77: katalog sütununda tutar türü `para`; tanınmayınca tutar başlık adayına düşer, değer yerine sayı gelirdi
  const yazi = bos.filter((c) => c.tur !== 'tutar' && c.tur !== 'para' && c.tur !== 'sayi')
  const sayi = bos.find((c) => c.tur === 'tutar' || c.tur === 'para') ?? bos.find((c) => c.tur === 'sayi')
  if (yazi[0]) m.set(yazi[0].key, 'title')
  if (yazi[1] && !dolu.has('meta')) m.set(yazi[1].key, 'meta')
  if (sayi && !dolu.has('value')) m.set(sayi.key, 'value')
  return m
}

const EYLEM_SUTUNU = /^(islem|islemler|eylem|eylemler|aksiyon)$/
/**
 * Tur 86-h: telefonda yatay kayan tablo yok. Yer verilmemiş tablo da karta düşer: ilk yazı ana ad, ikincisi alt satır,
 * durum sütunu rozet, ilk sayı değer, işlem sütunu sağda. Yalnız telefon içindir; 768 ve üstünde `telefonSlotlari` geçerlidir.
 */
export function telefonKartSlotlari<T>(columns: readonly Column<T>[]): Map<string, TelefonSlotu> {
  const verilen = telefonSlotlari(columns)
  if (verilen.size > 0) return verilen
  const m = new Map<string, TelefonSlotu>()
  // yalnız `alt` verilmiş sütun kart kurmaz, satırı da uzatmaz: ikinci satırda sıradan bilgi olarak durur
  for (const c of columns) if (c.phoneSlot === 'alt') m.set(c.key, 'meta')
  const eylem = columns.find((c) => EYLEM_SUTUNU.test(c.key))
  if (eylem) m.set(eylem.key, 'eylem')
  const bos = columns.filter((c) => !m.has(c.key))
  const durum = bos.find((c) => c.tur === 'durum' || c.key === 'durum')
  if (durum) m.set(durum.key, 'badge')
  const sayiMi = (c: Column<T>) => c.tur === 'tutar' || c.tur === 'para' || c.tur === 'sayi'
  const sayi = bos.find((c) => (c.tur === 'tutar' || c.tur === 'para') && c !== durum) ?? bos.find((c) => c.tur === 'sayi' && c !== durum)
  if (sayi) m.set(sayi.key, 'value')
  const yazi = bos.filter((c) => c !== durum && !sayiMi(c))
  if (yazi[0]) m.set(yazi[0].key, 'title')
  else if (sayi) {
    m.delete(sayi.key)
    m.set(sayi.key, 'title')
  }
  if (yazi[1] && !m.has(yazi[1].key) && ![...m.values()].includes('alt')) m.set(yazi[1].key, 'alt')
  const kalan = yazi.slice(1).find((c) => !m.has(c.key))
  if (kalan && !durum) m.set(kalan.key, 'meta')
  return m
}

/**
 * Tablo — sıralama, yapışkan başlık, klavye (j/k veya ↑/↓ gez · Enter aç · x seç), çoklu seçim, sanal liste.
 * Yalnız görünen satırlar DOM'a basılır (41.000 satırda da akıcı). Dar ekranda yatay kaydırılır, kırılmaz.
 * SAYFA KİPİ (Tur 49-T, ekran kuralı "sayfa içinde ayrı kayan kutu YOK"): sayı verilmeyen ve çekmece/pencere içinde
 * olmayan tablo kendi içinde dikey KAYMAZ — tüm yüksekliğiyle akar, dikey kaydırmayı sayfa yapar, başlık satırı sayfaya
 * göre yapışır (`--dui-tablo-ust`). Sanal liste penceredeki görünür banttan hesaplanır (yine yalnız görünen satırlar).
 * Mesaj 40 (Tur 52 P0, kural B2/C): tablo kutusunda sabit yükseklik YOK. `height` sayısı verilse de YOK SAYILIR (tip
 * kırılmasın diye kaldı; P1 çağıranlardan siler). Çekmece/pencere içinde de aynı kip: tek iç kaydırma çekmece gövdesidir,
 * tablo onun içinde akar, başlık gövdeye yapışır (`--dui-tablo-ust: 0`). `fill` = sayfanın ana tablosu (`dui-table--fill`).
 */
/**
 * Tur 59 (karar: "analizler sayfası sonsuza kadar uzuyor"): `sayfaBoyu` verilen tablo SAYFALANIR — sıralama TÜM satırlarda,
 * ekranda o sayfanın satırları, altında "1–25 / 200" + Önceki/Sonraki. Sıralama ya da satırlar değişince 1. sayfaya döner.
 * Verilmezse bugünkü düzen (tüm satırlar, sayfa kaydırması).
 */
export function DataTable<T>({ sayfaBoyu, onSayfa, ...tp }: Parameters<typeof DataTableIc<T>>[0] & { sayfaBoyu?: number; onSayfa?: (s: TabloSayfaBilgisi | null) => void }) {
  const darEkran = useMedia(MQ_TABLET_DOWN)
  const baski = useBaskiKipi()
  const boy = sayfaBoyu ?? (tp.height === 'fill' && darEkran && !baski ? DAR_SAYFA_BOYU : undefined)
  const bildir = useRef(onSayfa)
  useEffect(() => {
    bildir.current = onSayfa
  })
  // sayfalanmayan tablo (masaüstü / baskı): sayfa bilgisi yok — ListFooter düğmesi her zamanki gibi
  useEffect(() => {
    if (!boy) bildir.current?.(null)
  }, [boy])
  return boy ? <SayfaliTablo {...tp} sayfaBoyu={boy} onSayfa={onSayfa} /> : <DataTableIc {...tp} />
}

/** Tur 83: sayfalanan tablonun KESİN sayfa durumu (`DataTable` `onSayfa`); sayfalanmayan tabloda `null`. */
export interface TabloSayfaBilgisi {
  sayfa: number
  sayfaSayisi: number
  sonSayfa: boolean
}

/** Tur 83: liste sayfasının ana tablosu ↔ `ListFooter` köprüsü — `onSayfa={set}` tabloya, `sayfa={bilgi}` alt çubuğa:
 *  dar ekranda (sayfalı) "Sonraki N yükle" yalnız SON sayfada; sayfalanmayan tabloda her zamanki gibi. */
export function useListeSayfasi() {
  return useState<TabloSayfaBilgisi | null>(null)
}

/**
 * Tur 83 (telefon ölçümü: ana liste yüklenen 500 satırı sayfaya döküyordu, 28.800 px): telefon/tablette (≤1279) sayfanın
 * ana tablosu (`height="fill"`) `sayfaBoyu` verilmese de bu boyda sayfalanır — "1–25 / 500" + Önceki/Sonraki.
 * Masaüstünde (≥1280) `fill` sayfalanmaz; baskıda tüm satırlar.
 */
export const DAR_SAYFA_BOYU = 25

function SayfaliTablo<T>({ sayfaBoyu, onSayfa, ...tp }: Parameters<typeof DataTableIc<T>>[0] & { sayfaBoyu: number; onSayfa?: (s: TabloSayfaBilgisi | null) => void }) {
  const disaridan = tp.onSortChange !== undefined
  const [ownSort, setOwnSort] = useState<SortState>(tp.initialSort ?? null)
  const sort = disaridan ? (tp.sort ?? null) : ownSort
  const sirali = useMemo(
    () => (disaridan || !sort ? tp.rows : sortRows(tp.rows, tp.columns.find((c) => c.key === sort.key), sort.dir)),
    [disaridan, sort, tp.rows, tp.columns],
  )
  // sıralama ya da satır kümesi değişince 1. sayfa. Tur 83: sona eklenerek büyüyen liste (onNearEnd) okunan sayfada kalır —
  // ilk satır değişirse (yeni süzgeç/sıra) yine 1. sayfa.
  const ekleme = tp.onNearEnd !== undefined
  const ilk = sirali[0]
  const ilkAnahtar = ekleme && ilk !== undefined ? tp.rowKey(ilk) : ''
  const sy = useTabloSayfasi(sirali, sayfaBoyu, `${sort?.key ?? ''}:${sort?.dir ?? ''}|${ilkAnahtar}`, ekleme)
  // Tur 83: etkin (açık) satır başka sayfadaysa o sayfa açılır — her yeni seçimde bir kez; satırlar sonradan gelirse
  // (yükleme) bulununca. Kullanıcı sonra sayfa değiştirebilir (geri çekilmez).
  const secili = tp.seciliSatir ?? null
  const [islenen, setIslenen] = useState<string | null>(null)
  if (secili !== islenen) {
    const i = secili === null ? -1 : sirali.findIndex((r) => tp.rowKey(r) === secili)
    if (secili === null || i >= 0) setIslenen(secili)
    if (i >= 0) sy.setSayfa(Math.floor(i / sayfaBoyu) + 1)
  }
  // "sona yakın" yüklemesi yalnız SON sayfada: ara sayfanın sonu listenin sonu değildir
  const sonSayfa = sy.sayfa >= sy.son
  const kayamaz = tp.onKayamaz
  // Tur 83: kesin sayfa bilgisi dışarı (ListFooter "Sonraki N yükle" yalnız son sayfada); söküldüğünde null
  const sayfaBildir = useRef(onSayfa)
  useEffect(() => {
    sayfaBildir.current = onSayfa
  })
  useEffect(() => {
    sayfaBildir.current?.({ sayfa: sy.sayfa, sayfaSayisi: sy.son, sonSayfa })
  }, [sy.sayfa, sy.son, sonSayfa])
  useEffect(() => () => sayfaBildir.current?.(null), [])
  return (
    <>
      <DataTableIc
        {...tp}
        rows={sy.gorunen}
        tumSatirlar={sirali}
        sort={sort}
        onSortChange={(s) => {
          if (disaridan) tp.onSortChange?.(s)
          else setOwnSort(s)
        }}
        onNearEnd={sonSayfa ? tp.onNearEnd : undefined}
        onKayamaz={kayamaz && (sonSayfa ? kayamaz : () => kayamaz(false))}
      />
      <TabloSayfaGezgini s={sy} ad={tp.label} />
    </>
  )
}

function DataTableIc<T>({
  rows,
  columns: verilenKolonlar,
  rowKey,
  label,
  onOpen,
  satirAyrinti,
  selectable,
  selected,
  onSelectionChange,
  height,
  rowHeight: rowHeightProp,
  overscan = 8,
  initialSort = null,
  sort: sortProp,
  onSortChange,
  minWidth = 640,
  empty,
  fit,
  fitWidth,
  matrix,
  openLabel = 'Aç',
  className,
  onNearEnd,
  onKayamaz,
  headerExtra,
  headerClass,
  pinFirst,
  onResize,
  onSiraDegis,
  elleGenislik,
  tamSatir,
  seciliSatir,
  tumSatirlar,
}: {
  rows: readonly T[]
  columns: Column<T>[]
  rowKey: (row: T) => string
  label: string
  onOpen?: (row: T) => void
  /** Açılır satır: verilince satır tıklaması, Enter ve → satırın altında bu paneli açar (`onOpen` çağrılmaz); ← ve panelde
   *  Esc kapatır. Birden çok satır açık kalabilir; satır kümesinden düşen satır (sayfa, süzgeç) kapanır. */
  satirAyrinti?: (row: T) => ReactNode
  selectable?: boolean
  selected?: ReadonlySet<string>
  onSelectionChange?: (next: Set<string>) => void
  /** @deprecated Mesaj 40: sayı YOK SAYILIR (sayfa kayar). Yalnız `'fill'` anlamlı: sayfanın ana tablosu. */
  height?: number | 'fill'
  /** satır yüksekliği (px). Verilirse veri satırları BU yükseklikte çizilir — sanal liste hesabıyla aynı sayı
   *  (iki satırlı hücre için 48/64). Verilmezse `--dui-row-h` (36 · telefonda 56). */
  rowHeight?: number
  overscan?: number
  initialSort?: SortState
  /** denetimli sıralama: verilirse satırlar YENİDEN SIRALANMAZ (sıralama çağıranda, ör. sunucuda) */
  sort?: SortState
  onSortChange?: (next: SortState) => void
  minWidth?: number
  empty?: ReactNode
  /** K7 genişlik duyarlı kip: kabın genişliği <900 px ise en çok 4 sütun + alt yazı + satır ayrıntısı (yatay kaydırma yok) */
  fit?: boolean
  /** `fit` için genişliği sabitle (vitrin/test); verilmezse ölçülür */
  fitWidth?: number
  /** matris kipi: dar kip uygulanmaz; yatay kaydırma serbest, ilk sütun sabit */
  matrix?: boolean
  /** dar kipte satır ayrıntısındaki aç düğmesinin metni (ör. "<tür> çekmecesini aç") */
  openLabel?: string
  /** kayan kaba ek sınıf */
  className?: string
  /** kayan kap sona yaklaşınca (son 2 satır) — sonraki sayfayı yükle */
  onNearEnd?: () => void
  /** Tur 61-H: tabloyu taşıyan kap (ata/belge) daha aşağı kaydırılamıyor mu — her ölçümde bildirilir (çıkışsız liste için
   *  "Sonraki N yükle" düğmesi; yalnız kullanıcı kaydırmasıyla yükleyen liste kaydırılamayan kapta takılı kalmasın) */
  onKayamaz?: (kayamaz: boolean) => void
  /** başlık hücresine ek (ör. sütun filtresi hunisi); geniş kipte */
  headerExtra?: (key: string) => ReactNode
  /** başlık hücresine ek sınıf (ör. filtreli sütun) */
  headerClass?: (key: string) => string | undefined
  /** geniş tablo: ilk sütun (ve seçim kutusu) yatay kaydırmada sabit */
  pinFirst?: boolean
  /** sütun genişliği tutamacı: sürükle / ←→ ile px bildirir (genişliği çağıran `width`e yazar) */
  onResize?: (key: string, px: number) => void
  /** Tur 63-A: başlığı sürükle-bırak ile sütun yeri değiştirme — verilirse etkin; yeni sıra `columns` prop'unun TÜM
   *  anahtarlarıdır (ölçüyle gizlenenler dahil). İlk sütun (Sütunlar panelindeki gibi) sabittir, seçim kutusu sütun
   *  değildir. Klavye yedeği: tablonun Sütunlar paneli (yukarı/aşağı). Dar kipte kapalı. */
  onSiraDegis?: (yeniSira: string[]) => void
  /** Tur 63-A: kullanıcının tutamakla verdiği genişlikler (px, sütun anahtarına göre) — bu sütunlar ölçülmez, verilen
   *  genişlikte çizilir (varsayılan dengeli genişlik kuralı yalnız diğer sütunlara) */
  elleGenislik?: Readonly<Record<string, number>>
  /** Tur 63-A: tüm genişliğe yayılan satır (ör. grup başlığı) — işlev o satır için içerik döndürürse satır sütun ızgarasına
   *  bağlı kalmadan TEK hücre olarak çizilir (`role=gridcell`, `aria-colspan` = tüm sütunlar); içerik yatay kaydırmada
   *  görünür alanın solunda durur. null/undefined → olağan satır. */
  tamSatir?: (row: T) => ReactNode | null | undefined
  /** Tur 61-A2: ana-ayrıntı listesinde AÇIK satırın anahtarı — seçim vurgusuyla çizilir (`aria-current`); seçim kutusu açmaz */
  seciliSatir?: string | null
  /** Tur 61-A3 (B1): sayfalı tabloda TÜM (süzülmüş, sıralı) satırlar — "Tümünü seç" yalnız ekrandaki sayfayı değil bunları
   *  seçer; satır satır seçim zaten kümeye ekler/çıkarır, sayfa değişince diğer sayfaların seçimi korunur. Verilmezse `rows`. */
  tumSatirlar?: readonly T[]
}) {
  const id = useId()
  const elleAnahtar = elleGenislik ? JSON.stringify(elleGenislik) : ''
  const hamKolonlar = useMemo(() => {
    const g = elleAnahtar ? (JSON.parse(elleAnahtar) as Record<string, number>) : null
    return g && Object.keys(g).length ? verilenKolonlar.map((c) => (g[c.key] ? { ...c, width: `${g[c.key]}px` } : c)) : verilenKolonlar
  }, [verilenKolonlar, elleAnahtar])
  const elleSet = useMemo(() => (elleAnahtar ? new Set(Object.keys(JSON.parse(elleAnahtar) as Record<string, number>)) : undefined), [elleAnahtar])
  const tumKolonlar = useMemo(() => hamKolonlar.map((c) => uzunDegerSola(turluKolon(c), c, rows)), [hamKolonlar, rows])
  const cati = useContext(CatiGizlemeContext)
  const phone = useMedia(MQ_PHONE)
  const printing = useMedia('print')
  const scrollRef = useRef<HTMLDivElement>(null)
  // Tur 64-B: kesilen hücre / alt yazı tam metnini title'da taşır (üç nokta CSS'te: .dui-table__cell, .dui-table__alt)
  useKesikBaslik(scrollRef, '[role=gridcell].dui-table__cell:not(.dui-table__cell--kimlik), .dui-table__alt')
  const tabletAlti = useMedia(MQ_TABLET_DOWN)
  // kap her zaman ölçülür (dar kip + 6 adımlı genişlik); `fitWidth` vitrin/test için sabitler
  const kapGenislik = useElementWidth(scrollRef, fit ? fitWidth : undefined, [fit, rows.length > 0])
  // Tur 86-h: telefon kartı K7 dar kipini (kimlik + gri alt yazı) ezer; kart kendi yerleriyle çizilir
  const telefonKarti: boolean = phone && !matrix && [...telefonKartSlotlari(tumKolonlar).values()].some((y) => y !== 'alt')
  const kip0 = compactColumns(tumKolonlar, fit && !matrix && !telefonKarti ? kapGenislik : null)
  const dar = kip0.dar
  const hasRows = rows.length > 0
  // Mesaj 37 (6 adım): masaüstünde (≥1280) türlü sütunlar ölçülür; tablet/telefon/dar/matris bugünkü izlerle. Tur 48-D:
  // çatı varken (not çipi) 3. adım açık — sığmayan sütun öncelikle gizlenir, "göster" denince gizlenmez.
  const gizle = !!cati && !cati.goster
  const korunan = cati?.korunan
  // Tur 63-A (63-B ölçümü: ölçüm her çizimde yeniden koşuyordu) — ölçüm yalnız kap genişliği, sütun TANIMI (anahtar · başlık ·
  // tür · iz · ölçüye giren alanlar) ya da satır KÜMESİ değişince koşar: sayfa her çizimde yeni sütun dizisi / yeni satır
  // dizisi (aynı satırlar) / yeni başlık eki işlevi verse de ölçüm tekrarlanmaz.
  const huni = !!headerExtra
  const olcuSatirlari = useSabitDizi(rows)
  const kolonImza = hamKolonlar.map(kolonOlcuImzasi).join('')
  // eslint-disable-next-line react-hooks/exhaustive-deps -- kimlik değil tanım (kolonImza) izlenir
  const olcuKolonlari = useMemo(() => hamKolonlar, [kolonImza])
  const olcuHam = useMemo(
    () => (kapGenislik === null || tabletAlti || matrix || !hasRows ? null : dataTableGenislikleri(olcuKolonlari, olcuSatirlari, kapGenislik, { selectable, huni, gizle, korunan, elle: elleSet })),
    [kapGenislik, tabletAlti, matrix, hasRows, olcuKolonlari, olcuSatirlari, selectable, huni, gizle, korunan, elleSet],
  )
  const olcu = dar ? null : olcuHam
  const gizliAnahtar = olcu?.sonuc.gizli.join('\u0000') ?? ''
  const columns = useMemo(() => {
    const g = new Set(gizliAnahtar ? gizliAnahtar.split('\u0000') : [])
    return g.size ? tumKolonlar.filter((c) => !g.has(c.key)) : tumKolonlar
  }, [tumKolonlar, gizliAnahtar])
  const gizliBasliklar = useMemo(() => (gizliAnahtar ? tumKolonlar.filter((c) => gizliAnahtar.split('\u0000').includes(c.key)).map((c) => c.header) : []), [tumKolonlar, gizliAnahtar])
  // `alt` yeri yalnız çizilen sütunda ve gerçek telefon kartında yer açar: başlık + değer satırları + en çok iki satır alt
  // metin (sanal liste sabit yükseklik ister). Sütun gizliyse, öncelikle düşüyorsa ya da tablo kart değilse satır aynı kalır.
  const altSatirli =
    phone &&
    columns.some((c) => c.phoneSlot === 'alt' && c.priority !== 3) &&
    columns.some((c) => c.phoneSlot && c.phoneSlot !== 'alt')
  // Tur 86: telefon liste ekranında satır tasarımdaki iki satırlı 66 px (alt yuva ikinci satırda); başka yerde eski yükseklik
  const telefonListe = useContext(TelefonListeContext)
  // Tur 94-E: telefon liste kartında ikinci satıra düşen yuva (alt/meta/rozet; öncelik 3 telefonda gizli) yoksa kart tek satır
  // 44 px — tablo düzeyinde karar (sanal liste sabit yükseklik ister; satır satır boş rozet ölçülmez)
  // Tur 94-E Z: ikinci satıra düşen tek yuva rozetse (alt/meta yok) rozet ilk satıra, ad ile değer arasına çıkar — rozet
  // çoğu satırda boşken ikinci satır boş kalıyordu; kart yine tek satır (`dui-table--tel1r`)
  const ikinciSatirYuvalari =
    phone && telefonListe && !matrix
      ? [...telefonKartSlotlari(columns)].filter(([k, y]) => y !== 'title' && y !== 'value' && y !== 'eylem' && columns.find((c) => c.key === k)?.priority !== 3).map(([, y]) => y)
      : []
  const rozetUstte = ikinciSatirYuvalari.length > 0 && ikinciSatirYuvalari.every((y) => y === 'badge')
  const telefonTekSatir = phone && !!telefonListe && !matrix && (ikinciSatirYuvalari.length === 0 || rozetUstte)
  const rowHeight = phone && telefonListe ? (telefonTekSatir ? 44 : 66) : altSatirli ? Math.max(rowHeightProp ?? 0, TELEFON_ALT_SATIR_H) : (rowHeightProp ?? (phone ? 56 : 36)) // --dui-row-h: 36 · telefonda 56
  const bildir = cati?.bildir
  useEffect(() => {
    bildir?.(gizliBasliklar)
  }, [bildir, gizliBasliklar])
  useEffect(() => () => bildir?.([]), [bildir])
  const kip = dar ? kip0 : { ...kip0, shown: columns }
  const [acikAyrinti, setAcikAyrinti] = useState<string | null>(null)
  const [acikSatirlar, setAcikSatirlar] = useState<ReadonlySet<string>>(() => new Set<string>())
  const [panelBoyu, setPanelBoyu] = useState<ReadonlyMap<string, number>>(() => new Map<string, number>())
  const panelBoyuYaz = useRef((k: string, h: number) => setPanelBoyu((m) => (m.get(k) === h ? m : new Map(m).set(k, h)))).current
  // Satır kümesi değişince çizim sırasında düzeltilir (etki değil). Yeniden yüklemede `rows` bir an boş gelebilir:
  // boş geçiş "satır düştü" sayılmaz, açık paneller kapanmaz
  const [izlenenSatirlar, setIzlenenSatirlar] = useState(olcuSatirlari)
  if (izlenenSatirlar !== olcuSatirlari) {
    setIzlenenSatirlar(olcuSatirlari)
    if (acikSatirlar.size > 0 && olcuSatirlari.length > 0) {
      const kume = new Set(olcuSatirlari.map(rowKey))
      const kalan = [...acikSatirlar].filter((k) => kume.has(k))
      if (kalan.length !== acikSatirlar.size) setAcikSatirlar(new Set(kalan))
    }
  }
  // Tur 63-A: başlık sürükle-bırak — taşınan sütun ve bırakma yeri (hedef sütunun önü / arkası)
  const [tasinan, setTasinan] = useState<string | null>(null)
  const [birak, setBirak] = useState<{ key: string; sonra: boolean } | null>(null)
  const tutamaktan = useRef(false)
  // olay anında okunur (durum güncellemesi dragover'dan önce çizilmemiş olabilir)
  const tasinanRef = useRef<string | null>(null)
  const [ownSort, setOwnSort] = useState<SortState>(initialSort)
  const controlled = onSortChange !== undefined
  const sort = controlled ? (sortProp ?? null) : ownSort
  const [active, setActive] = useState(0)
  const [scrollTop, setScrollTop] = useState(0)
  const [ownSel, setOwnSel] = useState<Set<string>>(() => new Set())
  const sel = selected ?? ownSel
  const fill = height === 'fill'
  // Mesaj 40: her tablo SAYFA KİPİNDE (iç dikey kaydırma yok; sayısal height yok sayılır) — kaydıran sayfa ya da çekmece gövdesi
  const sayfa = true
  /** sayfa kipinde görünür bant: `ust` = tablonun bandın üstünde kalan kısmı (iç kaydırmanın karşılığı), `h` = gövde yüksekliği */
  const [bant, setBant] = useState<{ ust: number; h: number } | null>(null)
  const yakinSon = useRef(onNearEnd)
  const kayamazBildir = useRef(onKayamaz)
  useEffect(() => {
    yakinSon.current = onNearEnd
    kayamazBildir.current = onKayamaz
  })
  // Sayfa kipi iki kap: yapışık başlık kabı (`dui-table__bas`, yatay kaydırması gövdeyle eşlenir) + yalnız yatay kayan gövde
  // (`dui-table__govde`). Başlığın hiçbir atası kaydıran değildir → yapışma sayfaya göre (KAPI 49-T ölçümü: kök kap
  // `overflow-x:auto` iken başlık kabla birlikte kayboluyordu).
  const basRef = useRef<HTMLDivElement>(null)
  const govdeRef = useRef<HTMLDivElement>(null)
  // Tur 57: gövdenin kendi yatay çubuğu yüzlerce satırın altında kalır (ekranda görünmez) → ekranın altına yapışık ikiz
  // çubuk; genişliği gövdenin kaydırma genişliği, yalnız tablo kaba sığmayınca çizilir (null = sığıyor)
  const yatayRef = useRef<HTMLDivElement>(null)
  const [yatay, setYatay] = useState<number | null>(null)
  // son ölçüm ref'te: aynı değer için setState ÇAĞRILMAZ (bağımlılıksız düzen etkisinde aynı değerli setState bile yeniden
  // çizim → etki → setState döngüsü kurar: "Maximum update depth", t35d çekmece testi)
  const yatayOlcu = useRef<number | null>(null)
  useLayoutEffect(() => {
    const el = govdeRef.current
    const yaz = (v: number | null) => {
      if (yatayOlcu.current === v) return
      yatayOlcu.current = v
      setYatay(v)
    }
    if (!el) return yaz(null)
    const olc = () => yaz(el.scrollWidth > el.clientWidth + 1 ? el.scrollWidth : null)
    olc()
    const ro = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(olc)
    ro?.observe(el)
    if (basRef.current?.firstElementChild) ro?.observe(basRef.current.firstElementChild)
    return () => ro?.disconnect()
  })
  // Tur 85: "devamı var" gölgeleri — ortak parça; yatay ikiz çubuk yukarıdaki (Tur 57), dar kipte yatay kayma yok
  useYatayKayma(sayfa && !dar ? govdeRef : null, scrollRef, { sabit: '.dui-table__row--head > .dui-table__cell--pin', deps: [yatay, dar, columns.length, selectable] })
  /** Shift+tık aralığının başı: son tekli seçilen/bırakılan satır (sıralı listede sıra). */
  const anchor = useRef<number | null>(null)
  /** telefonda uzun basış: zamanlayıcı + "bu dokunuş uzun basıştı, tıklamayı yut" */
  const pressTimer = useRef<number | null>(null)
  const longPressed = useRef(false)
  const touchSelect = phone && !!selectable
  const selecting = touchSelect && sel.size > 0
  // Liste sayfası (doldurma kipi) açılınca tablo odak alır — j/k/x/Enter hemen çalışır (Tur 18 Ş1).
  // Odak başka yerdeyse (ör. arama kutusu, açık çekmece) çalınmaz; yalnız ilk dolu çizimde bir kez. Telefonda klavye yok.
  const autoFocused = useRef(false)
  useEffect(() => {
    if (!fill || !hasRows || autoFocused.current || phone) return
    autoFocused.current = true
    if (focusIsIdle()) scrollRef.current?.focus({ preventScroll: true })
  }, [fill, hasRows, phone])
  useEffect(
    () => () => {
      if (pressTimer.current !== null) window.clearTimeout(pressTimer.current)
    },
    [],
  )
  // Sayfa kipi: sanal liste penceredeki (ya da kaydıran atadaki) görünür banttan; sayfa kaydıkça yeniden ölçülür.
  const toplamSatir = rows.length
  useEffect(() => {
    const el = scrollRef.current
    if (!sayfa || !el || !hasRows) return kayamazBildir.current?.(false)
    /** bu satır sayısında kendiliğinden (kaydırmasız) yükleme bir kez: aynı düzende iki ölçüm (etki + ResizeObserver) iki dilim çekmesin */
    let otoYuklendi = false
    // rAF YOK: kaydırma olayında eşzamanlı ölçülür (KAPI 49-T: rAF'a bağlı yeniden çizim ölçümde hiç gelmedi)
    const olc = (kaydirma: boolean) => {
      const ata = kaydiranAta(el)
      const b = gorunurBant(el, ata)
      const basH = (el.firstElementChild as HTMLElement | null)?.offsetHeight || rowHeight
      const r = el.getBoundingClientRect()
      const ust = Math.max(0, Math.round(b.ust - r.top))
      const h = Math.max(rowHeight, Math.round(b.alt - b.ust - basH))
      setBant((o) => (o && o.ust === ust && o.h === h ? o : { ust, h }))
      const kayamaz = r.height > 0 && !asagiKayabilir(el)
      kayamazBildir.current?.(kayamaz)
      if (!yakinSon.current) return
      // Tur 61-G: "sona yakın" = tablonun ALT KENARI (son 2 satır payıyla) görünür bandın içinde. Eski ölçü `ust + h`
      // tablonun banttaki ofsetini düşürüyordu (tablo bandın altından başlayınca ust=0, h=bant boyu): 20 satırlık liste
      // ekranın altına taşsa da "sona yakın" sayılıyordu. Dar kipte satır yüksekliği değişken → satır sayısı değil kenar.
      if (r.bottom - rowHeight * 2 > b.alt) return
      if (kaydirma) return yakinSon.current()
      // Kaydırılamayan kap: düzen ölçülmüşse (yükseklik oturmuş) ve kaydıran (ata ya da belge) daha aşağı inemiyorsa
      // kullanıcı sona kaydıramaz → sıradaki dilim kendiliğinden gelir (yoksa liste "20 / 47"de çıkışsız kalır).
      // Kaydırılabilen kapta ilk çizim/boyut değişimi YÜKLEMEZ: yalnız kullanıcının kaydırması.
      if (kayamaz && !otoYuklendi) {
        otoYuklendi = true
        yakinSon.current()
      }
    }
    olc(false)
    const birak = sayfaKaydirmasiniDinle(el, olc)
    // Tur 61-H: kap boyutu/düzeni OLAYSIZ değişebilir (üstteki içerik kısalır: scrollTop=0, kaydırma olayı yok, pencere aynı)
    // → kap kaydırılabilirken kaydırılamaz olur, liste "20 / 47"de çıkışsız kalırdı. Tablo, ataları (taşıyan kap) ve
    // ataların çocukları (yoldaki kardeşler: kısalan başlık/sekme şeridi) izlenir; sabit katmanda (çekmece) durulur.
    // İlk bildirim (gözlem başlangıcı) düzen oturduktan sonra yeniden ölçer; çift yükleme `otoYuklendi` ile engelli.
    if (typeof ResizeObserver !== 'function') return birak
    const ro = new ResizeObserver(() => olc(false))
    ro.observe(el)
    for (let p = el.parentElement; p && p !== document.documentElement; p = p.parentElement) {
      ro.observe(p)
      for (const c of Array.from(p.children)) if (c !== el && !c.contains(el)) ro.observe(c)
      if (p === document.body || getComputedStyle(p).position === 'fixed') break
    }
    return () => {
      birak()
      ro.disconnect()
    }
  }, [sayfa, hasRows, rowHeight, toplamSatir])
  // sanal listenin penceresi: görünür bant (ölçülene kadar ilk çizim payı — CSS yüksekliği DEĞİL)
  const viewH = bant ? bant.h + rowHeight : FILL_FALLBACK_H
  // Sabit sol şerit (seçim + ilk sütun) kadar kaydırma payı: odak/scrollIntoView ile görünüme gelen hücre (başlık hunisi,
  // satır içi düğme) sabit sütunun ALTINDA kalmaz. Şerit genişliği sütun genişliğiyle değişir → ölçülür.
  useEffect(() => {
    // sayfa kipinde yatay kaydıran gövde kabıdır; başlık kabı da (taşanı gizler ama odak/scrollIntoView onu kaydırır —
    // başlık hunisi sabit sütunun altına girmesin, Tur 61-E3) aynı payı alır
    const el = sayfa && !dar ? (govdeRef.current ?? scrollRef.current) : scrollRef.current
    if (!pinFirst || !el) return
    const kaplar = sayfa && !dar && basRef.current ? [el, basRef.current] : [el]
    const olc = () => {
      const pins = (scrollRef.current ?? el).querySelectorAll<HTMLElement>('.dui-table__row--head > .dui-table__cell--pin')
      const son = pins[pins.length - 1]
      // yapışık hücrenin offsetLeft'i kaydırmayla değişir; ekran konumu (kaba göre) değişmez
      for (const k of kaplar) k.style.scrollPaddingLeft = son ? `${Math.round(son.getBoundingClientRect().right - k.getBoundingClientRect().left - k.clientLeft)}px` : ''
    }
    olc()
    if (typeof ResizeObserver !== 'function') return
    const ro = new ResizeObserver(olc)
    ;(scrollRef.current ?? el).querySelectorAll('.dui-table__row--head > .dui-table__cell--pin').forEach((c) => ro.observe(c))
    return () => ro.disconnect()
  }, [pinFirst, columns, selectable, sayfa, dar])

  const sorted = useMemo(() => {
    if (!sort || controlled) return [...rows]
    return sortRows(rows, columns.find((c) => c.key === sort.key), sort.dir)
  }, [rows, columns, sort, controlled])

  // U43 hücre seçimi: sanal kaydırmada EKRANDA OLMAYAN satırlar veriden (sütun seçimi tüm satırlar; ekrandaki hücre
  // gördüğün metinden). Değer: `text` (düz metin) varsa o; ham sayı yalnız metin sayıysa ya da metinsiz sayı sütununda
  // (sağa yaslı) — sıralama anahtarı (tarih, durum sırası) sayı diye toplanmaz. Geniş kipte DOM sütunu = (seçim kutusu
  // varsa 1 kaydırmalı) sütun sırası; dar kipte kayıt yok → görünen DOM okunur.
  const hucreVerisi: VeriSaglayici | null = dar
    ? null
    : {
        satirSayisi: sorted.length,
        hucre: (r, ci) => {
          const c = columns[ci - (selectable ? 1 : 0)]
          const row = sorted[r]
          if (!c || row === undefined) return undefined
          const sv = c.sortValue?.(row)
          const metin = c.text?.(row) ?? (typeof sv === 'string' ? sv : '')
          const sayi = typeof sv === 'number' && Number.isFinite(sv) && (c.text ? sayiCoz(metin) !== null : c.align === 'end')
          return { metin, ham: sayi ? sv : null }
        },
      }
  useHucreVerisi(scrollRef, hucreVerisi)
  const tabletKolonlari = columns.filter((c) => (c.priority ?? 1) < 3)
  const track = (cs: Column<T>[], sel: boolean) =>
    [sel ? '32px' : null, ...cs.map((c) => c.width ?? 'minmax(120px, 1fr)')].filter(Boolean).join(' ')
  const tplVars = {
    ['--dui-tpl-d' as string]: olcu ? [selectable ? '32px' : null, ...olcu.izler].filter(Boolean).join(' ') : track(columns, !!selectable),
    ['--dui-tpl-t' as string]: [selectable ? '32px' : null, ...tabletKolonlari.map((c) => basligaGoreIz(c, huni).iz)].filter(Boolean).join(' '),
  }
  // tablet: tablonun en az genişliği başlığa göre büyüyen izlerden (sayfanın minWidth'i alt sınır kalır)
  const tabletN = tabletKolonlari.length + (selectable ? 1 : 0)
  const tabletMin = Math.max(minWidth, tabletKolonlari.reduce((t, c) => t + basligaGoreIz(c, huni).taban, 0) + (selectable ? 32 : 0) + Math.max(0, tabletN - 1) * ROW_GAP + ROW_PAD)
  // Satırın çizilen yüksekliği = sanal liste hesabındaki yükseklik. Eskiden `rowHeight` yalnız hesaba giriyor, satır CSS'teki
  // 36 px'te kalıyordu: iki satırlı hücre sıkışıyor, kaydırma boşlukları kayıyordu (Bulgular 64 → 36, Tur 10 notu).
  const rowVars = rowHeightProp !== undefined || altSatirli ? { ...tplVars, height: rowHeight } : tplVars
  const slotlar = phone && !matrix ? telefonKartSlotlari(columns) : telefonSlotlari(columns)
  const slotted = [...slotlar.values()].some((y) => y !== 'alt')
  const pClass = (c: Column<T>) =>
    (c.align === 'center' ? ' dui-table__cell--orta' : '') +
    (c.tur ? ` ${turSinifi(c.tur)}` : '') +
    (c.align === 'start' && c.tur === 'durum' ? ' dui-hiza-sol' : '') +
    ((c.priority ?? 1) > 1 ? ` dui-table__cell--p${c.priority}` : '') +
    (slotlar.has(c.key) ? ` dui-table__cell--ph-${slotlar.get(c.key)}` : slotted ? ' dui-table__cell--ph-none' : '')

  // Geniş tablo (Mesaj 30): ilk veri sütunu ve seçim kutusu yatay kaydırmada yerinde kalır.
  const pinCls = (i: number) => (pinFirst && i === 0 ? ' dui-table__cell--pin' : '')
  // Sabit sol şerit satır kenarından başlar (tablo-filtre.css: ilk sabit hücre satırın sol iç kenarını, her sabit hücre
  // sağındaki boşluğu kendi zeminiyle örter) → kaydırılan hücreler kenarda ve aradaki boşlukta görünmez.
  const pinStyle = (i: number) => (pinFirst && i === 0 ? { left: selectable ? 32 + ROW_GAP + ROW_PAD / 2 : 0 } : undefined)
  // Tur 85: telefon kartında sabit sol şerit yok; `left: 0` + seçim kipinin `right: 8px`i kutuyu satır boyu şeride çevirip yazıyı örtüyordu
  const checkPin = pinFirst && !phone ? ' dui-table__cell--pin' : ''
  const checkPinStyle = pinFirst && !phone ? { left: 0 } : undefined
  // Açılır satırın oku çizilen ilk sütunda: telefonda kartın başlığı, tablette gizlenmeyen ilk sütun.
  const okKolonu = (phone && slotted ? columns.find((c) => slotlar.get(c.key) === 'title') : columns.find((c) => (c.priority ?? 1) === 1)) ?? columns[0]

  const bodyH = Math.max(0, viewH - rowHeight)
  // Baskıda sayfa kipindeki tablo tüm satırlarını akışa basar (ekrandaki pencere değil, listenin tamamı).
  const printAll = (sayfa || fill) && printing
  const ustKayma = sayfa ? (bant?.ust ?? 0) : scrollTop
  // Tur 70 (karar: "Analizler'de dibe inince yukarı çıkılmıyor"): tablo görünür bandın ÜSTÜNE kaydığında `ustKayma`
  // tablonun boyunu aşar → `first` satır sayısını geçip üst dolgu (first × satır) büyüyordu; tablo uzadıkça sayfa daha
  // aşağı kayıyor, dolgu yine büyüyordu (3 satırlık ABC tablosu 38.000 px, sayfa 250.000 px). `first` ≤ satır sayısı,
  // `last` ≥ `first`: dolgular + çizilen satırlar her zaman satır sayısı × yükseklik.
  // Açık satırın paneli pencere hesabına ÖLÇÜLEN boyuyla girer (pencere dışına çıkınca son ölçü kalır); açık satır yoksa hesap sabit yükseklik.
  const acikKonum: readonly AcikKonum[] = satirAyrinti && acikSatirlar.size > 0
    ? sorted.flatMap((r, i) => {
        const k = rowKey(r)
        return acikSatirlar.has(k) ? [{ i, h: panelBoyu.get(k) ?? 0 }] : []
      })
    : []
  const first = printAll ? 0 : Math.min(sorted.length, Math.max(0, satirIndeksi(ustKayma, rowHeight, acikKonum) - overscan))
  const last = printAll ? sorted.length : Math.max(first, Math.min(sorted.length, (acikKonum.length ? satirIndeksi(ustKayma + bodyH, rowHeight, acikKonum) + 1 : Math.ceil((ustKayma + bodyH) / rowHeight)) + overscan))
  const visible = sorted.slice(first, last)
  const activeIdx = Math.min(active, Math.max(0, sorted.length - 1))

  function satirDegistir(k: string) {
    setAcikSatirlar((a) => {
      const yeni = new Set(a)
      if (!yeni.delete(k)) yeni.add(k)
      return yeni
    })
  }
  function setSelection(next: Set<string>) {
    if (onSelectionChange) onSelectionChange(next)
    if (!selected) setOwnSel(next)
  }
  // Tur 86: seçim kipinin "Görünenleri seç"i yalnız bu tablonun çizdiği sayfayı seçer; sunucudaki satırlar seçilmez, adı da bunu söyler
  const tumunuYaz = telefonListe?.setTumunuSec
  const tumunuRef = useRef<() => void>(() => {})
  tumunuRef.current = () => setSelection(new Set(rows.map(rowKey)))
  useLayoutEffect(() => {
    if (!tumunuYaz || !selectable) return
    tumunuYaz(() => tumunuRef.current())
    return () => tumunuYaz(null)
  }, [tumunuYaz, selectable])
  function toggle(k: string) {
    const next = new Set(sel)
    if (next.has(k)) next.delete(k)
    else next.add(k)
    setSelection(next)
  }
  /** i. satırı tekli ekle/çıkar; etkin satır ve aralık başı olur. */
  function toggleAt(i: number) {
    const r = sorted[i]
    if (!r) return
    anchor.current = i
    setActive(i)
    toggle(rowKey(r))
  }
  /** Shift+tık: aralık başından i'ye kadar hepsi seçime EKLENİR (var olan seçim korunur). */
  function selectRange(i: number) {
    const from = anchor.current ?? activeIdx
    const [a, b] = from <= i ? [from, i] : [i, from]
    const next = new Set(sel)
    for (let n = a; n <= b; n++) {
      const r = sorted[n]
      if (r) next.add(rowKey(r))
    }
    setActive(i)
    setSelection(next)
  }
  /** Fare ile seçimden sonra odak tabloya döner: sonraki j/k/x tabloya gider, düğmede yutulmaz (Ş2). */
  function focusGrid() {
    scrollRef.current?.focus({ preventScroll: true })
  }
  function stopPress() {
    if (pressTimer.current !== null) window.clearTimeout(pressTimer.current)
    pressTimer.current = null
  }
  const rowId = (i: number) => `${id}-r${i}`
  const secimHavuzu = tumSatirlar ?? sorted
  const allSelected = secimHavuzu.length > 0 && secimHavuzu.every((r) => sel.has(rowKey(r)))

  function siraYaz(next: SortState) {
    if (onSortChange) onSortChange(next)
    else setOwnSort(next)
  }
  function toggleSort(c: Column<T>) {
    if (!c.sortValue) return
    // Mesaj 37: ilk tık yönü sütunun tür eşlemesinden (metin/kod/durum A→Z, sayı/tutar/tarih büyükten); türsüz sütun eskisi gibi azalan
    const ilk: 'asc' | 'desc' = c.tur && turDavranisi(c.tur).siralama === 'asc' ? 'asc' : 'desc'
    const next: SortState = sort && sort.key === c.key ? { key: c.key, dir: sort.dir === 'asc' ? 'desc' : 'asc' } : { key: c.key, dir: ilk }
    siraYaz(next)
  }
  // Tur 69-A: telefon kartında başlık yok — sıralama çatıdaki menüden, başlıkla AYNI yol (toggleSort / onSortChange).
  // Çatıya yalnız seçenekler + sıra değişince bildirilir (eylemler ref'ten: her çizimde yeni işlev yeniden bildirim açmaz).
  const siraEylem = useRef<{ sec: (key: string) => void; yon: () => void }>({ sec: () => undefined, yon: () => undefined })
  useLayoutEffect(() => {
    siraEylem.current = {
      sec: (key) => {
        const c = tumKolonlar.find((x) => x.key === key)
        if (c) toggleSort(c)
      },
      yon: () => {
        if (sort) siraYaz({ key: sort.key, dir: sort.dir === 'asc' ? 'desc' : 'asc' })
      },
    }
  })
  const siraBildir = useContext(TelefonSiralamaContext)
  const siraImza =
    siraBildir && phone && !matrix
      ? JSON.stringify({ secenekler: tumKolonlar.filter((c) => !!c.sortValue && !!c.header).map((c) => ({ key: c.key, ad: c.header })), sira: sort })
      : ''
  useEffect(() => {
    if (!siraBildir) return
    if (!siraImza) return siraBildir(null)
    const { secenekler, sira } = JSON.parse(siraImza) as Pick<TelefonSiralama, 'secenekler' | 'sira'>
    siraBildir({ secenekler, sira, sec: (k) => siraEylem.current.sec(k), yon: () => siraEylem.current.yon() })
  }, [siraBildir, siraImza])
  useEffect(() => (siraBildir ? () => siraBildir(null) : undefined), [siraBildir])

  function moveTo(i: number) {
    const n = Math.max(0, Math.min(sorted.length - 1, i))
    setActive(n)
    const el = scrollRef.current
    if (!el) return
    if (dar) {
      document.getElementById(rowId(n))?.scrollIntoView?.({ block: 'nearest' })
      return
    }
    if (sayfa) {
      // sayfa kipi: satır görünür banda gelsin diye SAYFA (ya da kaydıran ata) kaydırılır; yapışık başlığın altında kalmaz
      const ata = kaydiranAta(el)
      const b = gorunurBant(el, ata)
      const basH = (el.firstElementChild as HTMLElement | null)?.offsetHeight || rowHeight
      const y = el.getBoundingClientRect().top + basH + satirUstu(n, rowHeight, acikKonum)
      const dy = y < b.ust + basH ? y - (b.ust + basH) : y + rowHeight > b.alt ? y + rowHeight - b.alt : 0
      if (dy) (ata ?? document.scrollingElement ?? document.documentElement).scrollTop += dy // gerçekten kayan ata ya da belge
      return
    }
    const top = satirUstu(n, rowHeight, acikKonum)
    if (top < el.scrollTop) el.scrollTop = top
    else if (top + rowHeight > el.scrollTop + bodyH) el.scrollTop = top + rowHeight - bodyH
  }

  function onKey(e: KeyboardEvent<HTMLDivElement>) {
    // Ctrl/⌘/Alt'lı tuş (Ctrl+K ara, ⌘+C kopyala…) tablo kısayolu DEĞİLDİR (Ş12).
    if (e.ctrlKey || e.metaKey || e.altKey) return
    if (e.target !== e.currentTarget) {
      const t = e.target as HTMLElement
      // yazı alanı kendi tuşlarını işler; hücre içi düğme/bağlantı yalnız Enter/Space'i (kendi eylemi) alır,
      // j/k/x/Home/End yine tablonundur (Ş2 — kutu tıklandıktan sonra x yutuluyordu)
      if (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName)) return
      if (e.key === 'Enter' || e.key === ' ') return
    }
    const row = sorted[activeIdx]
    switch (e.key) {
      case 'j':
      case 'ArrowDown':
        e.preventDefault()
        moveTo(activeIdx + 1)
        break
      case 'k':
      case 'ArrowUp':
        e.preventDefault()
        moveTo(activeIdx - 1)
        break
      case 'Home':
        e.preventDefault()
        moveTo(0)
        break
      case 'End':
        e.preventDefault()
        moveTo(sorted.length - 1)
        break
      case 'ArrowRight':
      case 'ArrowLeft':
        if (row && satirAyrinti && acikSatirlar.has(rowKey(row)) === (e.key === 'ArrowLeft')) {
          e.preventDefault()
          satirDegistir(rowKey(row))
        }
        break
      case 'Enter':
        if (row && satirAyrinti) {
          e.preventDefault()
          satirDegistir(rowKey(row))
        } else if (row && onOpen) {
          e.preventDefault()
          onOpen(row)
        }
        break
      case 'x':
      case ' ':
        if (row && selectable) {
          e.preventDefault()
          toggleAt(activeIdx)
        }
        break
    }
  }

  function kaydir(e: UIEvent<HTMLDivElement>) {
    if (sayfa) return // sayfa kipinde kap yalnız yatay kayar; dikey konum ve "sona yaklaştı" sayfa kaydırmasından
    const el = e.currentTarget
    setScrollTop(el.scrollTop)
    if (onNearEnd && el.scrollTop + el.clientHeight >= el.scrollHeight - rowHeight * 2) onNearEnd()
  }

  if (rows.length === 0) {
    return <div className={fill ? 'dui-table-empty dui-table--fill' : 'dui-table-empty'}>{empty ?? <NoData>kayıt yok</NoData>}</div>
  }

  // K7 dar kip (Mesaj 25): en çok 4 sütun; kimlik 2 satır + gri alt yazı; gizli alanlar satır ayrıntısında. Sanal liste
  // yok — çekmece listeleri 20'şer yüklenir (Toplamlı liste); satır yüksekliği içeriğe göre.
  if (dar) {
    const kimlik = kip.shown.find((c) => c.compact === 'id') ?? kip.shown[0]
    const gizli = [...kip.sub, ...kip.detail]
    // Tur 73 (karar: "sütunlar birbirine giriyor"): her satır ayrı ızgara — `max-content` iz satırın KENDİ içeriğine göre
    // genişliyordu (başlık ile uzun değer farklı genişlik → sütunlar kayıyordu). İzler içerikten bağımsız: kimlik 2 pay,
    // diğerleri 1'er pay → başlık ve tüm satırlar aynı hizada.
    const track = kip.shown.map((c) => (c === kimlik ? 'minmax(0, 2fr)' : 'minmax(0, 1fr)')).join(' ')
    const vars = { ['--dui-tpl-dar' as string]: track }
    return (
      <div
        ref={scrollRef}
        className={['dui-table', 'dui-table--dar', fill ? 'dui-table--fill' : '', sayfa ? 'dui-table--sayfa' : '', className ?? ''].filter(Boolean).join(' ')}
        role="grid"
        aria-label={label}
        aria-rowcount={sorted.length + 1}
        aria-colcount={kip.shown.length}
        aria-activedescendant={sorted.length ? rowId(activeIdx) : undefined}
        tabIndex={0}
        onKeyDown={onKey}
        onScroll={kaydir}
        style={{ ['--dui-table-min' as string]: '0px' }}
      >
        <div className="dui-table__row dui-table__row--head" role="row" aria-rowindex={1} style={vars}>
          {kip.shown.map((c) => {
            const on = sort?.key === c.key
            return (
              <span
                key={c.key}
                role="columnheader"
                aria-sort={on ? (sort?.dir === 'asc' ? 'ascending' : 'descending') : c.sortValue ? 'none' : undefined}
                className={`dui-table__cell${c.align === 'end' ? ' dui-table__cell--end' : ''}`}
              >
                {c.sortValue ? (
                  <button type="button" className={on ? 'dui-table__sort dui-table__sort--on' : 'dui-table__sort'} onClick={() => toggleSort(c)}>
                    {c === kimlik && kip.sub.length > 0 ? [c.header, ...kip.sub.map((x) => x.header)].join(' · ') : c.header}
                    {on && <Icon name={sort?.dir === 'asc' ? 'chevron-up' : 'chevron-down'} size={14} />}
                  </button>
                ) : c === kimlik && kip.sub.length > 0 ? (
                  [c.header, ...kip.sub.map((x) => x.header)].join(' · ')
                ) : (
                  c.header
                )}
              </span>
            )
          })}
        </div>
        {sorted.map((r, i) => {
          const k = rowKey(r)
          const tam = tamSatir?.(r)
          if (tam != null)
            return (
              <TamSatir key={k} id={rowId(i)} index={i} aktif={i === activeIdx} acik={!!onOpen} colspan={kip.shown.length} style={vars} onClick={() => {
                setActive(i)
                onOpen?.(r)
              }}>
                {tam}
              </TamSatir>
            )
          const acik = satirAyrinti ? acikSatirlar.has(k) : acikAyrinti === k
          const ayrintili = gizli.length > 0 || !!satirAyrinti
          const ayrintiAlanlari = (alanlar: readonly Column<T>[]) => (
            <dl>
              {alanlar.map((c) => (
                <div key={c.key} className="dui-table__ayrinti-alan">
                  <dt>{c.header}</dt>
                  <dd className={c.mono ? 'dui-num' : undefined}>{c.cell(r)}</dd>
                </div>
              ))}
            </dl>
          )
          return (
            <Fragment key={k}>
              <div
                id={rowId(i)}
                role="row"
                aria-rowindex={i + 2}
                aria-expanded={ayrintili ? acik : undefined}
                aria-current={seciliSatir != null && k === seciliSatir ? 'true' : undefined}
                className={['dui-table__row', 'dui-table__row--dar', i === activeIdx ? 'dui-table__row--active' : '', onOpen || ayrintili ? 'dui-table__row--open' : '', seciliSatir != null && k === seciliSatir ? 'dui-table__row--sel' : '', acik ? 'dui-table__row--acik' : '']
                  .filter(Boolean)
                  .join(' ')}
                style={vars}
                onClick={() => {
                  setActive(i)
                  if (satirAyrinti) satirDegistir(k)
                  else if (ayrintili) setAcikAyrinti(acik ? null : k)
                  else onOpen?.(r)
                }}
              >
                {kip.shown.map((c) =>
                  c === kimlik ? (
                    <span key={c.key} role="gridcell" className="dui-table__cell dui-table__cell--kimlik">
                      <span className="dui-table__kimlik" title={duzMetin(c, r)}>
                        {c.cell(r)}
                      </span>
                      {kip.sub.length > 0 && (
                        <span className="dui-table__alt">
                          {kip.sub.map((x, j) => (
                            <Fragment key={x.key}>
                              {j > 0 && ' · '}
                              {x.cell(r)}
                            </Fragment>
                          ))}
                        </span>
                      )}
                    </span>
                  ) : (
                    <span key={c.key} role="gridcell" className={`dui-table__cell${c.align === 'end' ? ' dui-table__cell--end' : ''}${c.mono ? ' dui-num' : ''}`}>
                      <TabloSatiri>{c.cell(r)}</TabloSatiri>
                    </span>
                  ),
                )}
              </div>
              {acik && satirAyrinti && (
                <SatirPaneli anahtar={k} genislik={kapGenislik} olc={panelBoyuYaz} onKapat={() => { satirDegistir(k); focusGrid() }}>
                  {gizli.length > 0 && (
                    <section aria-label="Satır ayrıntısı" className="dui-table__ayrinti">
                      {ayrintiAlanlari(gizli)}
                    </section>
                  )}
                  {satirAyrinti(r)}
                </SatirPaneli>
              )}
              {acik && !satirAyrinti && (
                <div role="row" className="dui-table__ayrinti-satir dui-table__acilir">
                  <div role="gridcell" className="dui-table__ayrinti-hucre">
                  <section aria-label="Satır ayrıntısı" className="dui-table__ayrinti">
                    {ayrintiAlanlari([kimlik, ...gizli].filter((c): c is Column<T> => c !== undefined))}
                    {onOpen && (
                      <button type="button" className="dui-btn dui-btn--default" onClick={() => onOpen(r)}>
                        {openLabel}
                      </button>
                    )}
                  </section>
                  </div>
                </div>
              )}
            </Fragment>
          )
        })}
      </div>
    )
  }

  return (
    <div
      ref={scrollRef}
      className={['dui-table', phone && slotted ? 'dui-table--kart' : '', phone && telefonListe && slotted ? 'dui-table--tel2' : '', phone && telefonTekSatir && slotted ? 'dui-table--tel1' : '', phone && telefonTekSatir && rozetUstte && slotted ? 'dui-table--tel1r' : '',fill ? 'dui-table--fill' : '', sayfa ? 'dui-table--sayfa' : '', touchSelect ? 'dui-table--touchsel' : '', selecting ? 'dui-table--selecting' : '', matrix ? 'dui-table--matris' : '', olcu ? 'dui-table--olculu' : '', olcu?.ortala ? 'dui-table--ortala' : '', className ?? '']
        .filter(Boolean)
        .join(' ')}
      role="grid"
      aria-label={label}
      aria-rowcount={sorted.length + 1}
      aria-colcount={columns.length + (selectable ? 1 : 0)}
      aria-multiselectable={selectable || undefined}
      aria-activedescendant={sorted.length ? rowId(activeIdx) : undefined}
      tabIndex={0}
      onKeyDown={onKey}
      onScroll={kaydir}
      style={{ ['--dui-table-min' as string]: `${phone && slotted ? 0 : olcu ? olcu.min : tabletAlti && !phone ? tabletMin : minWidth}px`, ...(kapGenislik ? { ['--dui-table-gorunur' as string]: `${kapGenislik}px` } : {}) }}
    >
      <div
        className="dui-table__bas"
        ref={basRef}
        onScroll={(e) => {
          // Tur 61-E3: odak/scrollIntoView başlık kabını kaydırırsa gövde de aynı yere (başlık ile sütunlar ayrışmasın).
          // Gövdenin atadığı değer başlıkta kırpıldıysa (uçta) geri yazılmaz — gövde kendi ucunda kalır.
          const b = e.currentTarget
          const g = govdeRef.current
          if (!g || g.scrollLeft === b.scrollLeft) return
          if (b.scrollLeft >= b.scrollWidth - b.clientWidth - 1 && g.scrollLeft > b.scrollLeft) return
          g.scrollLeft = b.scrollLeft
        }}
      >
      <div className="dui-table__row dui-table__row--head" role="row" aria-rowindex={1} style={tplVars}>
        {selectable && (
          <span role="columnheader" className={`dui-table__cell${checkPin}`} style={checkPinStyle}>
            <button
              type="button"
              role="checkbox"
              aria-checked={allSelected}
              aria-label="Tümünü seç"
              className="dui-table__check"
              onClick={() => {
                setSelection(allSelected ? new Set() : new Set(secimHavuzu.map(rowKey)))
                focusGrid()
              }}
            >
              <Icon name={allSelected ? 'square-check' : 'square'} />
            </button>
          </span>
        )}
        {columns.map((c, ci) => {
          const on = sort?.key === c.key
          const ek = headerExtra?.(c.key)
          const hc = headerClass?.(c.key)
          const tasinir = !!onSiraDegis && !dar && ci > 0
          const hedefOlur = !!onSiraDegis && !dar
          const birakCls = birak?.key === c.key && tasinan !== null ? (birak.sonra ? ' dui-table__cell--birak-sonra' : ' dui-table__cell--birak-once') : ''
          return (
            <span
              key={c.key}
              role="columnheader"
              aria-sort={on ? (sort?.dir === 'asc' ? 'ascending' : 'descending') : c.sortValue ? 'none' : undefined}
              className={`dui-table__cell${c.align === 'end' ? ' dui-table__cell--end' : ''}${pClass(c)}${pinCls(ci)}${ek ? ' dui-table__cell--ekli' : ''}${hc ? ` ${hc}` : ''}${tasinir ? ' dui-table__cell--tasinir' : ''}${tasinan === c.key ? ' dui-table__cell--tasiniyor' : ''}${birakCls}`}
              style={pinStyle(ci)}
              // tutamağın adı ("X genişliği") başlığın adına karışmasın: başlığın adı yalnız sütun adı (sıralama aria-sort'ta)
              aria-label={onResize ? c.header : undefined}
              draggable={tasinir || undefined}
              data-sutun={onSiraDegis ? c.key : undefined}
              onPointerDownCapture={
                onSiraDegis
                  ? (e) => {
                      // genişlik tutamağından başlayan hareket sütun taşımaz (tutamak kendi sürüklemesini yapar)
                      tutamaktan.current = !!(e.target as HTMLElement).closest?.('.dui-table__resize')
                    }
                  : undefined
              }
              onDragStart={
                tasinir
                  ? (e) => {
                      if (tutamaktan.current) {
                        e.preventDefault()
                        return
                      }
                      e.dataTransfer.effectAllowed = 'move'
                      e.dataTransfer.setData('text/plain', c.key)
                      tasinanRef.current = c.key
                      setTasinan(c.key)
                    }
                  : undefined
              }
              onDragEnd={
                onSiraDegis
                  ? () => {
                      tasinanRef.current = null
                      setTasinan(null)
                      setBirak(null)
                    }
                  : undefined
              }
              onDragOver={
                hedefOlur
                  ? (e) => {
                      if (tasinanRef.current === null || tasinanRef.current === c.key) return
                      e.preventDefault()
                      e.dataTransfer.dropEffect = 'move'
                      const r = e.currentTarget.getBoundingClientRect()
                      // ilk sütun sabit: önüne bırakılmaz
                      const sonra = ci === 0 || e.clientX > r.left + r.width / 2
                      if (birak?.key !== c.key || birak.sonra !== sonra) setBirak({ key: c.key, sonra })
                    }
                  : undefined
              }
              onDrop={
                hedefOlur
                  ? (e) => {
                      const kaynak = tasinanRef.current
                      if (kaynak === null || kaynak === c.key) return
                      e.preventDefault()
                      const r = e.currentTarget.getBoundingClientRect()
                      const sonra = ci === 0 || e.clientX > r.left + r.width / 2
                      tasinanRef.current = null
                      setTasinan(null)
                      setBirak(null)
                      const yeni = siraTasi(tumKolonlar.map((x) => x.key), kaynak, c.key, sonra, true)
                      if (yeni) onSiraDegis?.(yeni)
                    }
                  : undefined
              }
            >
              {ek && c.align === 'end' && ek}
              {/* 2026-11-07: sağa hizalı başlıkta bilgi ikonu metnin solunda — değerle hizalı kalan başlık metnidir */}
              {c.info && c.align === 'end' && (
                <Bilgi label={`${c.header}: tanım`} title={c.header} align="end">
                  {c.info}
                </Bilgi>
              )}
              {c.sortValue ? (
                <button type="button" className={on ? 'dui-table__sort dui-table__sort--on' : 'dui-table__sort'} onClick={() => toggleSort(c)}>
                  {ek ? <BaslikMetni ad={c.header} /> : c.header}
                  {on && <Icon name={sort?.dir === 'asc' ? 'chevron-up' : 'chevron-down'} size={14} />}
                </button>
              ) : ek ? (
                <BaslikMetni ad={c.header} />
              ) : (
                c.header
              )}
              {c.info && c.align !== 'end' && (
                <Bilgi label={`${c.header}: tanım`} title={c.header} align="start">
                  {c.info}
                </Bilgi>
              )}
              {ek && c.align !== 'end' && ek}
              {onResize && <GenislikTutamaci ad={c.header} onResize={(px) => onResize(c.key, px)} />}
            </span>
          )
        })}
      </div>
      </div>
      <div
        className="dui-table__govde"
        ref={govdeRef}
        onScroll={(e) => {
          // gövde yatay kayınca başlık kabı aynı yere (başlık kabı taşanı gizler, kendi kaydırma çubuğu yok)
          if (basRef.current) basRef.current.scrollLeft = e.currentTarget.scrollLeft
          if (yatayRef.current && yatayRef.current.scrollLeft !== e.currentTarget.scrollLeft) yatayRef.current.scrollLeft = e.currentTarget.scrollLeft
        }}
      >
      <div style={{ height: satirUstu(first, rowHeight, acikKonum) }} aria-hidden="true" />
      {visible.map((r, j) => {
        const i = first + j
        const k = rowKey(r)
        const isSel = sel.has(k)
        const tam = tamSatir?.(r)
        if (tam != null)
          return (
            <TamSatir key={k} id={rowId(i)} index={i} aktif={i === activeIdx} acik={!!onOpen} colspan={columns.length + (selectable ? 1 : 0)} style={rowVars} onClick={() => {
              setActive(i)
              onOpen?.(r)
            }}>
              {tam}
            </TamSatir>
          )
        const satirAcik = !!satirAyrinti && acikSatirlar.has(k)
        return (
          <Fragment key={k}>
          <div
            id={rowId(i)}
            role="row"
            aria-rowindex={i + 2}
            aria-selected={selectable ? isSel : undefined}
            aria-expanded={satirAyrinti ? satirAcik : undefined}
            aria-current={seciliSatir != null && k === seciliSatir ? 'true' : undefined}
            className={[
              'dui-table__row',
              i === activeIdx ? 'dui-table__row--active' : '',
              isSel || (seciliSatir != null && k === seciliSatir) ? 'dui-table__row--sel' : '',
              onOpen || satirAyrinti ? 'dui-table__row--open' : '',
              satirAcik ? 'dui-table__row--acik' : '',
            ].join(' ')}
            style={rowVars}
            onMouseDown={(e) => {
              if (selectable && e.shiftKey) e.preventDefault() // Shift+tık metin seçmesin
            }}
            onClick={(e: MouseEvent) => {
              if (longPressed.current) {
                longPressed.current = false // uzun basış zaten seçti
                return
              }
              if (selectable && e.shiftKey) {
                selectRange(i)
                focusGrid()
                return
              }
              if (selectable && (e.ctrlKey || e.metaKey)) {
                toggleAt(i)
                focusGrid()
                return
              }
              // telefonda seçim kipindeyken dokunuş seçer/bırakır (TouchRow deseni, mesaj12 R5)
              if (selecting) {
                toggleAt(i)
                return
              }
              setActive(i)
              if (satirAyrinti) satirDegistir(k)
              else onOpen?.(r)
            }}
            {...(touchSelect
              ? {
                  onPointerDown: () => {
                    longPressed.current = false
                    stopPress()
                    pressTimer.current = window.setTimeout(() => {
                      pressTimer.current = null
                      longPressed.current = true
                      toggleAt(i)
                    }, LONG_PRESS_MS)
                  },
                  onPointerUp: stopPress,
                  onPointerLeave: stopPress,
                  onPointerCancel: stopPress,
                  onContextMenu: (e: MouseEvent) => {
                    e.preventDefault()
                    if (!longPressed.current) {
                      stopPress()
                      longPressed.current = true
                      toggleAt(i)
                    }
                  },
                }
              : {})}
          >
            {selectable && (
              <span role="gridcell" className={`dui-table__cell dui-table__cell--check${checkPin}`} style={checkPinStyle}>
                <button
                  type="button"
                  role="checkbox"
                  aria-checked={isSel}
                  aria-label="Satırı seç"
                  className="dui-table__check"
                  onClick={(e) => {
                    e.stopPropagation()
                    if (e.shiftKey) selectRange(i)
                    else toggleAt(i)
                    if (!phone) focusGrid()
                  }}
                >
                  <Icon name={isSel ? 'square-check' : 'square'} />
                </button>
              </span>
            )}
            {columns.map((c, ci) => (
              <span
                key={c.key}
                role="gridcell"
                className={`dui-table__cell${c.align === 'end' ? ' dui-table__cell--end' : ''}${c.mono ? ' dui-num' : ''}${pClass(c)}${pinCls(ci)}`}
                style={pinStyle(ci)}
              >
                {satirAyrinti && c === okKolonu ? (
                  <span className="dui-table__ok-kap">
                    <button
                      type="button"
                      tabIndex={-1}
                      className="dui-table__ok"
                      aria-label={satirAcik ? 'Satır ayrıntısını kapat' : 'Satır ayrıntısını aç'}
                      aria-expanded={satirAcik}
                      onClick={(e) => {
                        e.stopPropagation()
                        setActive(i)
                        satirDegistir(k)
                      }}
                    >
                      <Icon name="chevron-down" size={16} />
                    </button>
                    <TabloSatiri>{hucreKesmesi(c.tur, c.cell(r))}</TabloSatiri>
                  </span>
                ) : (
                  <TabloSatiri>{hucreKesmesi(c.tur, c.cell(r))}</TabloSatiri>
                )}
              </span>
            ))}
          </div>
          {satirAcik && satirAyrinti && (
            <SatirPaneli anahtar={k} genislik={kapGenislik} olc={panelBoyuYaz} onKapat={() => { satirDegistir(k); focusGrid() }}>
              {satirAyrinti(r)}
            </SatirPaneli>
          )}
          </Fragment>
        )
      })}
      <div style={{ height: satirUstu(sorted.length, rowHeight, acikKonum) - satirUstu(last, rowHeight, acikKonum) }} aria-hidden="true" />
      </div>
      {yatay && (
        <div
          className="dui-table__yatay dui-noprint"
          ref={yatayRef}
          aria-hidden="true"
          onScroll={(e) => {
            const x = e.currentTarget.scrollLeft
            if (govdeRef.current && govdeRef.current.scrollLeft !== x) govdeRef.current.scrollLeft = x
          }}
        >
          <div style={{ width: yatay }} />
        </div>
      )}
      {sayfa && <KaymaGolgeleri />}
    </div>
  )
}

/** Açılır satırın paneli: yatay kaymada görünür alanda kalır, boyunu sanal listeye bildirir, tuşları üst tabloya kaçırmaz. */
function SatirPaneli({ anahtar, genislik, olc, onKapat, children }: { anahtar: string; genislik: number | null; olc: (k: string, h: number) => void; onKapat: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    const yaz = () => olc(anahtar, el.offsetHeight)
    yaz()
    if (typeof ResizeObserver !== 'function') return
    const ro = new ResizeObserver(yaz)
    ro.observe(el)
    return () => ro.disconnect()
  }, [anahtar, olc])
  return (
    <div
      ref={ref}
      role="row"
      className="dui-table__ayrinti-satir dui-table__panel-satir dui-table__acilir"
      data-testid="tablo-satir-paneli"
      onKeyDown={(e) => {
        if (e.ctrlKey || e.metaKey || e.altKey) return
        e.stopPropagation()
        if (e.key === 'Escape') onKapat()
      }}
    >
      <div role="gridcell" className="dui-table__panel" style={genislik ? { width: `min(100%, ${genislik}px)` } : undefined}>
        {children}
      </div>
    </div>
  )
}

/** Tüm genişliğe yayılan satır (grup başlığı): tek hücre, ızgaranın tamamı (`dui-table__cell--tam`); içerik yapışık sol. */
function TamSatir({ id, index, aktif, acik, colspan, style, onClick, children }: { id: string; index: number; aktif: boolean; acik: boolean; colspan: number; style?: CSSProperties; onClick: () => void; children: ReactNode }) {
  return (
    <div
      id={id}
      role="row"
      aria-rowindex={index + 2}
      className={['dui-table__row', 'dui-table__row--tam', aktif ? 'dui-table__row--active' : '', acik ? 'dui-table__row--open' : ''].filter(Boolean).join(' ')}
      style={style}
      onClick={onClick}
      data-testid="tablo-tam-satir"
    >
      <span role="gridcell" aria-colspan={colspan} className="dui-table__cell dui-table__cell--tam">
        <span className="dui-table__tam-ic">{children}</span>
      </span>
    </div>
  )
}

/** Sütun genişliği tutamacı (Mesaj 30 geniş tablo): fareyle sürükle ya da odaklanıp ← → (16 px). En az 60 px. */
function GenislikTutamaci({ ad, onResize }: { ad: string; onResize: (px: number) => void }) {
  const bas = useRef<{ x: number; w: number } | null>(null)
  const genislik = (el: HTMLElement) => el.parentElement?.getBoundingClientRect().width ?? 120
  return (
    <span
      role="separator"
      aria-orientation="vertical"
      aria-label={`${ad} genişliği`}
      tabIndex={0}
      className="dui-table__resize"
      onClick={(e) => e.stopPropagation()}
      onPointerDown={(e) => {
        e.preventDefault()
        e.stopPropagation()
        bas.current = { x: e.clientX, w: genislik(e.currentTarget) }
        e.currentTarget.setPointerCapture?.(e.pointerId)
      }}
      onPointerMove={(e) => {
        if (!bas.current) return
        onResize(Math.max(60, Math.round(bas.current.w + e.clientX - bas.current.x)))
      }}
      onPointerUp={() => {
        bas.current = null
      }}
      onKeyDown={(e) => {
        if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return
        e.preventDefault()
        e.stopPropagation()
        onResize(Math.max(60, Math.round(genislik(e.currentTarget) + (e.key === 'ArrowRight' ? 16 : -16))))
      }}
    />
  )
}

/** Huni eki olan başlıkta ad daralır (üç nokta), huni ve bilgi işareti hücrenin İÇİNDE kalır (hücre taşanı keser). */
function BaslikMetni({ ad }: { ad: string }) {
  return (
    <span className="dui-table__baslik-metin" title={ad}>
      {ad}
    </span>
  )
}
