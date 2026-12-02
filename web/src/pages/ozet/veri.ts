/**
 * Özet ekranının API cevaplarını çalışma anında süzer (şemada gövde tipleri yok).
 * Kural (kırmızı çizgi 1): sunucunun "veri yokken 0" döndüğü yerler burada null'a çevrilir;
 * bilinmeyen alan 0 sayılmaz.
 */
import { fmtDec, fmtInt, isNum } from '../../ui'

type Obj = Record<string, unknown>
const obj = (v: unknown): Obj | null => (v && typeof v === 'object' && !Array.isArray(v) ? (v as Obj) : null)
const num = (v: unknown): number | null => (isNum(v) ? v : null)
const str = (v: unknown): string | null => (typeof v === 'string' && v !== '' ? v : null)
const bool = (v: unknown): boolean | null => (typeof v === 'boolean' ? v : null)

// ── KPI ─────────────────────────────────────────────────────────────────────

/** Kur yok (hariç) tutar — para birimi başına (sunucu: metrikler.kur_yok_tutar). */
export interface KurYokTutar {
  paraBirimi: string
  tutar: number | null
  kalem: number
}

export function parseKurYokTutar(raw: unknown): KurYokTutar[] {
  if (!Array.isArray(raw)) return []
  const out: KurYokTutar[] = []
  for (const x of raw) {
    const o = obj(x)
    const pb = o ? str(o.para_birimi) : null
    if (!o || !pb) continue
    out.push({ paraBirimi: pb, tutar: num(o.tutar), kalem: num(o.kalem) ?? 0 })
  }
  return out
}

type HarcamaDayanagi = KpiBasis['spend']

/** Dövizli kalemlerden kalemin kendi kuruyla çevrilen sayısı (döviz − kur yok). */
export function cevrilenDoviz(sp: HarcamaDayanagi): number | null {
  if (sp.nonTry === null) return null
  return Math.max(0, sp.nonTry - (sp.missingRate ?? 0))
}

/** "N kalem kalemin kendi kuruyla TRY’ye çevrildi." (T27A: sunucu kalemin KENDİ kurunu kullanır, sipariş kurunu değil) */
export function dovizCevrildiMetni(sp: HarcamaDayanagi): string {
  const n = cevrilenDoviz(sp) ?? 0
  return n > 0 ? `${fmtInt(n)} kalem kalemin kendi kuruyla TL’ye çevrildi.` : 'Hiçbir dövizli kalem TL’ye çevrilemedi.'
}

/** "M kalemde kur yok ya da geçersiz — toplama GİRMEDİ: 2.061,22 USD." (kur bilinmediği için TL karşılığı yazılmaz) */
export function kurYokNotu(sp: HarcamaDayanagi): string {
  const m = sp.missingRate ?? 0
  if (m <= 0) return ''
  const t = kurYokMetni(sp.kurYokTutar)
  // T30A: 1'in altındaki (ters/şüpheli) döviz kuru da bu dayanakta (sunucu metrikler.kur_gecerli_sql: kur > 1,0)
  return `${fmtInt(m)} kalemde kur yok ya da geçersiz/şüpheli (boş ya da ≤1,0) — toplama girmedi${t ? `: ${t}` : ''}.`
}

/** Harcama "nasıl hesaplandı" notları — Özet, mobil ve tablet AYNI metni kullanır. */
export function harcamaNotlari(sp: HarcamaDayanagi): { count: number | null; text: string }[] {
  const t = kurYokMetni(sp.kurYokTutar)
  return [
    { count: sp.missingAmount, text: 'kalemde tutar yok, hesaba girmedi (0 sayılmadı)' },
    { count: cevrilenDoviz(sp), text: 'dövizli kalem kalemin kendi kuruyla TL’ye çevrildi' },
    { count: sp.missingRate, text: `dövizli kalemde kur yok ya da geçersiz/şüpheli — toplama GİRMEDİ${t ? ` (hariç: ${t}; TL karşılığı bilinmiyor)` : ''}` },
  ].filter((n) => (n.count ?? 0) > 0)
}

