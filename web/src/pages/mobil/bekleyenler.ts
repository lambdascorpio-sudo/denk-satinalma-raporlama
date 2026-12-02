/**
 * "Sizi bekleyenler" (mobil-ozet, mobil-risk-ve-paylas): risk türleri TEK listede, ama birimleri
 * ayrı ve TOPLANMAZ (tek kaynak = maruz kalan harcama; gecikmiş/faturasız = açık tutar; onay kaydı boş = sipariş tutarı).
 * Kaynak: /api/analytics/risk (masaüstü Risk ekranıyla aynı uç); dördüncü tür "onay kaydı boş" /api/analytics/uyum
 * `onaysiz` (masaüstü Risk "Onay kaydı boş" sekmesiyle aynı küme — sayaç tanımı `riskIslemSayilari`). Beşinci tür
 * "gecikmiş açık kalem" (T15D, Mesaj 14 KAPI 1) risk ucunun `gecikmis_kalem_items` satırlarından. Satırlar kimlik taşır
 * (order_id / supplier_id / product_id / kalem id); paylaşılan bağlantıya YALNIZ `tur:kimlik` girer, ad girmez (KAPI B4).
 * B4 geriye uyumlu genişledi: eski dört anahtar biçimi aynen çözülür, yeni biçim `kalem:<kalem id>`.
 */
import { fmtDate, fmtInt, isNum, type IconName } from '../../ui'
import { teslimMetni } from '../satinalma/gecikmisKalem'

export type BekleyenTur = 'gecikmis' | 'kalem' | 'fatura' | 'onay' | 'tekkaynak'

export interface Bekleyen {
  /** URL anahtarı `tur:kimlik`; kimliği olmayan satır bağlantıyla açılmaz (null) */
  anahtar: string | null
  /** liste anahtarı (React) */
  sira: string
  tur: BekleyenTur
  kimlik: number | null
  /** başlık = ad · durum (Tur 94-E: telefonda ad ilk satırda, durum ikinci satırın başında — satır sarmaz) */
  baslik: string
  ad: string
  durum: string | null
  alt: string | null
  ek: string | null
  tutar: number | null
  birim: 'açık tutar' | 'maruz kalan' | 'sipariş tutarı'
}

export const TUR_ADI: Record<BekleyenTur, string> = {
  gecikmis: 'gecikmiş sipariş',
  kalem: 'gecikmiş açık kalem',
  fatura: 'faturası gelmemiş (tümü)',
  onay: 'onay kaydı boş',
  tekkaynak: 'tek kaynak',
}

/** Tür simgesi (liste satırı ve tam ekran sayfa aynı). */
export const TUR_IKON: Record<BekleyenTur, IconName> = {
  gecikmis: 'clock',
  kalem: 'calendar',
  fatura: 'file-x',
  onay: 'clipboard-list',
  tekkaynak: 'octagon-alert',
}

const ANAHTAR_RE = /^(gecikmis|kalem|fatura|onay|tekkaynak):([1-9]\d{0,9})$/

export function anahtarKur(tur: BekleyenTur, kimlik: number | null): string | null {
  return kimlik !== null && Number.isInteger(kimlik) && kimlik > 0 ? `${tur}:${kimlik}` : null
}

/** Yalnız `tur:kimlik` biçimi geçerli; adlı eski biçim ve her başka değer null (desteklenmez). */
export function anahtarCoz(raw: string | null): { tur: BekleyenTur; kimlik: number } | null {
  const m = raw ? ANAHTAR_RE.exec(raw) : null
  if (!m) return null
  return { tur: m[1] as BekleyenTur, kimlik: Number(m[2]) }
}

type Obj = Record<string, unknown>
const satirlar = (v: unknown): Obj[] =>
  Array.isArray(v) ? v.filter((x): x is Obj => !!x && typeof x === 'object' && !Array.isArray(x)) : []
const str = (v: unknown) => (typeof v === 'string' && v !== '' ? v : v === null || v === undefined ? null : String(v))
const num = (v: unknown) => (isNum(v) ? v : null)
const adDurum = (ad: string, durum: string | null) => ({ baslik: durum ? `${ad} · ${durum}` : ad, ad, durum })
const id = (v: unknown) => (isNum(v) && Number.isInteger(v) && v > 0 ? v : null)

/**
 * Sıra: gecikmiş (TL etkisi en büyük üstte, API sırası — X3) → gecikmiş açık kalem (gecikmeye göre, API sırası; termin
 * yoksa uç satır vermez — tür kilitli, sayaca da girmez) → faturası gelmemiş (tümü; /risk kümesi, eşiksiz) →
 * onay kaydı boş (uyum ucu, TL'ye göre azalan) → tek kaynak. `uyumRaw` verilmezse onay türü listede yok.
 * `onaySiniri`: onay türünden en çok kaç satır (risk ucunun sayfa boyuyla aynı "her türün ilk N kaydı"); null = hepsi.
 */