/** "2.061,22 USD · 5,00 EUR" — hariç kalan tutar, kendi para biriminde; TL karşılığı YAZILMAZ (kur bilinmiyor). */
export function kurYokMetni(xs: KurYokTutar[]): string {
  return xs.map((x) => `${x.tutar === null ? 'tutar yok' : fmtDec(x.tutar, 2) ?? '—'} ${x.paraBirimi}`).join(' · ')
}

export interface KpiBasis {
  orderCount: number | null
  itemCount: number | null
  dateMin: string | null
  dateMax: string | null
  /** Tur 35-B: tutarsizTarih = stok girişi onaydan önce (negatif süre) — süreye girmez, ayrı sayılır */
  /** Tur 47: başlangıç = onay (yoksa sipariş tarihi) — onayYok: sipariş tarihi kullanılan · terminOnce: termin onaydan
   *  önce · baslangicYok: onay da sipariş tarihi de yok (stok girişi dolu, süreye girmedi) */
  lead: { n: number | null; missingStockDate: number | null; tutarsizTarih: number | null; onayYok: number | null; terminOnce: number | null; baslangicYok: number | null }
  otif: { n: number | null; missingStatus: number | null }
  spend: {
    n: number | null
    missingAmount: number | null
    nonTry: number | null
    missingRate: number | null
    /** T27A: kur yok yüzünden toplama GİRMEYEN tutar, KENDİ para biriminde (TL karşılığı verilmez) */
    kurYokTutar: KurYokTutar[]
    noData: boolean | null
  }
}

export interface Kpis {
  orderCount: number | null
  supplierCount: number | null
  /** null = veri yok (sunucunun "sessiz sıfır"ı dahil) */
  spend: number | null
  otif: number | null
  leadTime: number | null
  basis: KpiBasis | null
  /** Tur 94-E: grup içi alım TL (Ayarlar › Grup VKN); ölçülemiyorsa yok · `altSinir` = bazı kalemde VKN/kur yok, tutar en az */
  grupIci?: { deger: number; altSinir: boolean } | null
}

export function parseKpis(raw: unknown): Kpis {
  const o = obj(raw) ?? {}
  const b = obj(o.basis)
  let basis: KpiBasis | null = null
  if (b) {
    const lt = obj(b.avg_lead_time) ?? {}
    const ot = obj(b.otif_pct) ?? {}
    const sp = obj(b.total_spend) ?? {}
    const dr = obj(b.date_range) ?? {}
    basis = {
      orderCount: num(b.order_count),
      itemCount: num(b.item_count),
      dateMin: str(dr.min),
      dateMax: str(dr.max),
      lead: {
        n: num(lt.n),
        missingStockDate: num(lt.missing_stock_date),
        tutarsizTarih: num(lt.excluded_negative),
        onayYok: num(lt.onay_yok_kalem),
        terminOnce: num(lt.termin_onaydan_once_kalem),
        baslangicYok: num(lt.missing_start_date),
      },
      otif: { n: num(ot.n), missingStatus: num(ot.missing_delivery_status) },
      spend: {
        n: num(sp.n),
        missingAmount: num(sp.missing_amount),
        nonTry: num(sp.non_try_items),
        missingRate: num(sp.missing_rate),
        kurYokTutar: parseKurYokTutar(sp.kur_yok_tutar),
        noData: bool(sp.zero_because_no_data),
      },
    }
  }
  let spend = num(o.total_spend)
  // Sunucu tutar yokken 0 döndürür; dayanak "veri yok" diyorsa ya da tutarlı kalem 0 ise → null.
  if (basis && (basis.spend.noData === true || basis.spend.n === 0)) spend = null
  let otif = num(o.otif_pct)
  // Teslim durumu hiç dolu değilse OTIF hesaplanamaz (paydada yalnız boş durumlar var).
  if (basis && basis.otif.n !== null && basis.otif.missingStatus !== null && basis.otif.n > 0 && basis.otif.missingStatus >= basis.otif.n) {
    otif = null
  }
  const orderCount = num(o.order_count)
  const gi = obj(o.grup_ici)
  return {
    orderCount,
    supplierCount: num(o.supplier_count),
    spend,
    otif,
    leadTime: num(o.avg_lead_time),
    basis,
    grupIci: gi && num(gi.deger) !== null ? { deger: num(gi.deger) as number, altSinir: gi.durum === 'uyarili' } : null,
  }
}

// ── Aylık seri ──────────────────────────────────────────────────────────────

export interface MonthPoint {
  month: string // YYYY-MM
  spend: number | null
  orders: number | null
}
export interface TrendBasis {
  excludedMissingApproval: number | null
  missingAmount: number | null
}

export function parseTrend(raw: unknown): MonthPoint[] {
  if (!Array.isArray(raw)) return []
  const out: MonthPoint[] = []
  for (const r of raw) {
    const o = obj(r)
    const m = o ? str(o.month) : null
    if (!o || !m || !/^\d{4}-\d{2}$/.test(m)) continue
    out.push({ month: m, spend: num(o.total_spend), orders: num(o.order_count) })
  }
  return out.sort((a, b) => a.month.localeCompare(b.month))
}

// T24A: dışarıda kalan = dönem tarihi boş (onay ve sipariş tarihi ikisi de yok); eski sunucu yanıtı eski anahtar
export function parseTrendBasis(raw: unknown): TrendBasis | null {
  const b = obj(raw)
  if (!b) return null
  return { excludedMissingApproval: num(b.excluded_missing_donem_tarihi ?? b.excluded_missing_approval_date), missingAmount: num(b.missing_amount) }
}

// ── Akış (sankey) ───────────────────────────────────────────────────────────

export interface FlowRow {
  company: string
  category: string
  supplier: string | null
  value: number
  /** Tur 77: bağ değerinin tesis kırılımı (`tesis_kirilimi`; `value` toplanır); kapı kapalıyken yok */
  tesisKirilimi?: Record<string, unknown>[]
}
export interface FlowBasis {
  itemCount: number | null
  uncategorizedItems: number | null
  spendInLinks: number | null
  excludedNonpositiveGroups: number | null
  itemsNoSupplier: number | null
}

/** Sunucunun kova adı (ilk N dışı ve kategorisiz). Ekranda anlamı yazılarak gösterilir. */
export const BUCKET = 'Diğer'

export function parseFlows(raw: unknown): FlowRow[] {
  if (!Array.isArray(raw)) return []
  const out: FlowRow[] = []
  for (const r of raw) {
    const o = obj(r)
    if (!o) continue
    const v = num(o.value)
    if (v === null || v <= 0) continue
    const kirilim = Array.isArray(o.tesis_kirilimi) ? o.tesis_kirilimi.map(obj).filter((k): k is Record<string, unknown> => k !== null) : []
    out.push({ company: str(o.company) ?? 'Belirsiz', category: str(o.category) ?? BUCKET, supplier: str(o.supplier), value: v, ...(kirilim.length ? { tesisKirilimi: kirilim } : {}) })
  }
  return out
}

export function parseFlowBasis(raw: unknown): FlowBasis | null {
  const b = obj(raw)
  if (!b) return null
  return {
    itemCount: num(b.item_count),
    uncategorizedItems: num(b.uncategorized_items),
    spendInLinks: num(b.spend_in_links),
    excludedNonpositiveGroups: num(b.excluded_nonpositive_spend_groups),
    itemsNoSupplier: num(b.items_no_supplier),
  }
}

/** Ürün kategorisi verisi var mı? Dayanak varsa ondan (kategorisiz kalem < tüm kalem), yoksa bağlardan. */
export function hasCategoryData(rows: FlowRow[], basis: FlowBasis | null): boolean {
  if (basis && basis.itemCount !== null && basis.uncategorizedItems !== null) {
    return basis.itemCount > 0 && basis.uncategorizedItems < basis.itemCount
  }
  return rows.some((r) => r.category !== BUCKET)
}

// ── Risk ────────────────────────────────────────────────────────────────────