export function bekleyenler(raw: unknown, uyumRaw?: unknown, onaySiniri: number | null = null): Bekleyen[] {
  const o = raw && typeof raw === 'object' ? (raw as Obj) : {}
  const out: Bekleyen[] = []
  satirlar(o.old_pending_orders).forEach((r, i) => {
    const k = id(r.order_id)
    const no = str(r.order_no)
    const yas = num(r.age_days)
    out.push({
      anahtar: anahtarKur('gecikmis', k),
      sira: `g${i}`,
      tur: 'gecikmis',
      kimlik: k,
      ...adDurum(`Sipariş ${no ?? '—'}`, yas !== null ? `${fmtInt(yas)} gündür teslim yok` : null),
      alt: str(r.supplier_name),
      ek: typeof r.approval_date === 'string' ? `onay ${fmtDate(r.approval_date) ?? r.approval_date.slice(0, 10)}` : null,
      tutar: num(r.total_spend),
      birim: 'açık tutar',
    })
  })
  satirlar(o.gecikmis_kalem_items).forEach((r, i) => {
    const k = id(r.item_id)
    const gun = num(r.gecikme_gun)
    const termin = typeof r.promised_date === 'string' ? (fmtDate(r.promised_date) ?? r.promised_date.slice(0, 10)) : null
    out.push({
      anahtar: anahtarKur('kalem', k),
      sira: `k${i}`,
      tur: 'kalem',
      kimlik: k,
      ...adDurum(str(r.supplier_name) ?? 'Adı olmayan tedarikçi', gun !== null ? `${fmtInt(gun)} gün gecikti` : null),
      // tasarım (m14-mobil-390): kalem adı · teslim durumu (kısmide alınan / sipariş miktarı)
      alt: `${str(r.product_name) ?? 'Adı olmayan kalem'} · ${teslimMetni({ teslim: str(r.delivery_status), miktar: num(r.quantity), alinan: num(r.received_qty) })}`,
      ek: termin ? `termin ${termin}` : null,
      tutar: num(r.acik_tutar_try),
      birim: 'açık tutar',
    })
  })
  satirlar(o.late_invoice_suppliers).forEach((r, i) => {
    const k = id(r.supplier_id)
    const c = num(r.count)
    out.push({
      anahtar: anahtarKur('fatura', k),
      sira: `f${i}`,
      tur: 'fatura',
      kimlik: k,
      ...adDurum(str(r.supplier_name) ?? 'Adı olmayan tedarikçi', 'faturası gelmemiş (tümü)'),
      alt: c !== null ? `${fmtInt(c)} kalem` : null,
      ek: null,
      tutar: num(r.total_amount),
      birim: 'açık tutar',
    })
  })
  const onaysiz = uyumRaw && typeof uyumRaw === 'object' ? (uyumRaw as Obj).onaysiz : null
  const onayRows = satirlar(onaysiz && typeof onaysiz === 'object' ? (onaysiz as Obj).rows : null)
  const onayListe = onaySiniri !== null ? onayRows.slice(0, onaySiniri) : onayRows
  onayListe.forEach((r, i) => {
    const k = id(r.order_id)
    const no = str(r.order_no)
    out.push({
      anahtar: anahtarKur('onay', k),
      sira: `o${i}`,
      tur: 'onay',
      kimlik: k,
      ...adDurum(`Sipariş ${no ?? '—'}`, 'onay kaydı boş'),
      alt: str(r.supplier_name),
      ek: str(r.company_name),
      tutar: num(r.tutar_try),
      birim: 'sipariş tutarı',
    })
  })
  satirlar(o.single_source_products).forEach((r, i) => {
    const k = id(r.product_id)
    out.push({
      anahtar: anahtarKur('tekkaynak', k),
      sira: `t${i}`,
      tur: 'tekkaynak',
      kimlik: k,
      ...adDurum(str(r.product_name) ?? 'Adı olmayan ürün', 'tek kaynak'),
      alt: 'alternatif tedarikçi yok',
      ek: null,
      tutar: num(r.total_spend),
      birim: 'maruz kalan',
    })
  })
  return out
}

/** Sunucunun sayfa boyu (her tür için ilk N satır); yoksa null. */
export function sayfaBoyu(raw: unknown): number | null {
  const p = raw && typeof raw === 'object' ? (raw as Obj).paging : null
  return p && typeof p === 'object' ? num((p as Obj).limit) : null
}

/** "Onay kaydı boş" türünün tanımı (uyum ucu `onaysiz.basis.text`); yoksa null (ekran tanım uydurmaz). */
export function onayTanimi(uyumRaw: unknown): string | null {
  const on = uyumRaw && typeof uyumRaw === 'object' ? (uyumRaw as Obj).onaysiz : null
  const b = on && typeof on === 'object' ? (on as Obj).basis : null
  return b && typeof b === 'object' ? str((b as Obj).text) : null
}