export interface SingleSource {
  productId: number | null
  product: string | null
  spend: number | null
}
export interface LateInvoice {
  supplierId: number | null
  supplier: string | null
  count: number | null
  amount: number | null
}
export interface OldOrder {
  orderId: number | null
  orderNo: string | null
  supplier: string | null
  ageDays: number | null
  amount: number | null
}
/** Gecikmiş siparişlerin tedarikçi başına TAM küme sayacı (sunucu `basis.old_pending_orders.suppliers`) */
export interface OldSupplier {
  supplier: string | null
  orders: number | null
  oldestAge: number | null
}
export interface Risk {
  singleSource: SingleSource[]
  lateInvoice: LateInvoice[]
  oldOrders: OldOrder[]
  basis: {
    ss: { groups: number | null; returned: number | null; unknownProductItems: number | null } | null
    li: { supplierGroups: number | null; itemCount: number | null; returned: number | null; missingInvoiceStatus: number | null } | null
    /** oldestAge: TAM kümenin en eski siparişi (gün) — liste TRY'ye göre sıralı (X3), ilk satır en eski DEĞİL */
    old: { orderCount: number | null; returned: number | null; nullDeliveryStatus: number | null; filterApplied: boolean | null; thresholdDays: number | null; oldestAge: number | null; suppliers: OldSupplier[] } | null
  }
  /** Tur 4 M1: tam tutarlar (sayfalı listeden bağımsız); yoksa null → liste toplamı "en az" */
  totals: { ss: number | null; li: number | null; old: number | null }
}

const posId = (v: unknown): number | null => (typeof v === 'number' && Number.isInteger(v) && v > 0 ? v : null)

export function parseRisk(raw: unknown): Risk {
  const o = obj(raw) ?? {}
  const arr = (v: unknown) => (Array.isArray(v) ? v.map(obj).filter((x): x is Obj => x !== null) : [])
  const b = obj(o.basis) ?? {}
  const ss = obj(b.single_source_products)
  const li = obj(b.late_invoice_suppliers)
  const old = obj(b.old_pending_orders)
  return {
    singleSource: arr(o.single_source_products).map((r) => ({ productId: posId(r.product_id), product: str(r.product_name), spend: num(r.total_spend) })),
    lateInvoice: arr(o.late_invoice_suppliers).map((r) => ({ supplierId: posId(r.supplier_id), supplier: str(r.supplier_name), count: num(r.count), amount: num(r.total_amount) })),
    oldOrders: arr(o.old_pending_orders).map((r) => ({
      orderId: posId(r.order_id),
      orderNo: r.order_no === null || r.order_no === undefined ? null : String(r.order_no),
      supplier: str(r.supplier_name),
      ageDays: num(r.age_days),
      amount: num(r.total_spend),
    })),
    basis: {
      ss: ss ? { groups: num(obj(obj(o.totals)?.single_source_products)?.count ?? ss.single_source_groups), returned: num(ss.returned), unknownProductItems: num(ss.unknown_product_items) } : null,
      li: li
        ? { supplierGroups: num(obj(obj(o.totals)?.late_invoice_suppliers)?.count ?? li.supplier_groups), itemCount: num(li.item_count), returned: num(li.returned), missingInvoiceStatus: num(li.delivered_missing_invoice_status) }
        : null,
      old: old
        ? { orderCount: num(old.order_count), returned: num(old.returned), nullDeliveryStatus: num(old.excluded_null_delivery_status), filterApplied: bool(old.filter_applied), thresholdDays: num(old.threshold_days), oldestAge: num(old.oldest_age_days),
            suppliers: arr(old.suppliers).map((r) => ({ supplier: str(r.supplier_name), orders: num(r.order_count), oldestAge: num(r.oldest_age_days) })),
          }
        : null,
    },
    totals: {
      ss: num(obj(obj(o.totals)?.single_source_products)?.amount),
      li: num(obj(obj(o.totals)?.late_invoice_suppliers)?.amount),
      old: num(obj(obj(o.totals)?.old_pending_orders)?.amount),
    },
  }
}

/** Liste toplamı: tek bir değer bile yoksa null (kısmi toplam "tam" gibi gösterilmez). */
export function sumKnown(vals: (number | null)[]): number | null {
  if (vals.length === 0) return 0
  if (vals.some((v) => v === null)) return null
  return (vals as number[]).reduce((a, b) => a + b, 0)
}

// ── Firmalar ────────────────────────────────────────────────────────────────

export interface CompanyBasis {
  companyCount: number | null
  withoutItems: number | null
}
export function parseCompanyBasis(raw: unknown): CompanyBasis | null {
  const b = obj(raw)
  if (!b) return null
  return { companyCount: num(b.company_count), withoutItems: num(b.companies_without_items) }
}
