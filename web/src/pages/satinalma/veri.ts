/**
 * Siparişler · Tedarikçiler · Risk ekranlarının veri kuralları (satınalma alanı — Denk UI'ye girmez).
 * KURAL: API'de olmayan değer uydurulmaz; boş/eksik → null ("veri yok"), 0 DEĞİL.
 * Durum kuralları API'nin risk ucuyla AYNIDIR (app/routers/analytics.py risk_analysis):
 *  - gecikmiş: en az bir kalemin teslim durumu 'OK' değil ve onaydan veri tarihine göre eşikten (API threshold_days) fazla geçmiş
 *  - faturası gelmemiş: teslim 'OK', fatura 'Hiç'
 */
import { daysBetween, fmtSayi, isNum, todayIso } from '../../ui'

export const GECIKME_ESIGI_GUN = 90

export function str(v: unknown): string | null {
  return typeof v === 'string' && v.trim() !== '' ? v : null
}
export function num(v: unknown): number | null {
  return isNum(v) ? v : null
}
function obj(v: unknown): Record<string, unknown> | null {
  return v && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null
}
function arr(v: unknown): Record<string, unknown>[] {
  return Array.isArray(v) ? v.map(obj).filter((x): x is Record<string, unknown> => x !== null) : []
}
function posInt(v: unknown): number | null {
  return typeof v === 'number' && Number.isInteger(v) && v > 0 ? v : null
}

/** T12D: çok değerli kısa liste — en çok 3 değer, fazlası "+N" (ör. talep no'ları "T-1, T-2, T-3 +4"). Boş → null. */
export function ilkUcArtiN(xs: string[]): string | null {
  if (xs.length === 0) return null
  return xs.length <= 3 ? xs.join(', ') : `${xs.slice(0, 3).join(', ')} +${xs.length - 3}`
}

/** "OK,Hiç" → ['OK','Hiç'] (API GROUP_CONCAT DISTINCT). Boş → []. */
export function statusSet(v: unknown): string[] {
  const s = str(v)
  return s ? s.split(',').map((x) => x.trim()).filter(Boolean) : []
}

/** Durum kümesinin kısa okunuşu: tam / kısmi / yok / veri yok. */
export function setLabel(set: string[]): 'tam' | 'kısmi' | 'yok' | null {
  if (set.length === 0) return null
  if (set.every((x) => x === 'OK')) return 'tam'
  if (set.some((x) => x === 'OK' || x === 'Kısmen' || x === 'Fazla')) return 'kısmi'
  return 'yok'
}

// ── Sipariş listesi ─────────────────────────────────────────────────────────

export interface OrderRow {
  id: number
  orderNo: string
  supplierId: number | null
  supplier: string | null
  supplierVkn: string | null
  company: string | null
  companyCode: string | null
  date: string | null
  amount: number | null
  currency: string | null
  itemCount: number | null
  delivery: string[]
  invoice: string[]
  orderType: string | null
  /** Tur 18E3: talep tarihi / talep eden — sunucunun TÜRETİLMİŞ değeri (T17J: dosya değeri > talep dökümü); yoksa null */
  requestDate: string | null
  requestor: string | null
  /** Tur 47 I: açık kalem sayısı (sunucu `acik_items` = metrikler.ACIK_KALEM tek tanımı); eski yanıtta yok → null */
  openItems: number | null
  /** Tur 77: sunucunun hazır tesis etiketi (`tesisMetni`): alan yoksa undefined, atanmamışta null, karışıkta "Karışık" */
  tesis?: unknown
  /** Tur 77: kaydın bir kısmı yetki dışında (yalnız bit) */
  kismi?: unknown
}

export function parseOrderRow(r: Record<string, unknown>): OrderRow | null {
  const id = posInt(r.id)
  if (id === null) return null
  return {
    id,
    orderNo: str(r.order_no) ?? `#${id}`,
    supplierId: posInt(r.supplier_id),
    supplier: str(r.supplier_name),
    supplierVkn: str(r.supplier_vkn),
    company: str(r.company_name),
    companyCode: str(r.company_code),
    // T24A: liste tarihi = dönem tarihi (sipariş tarihi, yoksa onay tarihi); eski sunucu yanıtında onay tarihi
    date: str(r.donem_tarihi) ?? str(r.approval_date),
    amount: num(r.total_excl_tax),
    currency: str(r.currency),
    itemCount: num(r.item_count),
    delivery: statusSet(r.delivery_statuses),
    invoice: statusSet(r.invoice_statuses),
    orderType: str(r.order_type),
    requestDate: str(r.request_date),
    requestor: str(r.requestor),
    openItems: num(r.acik_items),
    tesis: r.tesis,
    kismi: r.kismi,
  }
}

/** Sunucu sipariş süzgecinin dayanağı (Tur 4 M1 `basis.suzgecler.<ad>`): tanım + veri tarihi + eşik. */
export interface OrderFilterDef {
  tanim: string | null
  referenceDate: string | null
  thresholdDays: number | null
}

export interface OrderPage {
  total: number | null
  rows: OrderRow[]
  filters: Record<string, OrderFilterDef>
}
export function parseOrderPage(d: unknown): OrderPage {
  const o = obj(d)
  const sz = obj(obj(o?.basis)?.suzgecler) ?? {}
  const filters: Record<string, OrderFilterDef> = {}
  for (const [k, v] of Object.entries(sz)) {
    const f = obj(v)
    if (f) filters[k] = { tanim: str(f.tanim), referenceDate: str(f.reference_date), thresholdDays: num(f.threshold_days) }
  }
  return {
    total: num(o?.total),
    rows: arr(o?.data)
      .map(parseOrderRow)
      .filter((x): x is OrderRow => x !== null),
    filters,
  }
}

export type OrderState =
  | { kind: 'gecikmis'; days: number }
  | { kind: 'faturasiz' }
  | { kind: 'teslim-bekliyor'; days: number | null }
  | { kind: 'normal' }
  | { kind: 'veri-yok' }

/**
 * Sipariş satırının durumu — kural API'nin gecikmiş süzgeciyle aynı küme (Tur 47 I): sunucu açık kalem sayısı
 * (`acik_items` = metrikler.ACIK_KALEM: stok girişi boş ya da teslim 'Kısmen', iptal/kapandı hariç) > 0 ise teslim
 * bekler. Sayı yoksa (eski yanıt) eski kural: teslim durumu 'OK'/'Fazla' olmayan kalem. Gün, verilirse API veri
 * tarihine (`reference_date`) göre; eşik API `threshold_days`.
 */
export function orderState(
  r: Pick<OrderRow, 'delivery' | 'invoice' | 'date'> & { openItems?: number | null },
  today = todayIso(),
  threshold = GECIKME_ESIGI_GUN,
): OrderState {
  const sayi = r.openItems ?? null
  if (sayi === null && r.delivery.length === 0) return { kind: 'veri-yok' }
  const age = daysBetween(r.date, today)
  const pendingDelivery = sayi !== null ? sayi > 0 : r.delivery.some((x) => x !== 'OK' && x !== 'Fazla')
  if (pendingDelivery) {
    if (age !== null && age > threshold) return { kind: 'gecikmis', days: age }
    return { kind: 'teslim-bekliyor', days: age }
  }
  if (r.invoice.includes('Hiç')) return { kind: 'faturasiz' }
  if (r.invoice.length === 0) return { kind: 'veri-yok' }
  return { kind: 'normal' }
}

/** Seçili satırların tutarı PARA BİRİMİ BAŞINA (farklı birimler toplanmaz). */
export function sumByCurrency(rows: readonly Pick<OrderRow, 'amount' | 'currency'>[]): { currency: string; total: number; missing: number }[] {
  const m = new Map<string, { total: number; missing: number }>()
  for (const r of rows) {
    const c = r.currency ?? 'birim yok'
    const e = m.get(c) ?? { total: 0, missing: 0 }
    if (r.amount === null) e.missing++
    else e.total += r.amount
    m.set(c, e)
  }
  return [...m.entries()].map(([currency, e]) => ({ currency, ...e }))
}

// ── Son alım (Tur 6 K7) ────────────────────────────────────────────────────

/** Sunucunun `son_alim_*` alanları (orders.son_alim_alanlari — kural icgoru.onceki_alim, tek kaynak). */
export type SonAlimDurumu =
  | 'hesaplandi'
  | 'ilk_alim'
  | 'farkli_para_birimi'
  | 'farkli_birim'
  | 'supheli'
  | 'urun_yok'
  | 'fiyat_yok'
  | 'tarih_yok'
  | 'kapsam_disi'
const SON_ALIM_DURUMLARI: readonly SonAlimDurumu[] = ['hesaplandi', 'ilk_alim', 'farkli_para_birimi', 'farkli_birim', 'supheli', 'urun_yok', 'fiyat_yok', 'tarih_yok', 'kapsam_disi']
const SAPMA_DURUMLARI = ['notr', 'sapan', 'yukari', 'asagi'] as const
export interface SonAlim {
  /** önceki alımın birim fiyatı (kendi para biriminde) */
  price: number | null
  date: string | null
  orderId: number | null
  orderNo: string | null
  currency: string | null
  /** referans gündeki alım sayısı (>1 ise fiyat o günün miktar ağırlıklı ortalamasıdır) */
  sameDay: number | null
}
export interface SonAlimAlanlari {
  last: SonAlim | null
  /** son alıma göre % — yalnız karşılaştırılabilir alımda; yoksa null (0 DEĞİL) */
  pct: number | null
  state: SonAlimDurumu | null
  reason: string | null
  /** ton bandı (Ürünler sapmasıyla aynı: |%| ≤ 2 nötr, ≥ 20 sapan) */
  tone: (typeof SAPMA_DURUMLARI)[number] | null
  /** işaretli fark × miktar × kalemin kendi kuru (TL); miktar/kur yoksa null */
  impactTry: number | null
}
/** Sipariş çekmecesi Kalemler toplam satırı (sunucu `son_alim_ozeti`). */
export interface SonAlimOzeti {
  weightedPct: number | null
  /** ton bandı sunucudan (tek sabit metrikler.SAPMA_NOTR_PCT) */
  weightedTone: SonAlimAlanlari['tone']
  impactTry: number | null
  impactItems: number | null
  total: number | null
  compared: number | null
  firstPurchase: number | null
  notComparable: number | null
  noData: number | null
  /** tutarı olmayan karşılaştırılan kalem — ağırlıklı ortalamaya girmez */
  noAmount: number | null
  noQuantity: number | null
  noRate: number | null
  rule: string | null
}
export function parseSonAlimOzeti(v: unknown): SonAlimOzeti | null {
  const o = obj(v)
  if (!o) return null
  const n = obj(o.sayac) ?? {}
  return {
    weightedPct: num(o.agirlikli_pct),
    weightedTone: SAPMA_DURUMLARI.find((d) => d === str(o.agirlikli_sapma_durumu)) ?? null,
    impactTry: num(o.etki_try),
    impactItems: num(o.etki_kalem),
    total: num(n.toplam),
    compared: num(n.karsilastirilan),
    firstPurchase: num(n.ilk_alim),
    notComparable: num(n.karsilastirilamaz),
    noData: num(n.veri_yok),
    noAmount: num(n.tutar_yok),
    noQuantity: num(n.miktar_yok),
    noRate: num(n.kur_yok),
    rule: str(o.kural),
  }
}

export function parseSonAlim(r: Record<string, unknown>): SonAlimAlanlari {
  const s = obj(r.son_alim)
  const st = str(r.son_alim_durum)
  const tn = str(r.son_alim_sapma_durumu)
  return {
    last: s
      ? { price: num(s.birim_fiyat), date: str(s.tarih), orderId: posInt(s.siparis_id), orderNo: str(s.siparis_no), currency: str(s.para_birimi), sameDay: num(s.ayni_gun_alim) }
      : null,
    pct: num(r.son_alima_gore_pct),
    state: SON_ALIM_DURUMLARI.find((d) => d === st) ?? null,
    reason: str(r.son_alim_neden),
    tone: SAPMA_DURUMLARI.find((d) => d === tn) ?? null,
    impactTry: num(r.son_alim_etki_try),
  }
}

// ── Sipariş detayı + süreç ─────────────────────────────────────────────────

export interface OrderItem {
  id: number
  productId: number | null
  product: string | null
  quantity: number | null
  unit: string | null
  unitPrice: number | null
  amount: number | null
  delivery: string | null
  invoice: string | null
  stockDate: string | null
  /** gelen (stoğa giren) miktar (order_items.received_qty) — Tur 73 */
  receivedQty: number | null
  invoiceDate: string | null
  reqNo: string | null
  sonAlim: SonAlimAlanlari
  /** T29B: kalemin KENDİ para birimi ve kuru (boşsa siparişinki; sunucu `kalem_para_birimi` / `kalem_kur`) */
  currency: string | null
  exchangeRate: number | null
  /** T29B: TL mi — sunucunun para birimi eş anlamlı listesinden (tek kaynak); bilinmiyorsa null */
  yerel: boolean | null
  /** Tur 45-A: API'nin döndürdüğü ama çekmecede gösterilmeyen kalem alanları (order_items sütunları + products.code) */
  productCode: string | null
  /** söz verilen teslim tarihi (order_items.promised_date) */
  promisedDate: string | null
  /** satır durumu ham kodu (acik | kapandi | iptal; order_items.line_status) */
  lineStatus: string | null
  /** kapanma / iptal tarihi (order_items.closed_date) */
  closedDate: string | null
  invoiceNo: string | null
  /** kalemin para biriminde (order_items.invoice_amount / invoice_unit_price) */
  invoiceAmount: number | null
  invoiceUnitPrice: number | null
  /** Tur 47 G: fatura birim fiyatının para birimi (sunucu `fatura_para_birimi`: fiyat sınıfı 'tl' → TL, değilse kalemin) */
  faturaPb: string | null
  /** Tur 47 I: fatura tutarı = fatura br × gelen (sunucu `fatura_tutari`, metrikler.fatura_tutari) — `faturaPb` cinsinden */
  faturaTutari: number | null
  /** Tur 47 E/G: fatura fiyat sınıfı (sunucu `fatura_fiyat_sinifi`): ayni | tl | supheli | normal; hesaplanamazsa null */
  fiyatSinifi: string | null
  /** Tur 89: birim/tutar uyumsuz ('supheli') kalemin nedeni (sunucu `fatura_uyumsuz_nedeni`: satır toplamı yazılmış ya da
   *  oran ×…); değilse null. Bu kalemde faturaTutari null (veri yok) */
  faturaUyumsuzNedeni: string | null
  /** Tur 48-L: fatura PB dökümden mi (false = tahmin) · KDV ekran metni ("Dahil (%20 düşüldü)" / "Hariç") · KDV dahilse
   *  düşülen oran ve NET fatura birim fiyatı (faturaPb cinsinden) — sunucu orders.kalem_kur_alanlari */
  faturaPbDokumden: boolean
  faturaKdvMetni: string | null
  faturaBrNet: number | null
  /** Tur 48-T: KDV doğrulanamayan kalemde aday sapmalar (sunucu `fatura_kdv_ipucu`) */
  faturaKdvIpucu: string | null
  /** Tur 90-B: TL faturada karşılaştırmada kullanılan fatura günü kuru ('tl' sınıfında; yoksa null) · ayrılan kur farkı TL
   *  (fiyat farkına girmez) · kur notu (kullanılan kur ve kaynağı, "aynı, kur toleransı içinde" ya da "kur farkı olabilir") */
  faturaGunuKuru: number | null
  kurFarkiTry: number | null
  faturaKurNotu: string | null
  amountInclTax: number | null
  /** serbest alanlar (order_items.extra; anahtarlar importer.RECOGNIZED_FIELDS) */
  masrafMerkezi: string | null
  proje: string | null
  depo: string | null
}

/**
 * Tur 45-A: `extra` JSON'undan (sunucu metin olarak döner; nesne de kabul edilir) tek anahtarın okunur değeri.
 * Anahtar adları içe aktarmanın kanonik anahtarlarıdır (app/services/importer.py RECOGNIZED_FIELDS). Bozuk JSON,
 * olmayan anahtar ya da boş değer → null (uydurma yok). Sayı/mantıksal değer metne çevrilir.
 */
export function extraAlani(extra: unknown, anahtar: string): string | null {
  let o: Record<string, unknown> | null = obj(extra)
  if (!o && typeof extra === 'string' && extra.trim() !== '') {
    try {
      o = obj(JSON.parse(extra))
    } catch {
      o = null
    }
  }
  const v = o?.[anahtar]
  if (typeof v === 'number' || typeof v === 'boolean') return String(v)
  return typeof v === 'string' && v.trim() !== '' ? v.trim() : null
}

export interface OrderDetail {
  id: number
  /** Tur 77: kaydın bir kısmı yetki dışında; yalnız bit, adet ve tutar yok */
  kismi?: boolean
  orderNo: string | null
  supplierId: number | null
  supplier: string | null
  company: string | null
  date: string | null
  /** T24A: siparişin açıldığı belge tarihi (onay tarihinden ayrı) */
  orderDate: string | null
  /** T24A: dönem tarihi (sipariş tarihi, yoksa onay tarihi) — başlık, yaş, son alım karşılaştırması; `date` = onay tarihi */
  donemDate: string | null
  requestDate: string | null
  currency: string | null
  exchangeRate: number | null
  /** T29B: sipariş para birimi TL mi — sunucunun eş anlamlı listesinden (istemcide sabit TL/TRY listesi yok) */
  yerel: boolean | null
  orderType: string | null
  paymentMethod: string | null
  paymentTerms: string | null
  requestor: string | null
  rfqNo: string | null
  internalReqNo: string | null
  /** Tur 45-A: satınalmacı (sunucu ekip.hesap.BUYER_SQL: `buyer`, boşsa eski `extra.satinalmaci`) */
  buyer: string | null
  /** onaydan siparişe gün (purchase_orders.approval_to_order_days, dosya değeri) */
  approvalToOrderDays: number | null
  supplierCode: string | null
  supplierVkn: string | null
  /** serbest alan (purchase_orders.extra.departman) */
  departman: string | null
  /** T12C/T12D: kalemlerdeki tüm talep no'ları (tekil, sıralı; sunucu `talep_nolari`) */
  talepNolari: string[]
  /** Tur 36-B: talep no -> talep kaydı kimliği (talep çekmecesi); kaydı görünmeyen no listede yok (bağlantısız yazılır) */
  talepler: { talepNo: string; id: number; kalemNolari: string[] }[]
  items: OrderItem[]
  /** yaş hesabının veri tarihi (API; "bugün" DEĞİL) — yoksa yaş gösterilmez */
  refDate: string | null
  /** gecikme eşiği (gün, API ayarı) */
  thresholdDays: number | null
  /** Kalemler toplam satırı: son alıma göre (yalnız /api/orders/{id}) */
  sonAlimOzeti: SonAlimOzeti | null
}

function parseItem(r: Record<string, unknown>): OrderItem | null {
  const id = posInt(r.id)
  if (id === null) return null
  return {
    id,
    productId: posInt(r.product_id),
    product: str(r.product_name),
    quantity: num(r.quantity),
    unit: str(r.unit),
    unitPrice: num(r.unit_price),
    amount: num(r.amount_excl_tax),
    delivery: str(r.delivery_status),
    invoice: str(r.invoice_status),
    stockDate: str(r.stock_entry_date),
    receivedQty: num(r.received_qty),
    invoiceDate: str(r.invoice_date),
    reqNo: str(r.req_no),
    sonAlim: parseSonAlim(r),
    currency: str(r.kalem_para_birimi),
    exchangeRate: num(r.kalem_kur),
    yerel: typeof r.yerel === 'boolean' ? r.yerel : null,
    productCode: str(r.product_code),
    promisedDate: str(r.promised_date),
    lineStatus: str(r.line_status),
    closedDate: str(r.closed_date),
    invoiceNo: str(r.invoice_no),
    invoiceAmount: num(r.invoice_amount),
    invoiceUnitPrice: num(r.invoice_unit_price),
    faturaPb: str(r.fatura_para_birimi),
    faturaTutari: num(r.fatura_tutari),
    fiyatSinifi: str(r.fatura_fiyat_sinifi),
    faturaUyumsuzNedeni: str(r.fatura_uyumsuz_nedeni),
    faturaPbDokumden: r.fatura_pb_dokumden === true,
    faturaKdvMetni: str(r.fatura_kdv_metni),
    faturaBrNet: num(r.fatura_br_net),
    faturaKdvIpucu: str(r.fatura_kdv_ipucu),
    faturaGunuKuru: num(r.fatura_gunu_kuru),
    kurFarkiTry: num(r.kur_farki_try),
    faturaKurNotu: str(r.fatura_kur_notu),
    amountInclTax: num(r.amount_incl_tax),
    masrafMerkezi: extraAlani(r.extra, 'masraf_merkezi'),
    proje: extraAlani(r.extra, 'proje'),
    depo: extraAlani(r.extra, 'depo'),
  }
}

/**
 * Tur 45-A: siparişin KDV dahil toplamı (kalemlerin `amount_incl_tax` toplamı, sipariş para biriminde). Değeri olmayan
 * kalem toplama 0 diye girmez: `bilinen` / `toplam` kalem sayısı ayrıca döner; hiç kalemde yoksa tutar null.
 */
export function kdvDahilToplam(items: readonly OrderItem[]): { tutar: number | null; bilinen: number; toplam: number } {
  const xs = items.map((i) => i.amountInclTax).filter((v): v is number => v !== null)
  return { tutar: xs.length > 0 ? xs.reduce((a, b) => a + b, 0) : null, bilinen: xs.length, toplam: items.length }
}

export function parseOrderDetail(d: unknown): OrderDetail | null {
  const root = obj(d)
  const o = obj(root?.order)
  const id = posInt(o?.id)
  if (!o || id === null) return null
  return {
    id,
    ...(o.kismi === true ? { kismi: true } : {}),
    orderNo: str(o.order_no),
    supplierId: posInt(o.supplier_id),
    supplier: str(o.supplier_name),
    company: str(o.company_name) ?? str(o.company_code),
    date: str(o.approval_date),
    orderDate: str(o.order_date),
    donemDate: str(o.donem_tarihi) ?? str(o.approval_date),
    requestDate: str(o.request_date),
    currency: str(o.currency),
    exchangeRate: num(o.exchange_rate),
    yerel: typeof o.yerel === 'boolean' ? o.yerel : null,
    orderType: str(o.order_type),
    paymentMethod: str(o.payment_method),
    paymentTerms: str(o.payment_terms),
    requestor: str(o.requestor),
    rfqNo: str(o.rfq_no),
    internalReqNo: str(o.internal_req_no),
    buyer: str(o.buyer),
    approvalToOrderDays: num(o.approval_to_order_days),
    supplierCode: str(o.supplier_code),
    supplierVkn: str(o.supplier_vkn),
    departman: extraAlani(o.extra, 'departman'),
    talepNolari: Array.isArray(o.talep_nolari) ? o.talep_nolari.map(str).filter((x): x is string => x !== null) : [],
    talepler: arr(o.talepler).flatMap((t) => {
      const no = str(t.talep_no)
      const id = posInt(t.id)
      // Tur 36-B2: bu talebe bağlanan kalemlerin ham talep no'ları (sunucu numara anahtarıyla eşledi: '00777' → '777')
      const kalemNolari = Array.isArray(t.kalem_nolari) ? t.kalem_nolari.map(str).filter((x): x is string => x !== null) : []
      return no !== null && id !== null ? [{ talepNo: no, id, kalemNolari }] : []
    }),
    items: arr(root?.items ?? root?.items_timeline)
      .map(parseItem)
      .filter((x): x is OrderItem => x !== null),
    refDate: str(obj(root?.basis)?.reference_date),
    thresholdDays: num(obj(root?.basis)?.threshold_days),
    sonAlimOzeti: parseSonAlimOzeti(root?.son_alim_ozeti),
  }
}

export interface Quote {
  id: number
  supplier: string | null
  supplierId: number | null
  product: string | null
  productId: number | null
  /** 0/boş fiyat gerçek fiyat değil → null ("fiyat yok"; sunucu da None döner) */
  price: number | null
  quantity: number | null
  unit: string | null
  currency: string | null
  date: string | null
  /** Eşleştiği sipariş kalemi (ana küme); diğer ürünlerin tekliflerinde null */
  kalemId: number | null
}

export interface OrderProcess {
  items: OrderItem[]
  requisitions: { reqId: number | null; reqNo: string | null; date: string | null; requestor: string | null }[]
  /** Pop-up ile AYNI küme: siparişin kalemleriyle aynı firma + dahili no + ürün (sunucu tek yardımcı) */
  quotes: Quote[]
  /** Aynı talepteki DİĞER ürünlerin teklifleri (katlanmış gösterilir; ana listeye karışmaz) */
  digerQuotes: Quote[]
  history: { id: number | null; orderNo: string | null; date: string | null; total: number | null }[]
  historyTotal: number | null
  bench: { reqToOrder: number | null; delivery: number | null; invoice: number | null }
  priceAvg: Map<number, number>
}

function parseQuotes(v: unknown): Quote[] {
  return arr(v)
    .map((q): Quote | null => {
      const id = posInt(q.id)
      const price = num(q.price)
      return id === null
        ? null
        : {
            id,
            supplier: str(q.supplier_name),
            supplierId: posInt(q.supplier_id),
            product: str(q.product_name),
            productId: posInt(q.product_id),
            price: price !== null && price > 0 ? price : null,
            quantity: num(q.quantity),
            unit: str(q.unit),
            currency: str(q.currency),
            date: str(q.quote_date),
            kalemId: posInt(q.kalem_id),
          }
    })
    .filter((x): x is Quote => x !== null)
}

export function parseOrderProcess(d: unknown): OrderProcess {
  const root = obj(d)
  const b = obj(root?.benchmarks)
  const avgs = obj(root?.item_price_avgs)
  const priceAvg = new Map<number, number>()
  if (avgs) {
    for (const [k, v] of Object.entries(avgs)) {
      const a = num(obj(v)?.avg)
      const pid = Number(k)
      if (a !== null && Number.isInteger(pid) && pid > 0) priceAvg.set(pid, a)
    }
  }
  return {
    items: arr(root?.items_timeline)
      .map(parseItem)
      .filter((x): x is OrderItem => x !== null),
    requisitions: arr(root?.linked_requisitions).map((r) => ({
      reqId: posInt(r.req_id),
      reqNo: str(r.req_no),
      date: str(r.request_date),
      requestor: str(r.requestor),
    })),
    quotes: parseQuotes(root?.actual_quotes),
    digerQuotes: parseQuotes(root?.diger_quotes),
    history: arr(root?.supplier_history).map((h) => ({
      id: posInt(h.id),
      orderNo: str(h.order_no),
      date: str(h.donem_tarihi) ?? str(h.approval_date),   // T24A: dönem tarihi
      total: num(h.total_spend),
    })),
    /** Tur 35-D: aynı tedarikçinin bu sipariş dışındaki GERÇEK sipariş sayısı (history ilk 5'tir) */
    historyTotal: num(root?.supplier_history_total),
    bench: {
      reqToOrder: num(b?.avg_req_to_order_days),
      delivery: num(b?.avg_delivery_days),
      invoice: num(b?.avg_invoice_days),
    },
    priceAvg,
  }
}

/** Kalem sayımı: `ok` / `bilinen` — durumu boş kalem paydaya girmez (null = hiç bilinmiyor). */
export function countOk(items: readonly OrderItem[], field: 'delivery' | 'invoice'): { ok: number; known: number; total: number } {
  const known = items.filter((i) => i[field] !== null)
  return { ok: known.filter((i) => i[field] === 'OK').length, known: known.length, total: items.length }
}

/** Kalemin ürün ortalamasına göre fiyat sapması (%). Ortalama ya da birim fiyat yoksa null. */
export function priceDeviation(item: OrderItem, avg: Map<number, number>): number | null {
  if (item.productId === null || item.unitPrice === null) return null
  const a = avg.get(item.productId)
  if (a === undefined || a <= 0) return null
  return ((item.unitPrice - a) / a) * 100
}

// ── Tedarikçi ───────────────────────────────────────────────────────────────

export interface SupplierRow {
  id: number
  name: string
  vkn: string | null
  code: string | null
  orderCount: number | null
  spend: number | null
  lastOrder: string | null
  groupCo: boolean
  /** Tur 4 M1: kursuz (tutara girmeyen) döviz kalemi sayısı */
  missingRate: number | null
  /** görünür tüm kur çevrimli harcamaya göre pay (%) */
  share: number | null
  segment: string | null
  strategic: boolean | null
  singleSource: boolean | null
  /** son 6 ay harcama (TL); null = o ay kalemleri kursuz */
  trend6m: { month: string; spend: number | null }[]
  risk: { single: number | null; delayed: number | null; uninvoiced: number | null } | null
}

export interface SupplierPageBasis {
  grandTotal: number | null
  kurKurali: string | null
  trendMonths: string[]
  sekme: Record<string, string>
  riskTanim: Record<string, string>
  /** Tur 5 E2a: firma/yıl + alan süzgeci uygulandı mı + kuralı (`basis.suzgec`); gelmediyse null */
  suzgec: { uygulandi: boolean; kural: string | null } | null
}

const bool3 = (v: unknown): boolean | null => (typeof v === 'boolean' ? v : null)

export function parseSupplierPage(d: unknown): { total: number | null; rows: SupplierRow[]; basis: SupplierPageBasis | null } {
  const o = obj(d)
  const b = obj(o?.basis)
  const strMap = (v: unknown): Record<string, string> =>
    Object.fromEntries(Object.entries(obj(v) ?? {}).flatMap(([k, x]) => (str(x) ? [[k, str(x) as string]] : [])))
  return {
    total: num(o?.total),
    basis: b
      ? {
          grandTotal: num(b.grand_total_try),
          kurKurali: str(b.kur_kurali),
          trendMonths: Array.isArray(b.trend_months) ? b.trend_months.map(str).filter((x): x is string => x !== null) : [],
          sekme: strMap(b.sekme),
          riskTanim: strMap(b.risk_tanim),
          suzgec: (() => {
            const z = obj(b.suzgec)
            const u = z ? bool3(z.uygulandi) : null
            return u === null ? null : { uygulandi: u, kural: str(z?.kural) }
          })(),
        }
      : null,
    rows: arr(o?.data)
      .map((r): SupplierRow | null => {
        const id = posInt(r.id)
        if (id === null) return null
        return {
          id,
          name: str(r.name) ?? `#${id}`,
          vkn: str(r.vkn),
          code: str(r.supplier_code),
          orderCount: num(r.order_count),
          spend: num(r.total_spend),
          lastOrder: str(r.last_order_date),
          groupCo: r.is_group_co === 1 || r.is_group_co === true,
          missingRate: num(r.missing_rate_items),
          share: num(r.spend_share_pct),
          segment: str(r.segment),
          strategic: bool3(r.is_strategic),
          singleSource: bool3(r.is_single_source),
          trend6m: arr(r.trend_6m).map((m) => ({ month: str(m.month) ?? '', spend: num(m.spend) })),
          risk: obj(r.risk)
            ? { single: num(obj(r.risk)?.single_source_products), delayed: num(obj(r.risk)?.delayed_orders), uninvoiced: num(obj(r.risk)?.delivered_uninvoiced_items) }
            : null,
        }
      })
      .filter((x): x is SupplierRow => x !== null),
  }
}

/** Karne boyutları (/api/analytics/supplier-scorecard) — sıra ekranda aynen; etiketler ekranın, kurallar API `basis.dimension_rules`. */
export const KARNE_BOYUT = [
  { key: 'otif_pct', label: 'Tam teslim' },
  { key: 'invoice_pct', label: 'Fatura' },
  { key: 'price_stability', label: 'Fiyat istikrarı' },
  { key: 'speed_score', label: 'Hız' },
  { key: 'trend_score', label: 'Eğilim' },
] as const
export type KarneBoyut = (typeof KARNE_BOYUT)[number]['key']

/**
 * Karne satırı (Tur 4 M1b): 5 boyut API'den AYNEN — null = veri yok (API varsayılan puan YAZMAZ, nedenini
 * `null_reasons` içinde verir). Toplam da API'nin: dolu boyut < 3 ise null.
 */
export interface Scorecard {
  supplierId: number
  name: string | null
  items: number | null
  orderCount: number | null
  otif: number | null
  invoice: number | null
  price: number | null
  speed: number | null
  trend: number | null
  total: number | null
  totalDims: number | null
  eligible: boolean
  /** onay (yoksa sipariş tarihi) → stok girişi ortalaması (gün); API `avg_delivery_days` */
  avgLeadDays: number | null
  recentOtif: number | null
  olderOtif: number | null
  /** boyut → API'nin "neden null" metni (yalnız null boyutlarda) */
  reasons: Partial<Record<KarneBoyut, string>>
  otif6m: { month: string; pct: number | null; n: number | null }[]
  /** T15D (Mesaj 14 N2): Zamanında (gerçek OTIF) — karne harfine/puanına KATILMAZ; null = veri yok (`zamanindaNeden`). */
  zamaninda: number | null
  zamanindaN: number | null
  zamanindaNeden: string | null
  zamanindaAzVeri: boolean
}

export function scoreOf(s: Scorecard, k: KarneBoyut): number | null {
  return k === 'otif_pct' ? s.otif : k === 'invoice_pct' ? s.invoice : k === 'price_stability' ? s.price : k === 'speed_score' ? s.speed : s.trend
}

export function parseScorecardRow(r: Record<string, unknown>): Scorecard | null {
  const sid = posInt(r.supplier_id)
  if (sid === null) return null
  const nr = obj(r.null_reasons)
  const reasons: Partial<Record<KarneBoyut, string>> = {}
  for (const b of KARNE_BOYUT) {
    const t = str(nr?.[b.key])
    if (num(r[b.key]) === null) reasons[b.key] = t ?? 'neden bildirilmedi'
  }
  return {
    supplierId: sid,
    name: str(r.supplier_name),
    items: num(r.total_items),
    orderCount: num(r.order_count),
    otif: num(r.otif_pct),
    invoice: num(r.invoice_pct),
    price: num(r.price_stability),
    speed: num(r.speed_score),
    trend: num(r.trend_score),
    total: num(r.total_score),
    totalDims: num(r.total_score_dims),
    eligible: r.eligible !== false,
    avgLeadDays: num(r.avg_delivery_days),
    recentOtif: num(r.recent_otif),
    olderOtif: num(r.older_otif),
    reasons,
    otif6m: arr(r.otif_6m)
      .map((m) => ({ month: str(m.month) ?? '', pct: num(m.otif_pct), n: num(m.otif_n) }))
      .filter((m) => /^\d{4}-\d{2}$/.test(m.month)),
    zamaninda: num(r.zamaninda_pct),
    zamanindaN: num(r.zamaninda_n),
    zamanindaNeden: str(r.zamaninda_neden),
    zamanindaAzVeri: r.zamaninda_az_veri === true,
  }
}

export function parseScorecardList(d: unknown): Scorecard[] {
  return arr(d)
    .map(parseScorecardRow)
    .filter((x): x is Scorecard => x !== null)
}

export function parseScorecards(d: unknown): Map<number, Scorecard> {
  return new Map(parseScorecardList(d).map((s) => [s.supplierId, s]))
}

/**
 * "En zayıf halka" ve varsayılan sıralama için en az kalem. API'de bu ayar YOK (rapor: API eksiği);
 * küçük örneklem (2 kalem → %0) manşete çıkmasın diye ekranda sabit ve ekranda YAZILI.
 */
export const ZAYIF_HALKA_MIN_KALEM = 10

/** Eşiği geçen (kalem ≥ en az) ve OTIF'i hesaplanmış tedarikçiler içinde en düşük OTIF. */
export function weakestLink(rows: readonly Scorecard[], minItems = ZAYIF_HALKA_MIN_KALEM): Scorecard | null {
  let best: Scorecard | null = null
  for (const r of rows) {
    if (r.otif === null || r.items === null || r.items < minItems) continue
    if (best === null || r.otif < (best.otif ?? Infinity) || (r.otif === best.otif && (r.items ?? 0) > (best.items ?? 0))) best = r
  }
  return best
}

/** Karne harfi — tasarım eşikleri: A 85+ · B 70–84 · C 40–69 · D 0–39. */
export function grade(score: number | null): 'A' | 'B' | 'C' | 'D' | null {
  if (score === null) return null
  if (score >= 85) return 'A'
  if (score >= 70) return 'B'
  if (score >= 40) return 'C'
  return 'D'
}

export interface SupplierDetail {
  id: number
  name: string
  vkn: string | null
  code: string | null
  /** Tur 45-B: ülke (içe aktarılan) */
  country?: string | null
  /** Tur 4 M1b: tedarikçi toplamı TL kur çevrimli (API `total_spend`); yoksa null */
  totalSpend: number | null
  /** Tur 41 B: quantity = iptal dışı miktar toplamı, yalnız tek ölçü biriminde (değilse null + quantityReason) */
  topProducts: { id: number | null; name: string | null; total: number | null; count: number | null; quantity: number | null; quantityUnit: string | null; quantityReason: string | null }[]
  /** Tur 35-D: kapsamdaki GERÇEK ürün sayısı (ilk 10 değil); sunucu vermezse null */
  topProductsTotal: number | null
  monthly: { month: string; total: number | null; orders: number | null }[]
  companies: {
    id: number | null
    name: string | null
    orders: number | null
    total: number | null
    otif: number | null
    /** Tur 36-C: firmadaki son sipariş (dönem tarihi); yoksa null */
    lastOrder?: string | null
    /** Tur 36-C: teslim durumu boş kalem (veri eksikleri) */
    missingDelivery?: number | null
    /** Tur 77: firma satırının tesis kırılımı (`tesis_kirilimi`); kapı kapalıyken boş */
    tesisKirilimi?: Record<string, unknown>[]
  }[]
  /** Tur 36-C: yıllara göre harcama (TL kur çevrimli; kursuz döviz kalem ayrı sayılır) */
  spendByYear?: { year: string; total: number | null; missingRate: number | null }[]
  /** Tur 36-C: kursuz döviz kalem (tutara girmeyen) — basis.missing_rate_items; bilinmiyorsa null */
  missingRateItems?: number | null
  /** Tur 36-C (35-B): tutarsız tarih sayısı (onay → stok / onay → fatura negatif) */
  tutarsizTarih?: { stok: number | null; fatura: number | null } | null
  /** Tur 36-C: aylık eğilimin bitiş noktası (veri tarihi) */
  referenceDate?: string | null
  leadStock: number | null
  leadInvoice: number | null
  /** Tur 47 G: başlangıç = onay (yoksa sipariş tarihi) — ortalamaya giren, sipariş tarihi kullanılan kalem sayısı */
  leadOnayYok?: { stok: number | null; fatura: number | null } | null
  /** T12D: cari bakiye (TL) — boş satır toplama girmez; `eksik` > 0 ise kısmi, cari satırı yoksa null */
  bakiye: { tl: number | null; satir: number; eksik: number } | null
  /** Tur 45-B: cari borç / alacak TL karşılığı (sunucu debt_tl / credit_tl — bakiye ile aynı satırlar); cari satırı yoksa null */
  /** Tur 45-B: cari borç/alacak TL karşılığı — `bakiye` ile aynı biçim (boş satır toplama girmez; `eksik` > 0 → kısmi) */
  cariTl?: { borc: CariToplam; alacak: CariToplam } | null
  /** Tur 45-B: cari satırları kendi para biriminde (TOPLANMAZ) — firma, cari kodu, borç/alacak/bakiye, dönem */
  cari?: CariSatiri[]
  /** Tur 45-B: cari kayıtları veri yetkisi dışında (sütun kuralı) → neden metni; görünüyorsa null */
  cariKapsamDisi?: string | null
}

export interface CariSatiri {
  cariKodu: string | null
  firmaId: number | null
  firmaKodu: string | null
  paraBirimi: string | null
  borc: number | null
  alacak: number | null
  bakiye: number | null
  donem: string | null
}

/** T12D: bakiye metni — tümü boşsa "veri yok", bir kısmı boşsa "kısmi · N cari satırı boş" (sunucu bakiye_eksik_satir). */
export function bakiyeNotu(b: { tl: number | null; satir: number; eksik: number } | null): string | null {
  if (!b || b.eksik <= 0) return null
  if (b.tl === null) return `veri yok · ${b.satir} cari satırının tümü boş`
  return `kısmi · ${b.eksik} cari satırı boş`
}

export type CariToplam = { tl: number | null; satir: number; eksik: number }

/** Tur 45-B (doğrulama bulgusu): borç/alacak da bakiye gibi eksik satır sayısını taşır — kısmi toplam tam görünmez */
function cariToplamlari(v: unknown): SupplierDetail['cariTl'] {
  const b = obj(v)
  const satir = num(b?.cari_satir)
  if (!b || satir === null || satir <= 0) return null
  return {
    borc: { tl: num(b.debt_tl), satir, eksik: num(b.borc_eksik_satir) ?? 0 },
    alacak: { tl: num(b.credit_tl), satir, eksik: num(b.alacak_eksik_satir) ?? 0 },
  }
}

function parseBakiye(v: unknown): SupplierDetail['bakiye'] {
  const b = obj(v)
  const satir = num(b?.cari_satir)
  if (!b || satir === null || satir <= 0) return null
  return { tl: num(b.balance_tl), satir, eksik: num(b.bakiye_eksik_satir) ?? 0 }
}

/** Tedarikçinin ürün satırı (çekmece özeti ve sayfalı /urunler ucu aynı biçim). */
/** Tur 41 B: ürün satırı miktar hücresi — tek birimde "1.200 AD"; boşsa null (çağıran "veri yok" + neden). */
export function urunMiktarMetni(p: { quantity: number | null; quantityUnit: string | null }): string | null {
  if (p.quantity === null) return null
  return `${fmtSayi(p.quantity) ?? ''}${p.quantityUnit ? ` ${p.quantityUnit}` : ''}`
}

export function urunSatiri(p: Record<string, unknown>): SupplierDetail['topProducts'][number] {
  return { id: posInt(p.product_id), name: str(p.name), total: num(p.total), count: num(p.cnt), quantity: num(p.quantity), quantityUnit: str(p.quantity_unit), quantityReason: str(p.quantity_reason) }
}

export function parseSupplierDetail(d: unknown): SupplierDetail | null {
  const root = obj(d)
  const s = obj(root?.supplier)
  const id = posInt(s?.id)
  if (!s || id === null) return null
  const lt = obj(root?.lead_times)
  return {
    id,
    name: str(s.name) ?? `#${id}`,
    vkn: str(s.vkn),
    code: str(s.supplier_code),
    country: str(s.country),
    totalSpend: num(root?.total_spend) ?? num(s.total_spend),
    topProducts: arr(root?.top_products).map(urunSatiri),
    topProductsTotal: num(root?.top_products_total),
    monthly: arr(root?.monthly_trend)
      .map((m) => ({ month: str(m.month) ?? '', total: num(m.total_spend), orders: num(m.order_count) }))
      .filter((m) => /^\d{4}-\d{2}$/.test(m.month)),
    companies: arr(root?.company_breakdown).map((c) => ({
      id: posInt(c.company_id),
      name: str(c.company_name) ?? str(c.company_code),
      orders: num(c.order_count),
      total: num(c.total_spend),
      otif: num(c.otif_pct),
      lastOrder: str(c.last_order_date),
      missingDelivery: num(c.missing_delivery_status),
      tesisKirilimi: arr(c.tesis_kirilimi),
    })),
    spendByYear: arr(root?.spend_by_year)
      .map((y) => ({ year: str(y.year) ?? '', total: num(y.total), missingRate: num(y.missing_rate_items) }))
      .filter((y) => /^\d{4}$/.test(y.year)),
    missingRateItems: num(obj(root?.basis)?.missing_rate_items),
    tutarsizTarih: obj(lt?.tutarsiz_tarih) ? { stok: num(obj(lt?.tutarsiz_tarih)?.order_to_stock), fatura: num(obj(lt?.tutarsiz_tarih)?.order_to_invoice) } : null,
    referenceDate: str(obj(root?.basis)?.reference_date),
    leadStock: num(lt?.avg_order_to_stock),
    leadInvoice: num(lt?.avg_order_to_invoice),
    leadOnayYok: obj(lt?.onay_yok) ? { stok: num(obj(lt?.onay_yok)?.order_to_stock), fatura: num(obj(lt?.onay_yok)?.order_to_invoice) } : null,
    bakiye: parseBakiye(root?.balance),
    cariTl: cariToplamlari(root?.balance),
    cari: arr(root?.cari_satirlari).map((c) => ({
      cariKodu: str(c.cari_code),
      firmaId: posInt(c.company_id),
      firmaKodu: str(c.company_code),
      paraBirimi: str(c.currency),
      borc: num(c.debt),
      alacak: num(c.credit),
      bakiye: num(c.balance),
      donem: str(c.period),
    })),
    cariKapsamDisi: str(obj(obj(root?.kapsam_disi)?.balance)?.neden),
  }
}

/** Son 12 ay anahtarları (bugünün ayı dahil): ['2025-10', …, '2026-09']. */
export function last12Months(today = todayIso()): string[] {
  const y = Number(today.slice(0, 4))
  const mo = Number(today.slice(5, 7))
  const out: string[] = []
  for (let i = 11; i >= 0; i--) {
    const t = y * 12 + (mo - 1) - i
    out.push(`${Math.floor(t / 12)}-${String((t % 12) + 1).padStart(2, '0')}`)
  }
  return out
}

/**
 * 12 aylık seri: veri aralığı İÇİNDE sipariş olmayan ay = gerçek sıfır (0);
 * veri aralığı DIŞINDAKİ ay = veri yok (null) — yüklenmemiş dönem sıfır gösterilmez.
 */
export function monthlySeries(
  monthly: SupplierDetail['monthly'],
  range: { min: string | null; max: string | null },
  today = todayIso(),
): { month: string; value: number | null }[] {
  const lo = range.min?.slice(0, 7) ?? null
  const hi = range.max?.slice(0, 7) ?? null
  const by = new Map(monthly.map((m) => [m.month, m.total]))
  return last12Months(today).map((month) => {
    if (lo === null || hi === null || month < lo || month > hi) return { month, value: by.get(month) ?? null }
    return { month, value: by.get(month) ?? 0 }
  })
}

// ── Risk ────────────────────────────────────────────────────────────────────

export interface RiskData {
  single: { productId: number | null; product: string | null; supplierId: number | null; supplier: string | null; spend: number | null }[]
  late: { supplierId: number | null; supplier: string | null; count: number | null; amount: number | null }[]
  old: { tesisKirilimi?: Record<string, unknown>[]; orderId: number | null; orderNo: string | null; supplierId: number | null; supplier: string | null; date: string | null; age: number | null; amount: number | null }[]
  /** gecikme eşiği (gün) — API `basis.old_pending_orders.threshold_days`; yoksa null (sabit 90 UYDURULMAZ) */
  oldThresholdDays: number | null
  singleGroups: number | null
  singleProductCount: number | null
  lateItems: number | null
  lateSuppliers: number | null
  oldOrders: number | null
  oldItems: number | null
  /** TAM kümenin en eski siparişi (gün, API `oldest_age_days`) — liste TRY etkisine göre sıralı (X3), satırlardan çıkarılmaz */
  oldMaxAge: number | null
  oldFiltered: boolean
  /** Tur 4 M1: tanımlar ve tam toplamlar API'den (ekran tanım metni UYDURMAZ) */
  singleTanim: string | null
  lateTanim: string | null
  oldTanim: string | null
  oldRefDate: string | null
  singleAmount: number | null
  lateAmount: number | null
  oldAmount: number | null
  /** T15D (Mesaj 14 KAPI 1): Gecikmiş açık kalem — `totals.gecikmis_kalem` (tek hesap: icgoru.gecikmis_kalem_ozeti).
   * Termin hiç yoksa kilitli: sayı null ve Risk sayacına katkısı yok (0 yazılmaz). */
  gecikmisKalem: number | null
  gecikmisKalemKilitli: boolean
  gecikmisKalemTanim: string | null
}

export function parseRiskData(d: unknown): RiskData | null {
  const root = obj(d)
  if (!root) return null
  const b = obj(root.basis)
  const ss = obj(b?.single_source_products)
  const li = obj(b?.late_invoice_suppliers)
  const old = obj(b?.old_pending_orders)
  // Tur 4 M1: sayılar `totals` içinde (liste sayfalı); eski dayanak alanları yedek.
  const tot = obj(root.totals)
  const tCount = (k: string, eski: unknown) => num(obj(tot?.[k])?.count ?? eski)
  return {
    single: arr(root.single_source_products).map((r) => ({
      productId: posInt(r.product_id),
      product: str(r.product_name),
      supplierId: posInt(r.supplier_id),
      supplier: str(r.supplier_name),
      spend: num(r.total_spend),
    })),
    late: arr(root.late_invoice_suppliers).map((r) => ({
      supplierId: posInt(r.supplier_id),
      supplier: str(r.supplier_name),
      count: num(r.count),
      amount: num(r.total_amount),
    })),
    old: arr(root.old_pending_orders).map((r) => ({
      tesisKirilimi: Array.isArray(r.tesis_kirilimi) ? (r.tesis_kirilimi as Record<string, unknown>[]) : [],
      orderId: posInt(r.order_id),
      orderNo: str(r.order_no),
      supplierId: posInt(r.supplier_id),
      supplier: str(r.supplier_name),
      date: str(r.donem_tarihi) ?? str(r.approval_date),   // T24A: yaş dönem tarihinden
      age: num(r.age_days),
      amount: num(r.total_spend),
    })),
    singleGroups: tCount('single_source_products', ss?.single_source_groups),
    singleProductCount: num(ss?.product_count),
    lateItems: num(li?.item_count),
    lateSuppliers: tCount('late_invoice_suppliers', li?.supplier_groups),
    oldOrders: num(old?.order_count),
    oldItems: num(old?.item_count),
    oldMaxAge: num(old?.oldest_age_days),
    oldFiltered: old?.filter_applied !== false,
    singleTanim: str(ss?.tanim),
    lateTanim: str(li?.tanim),
    oldTanim: str(old?.tanim),
    oldRefDate: str(old?.reference_date),
    oldThresholdDays: num(old?.threshold_days),
    singleAmount: num(obj(tot?.single_source_products)?.amount),
    lateAmount: num(obj(tot?.late_invoice_suppliers)?.amount),
    oldAmount: num(obj(tot?.old_pending_orders)?.amount),
    gecikmisKalem: num(obj(tot?.gecikmis_kalem)?.count),
    gecikmisKalemKilitli: str(obj(tot?.gecikmis_kalem)?.durum) === 'kilitli',
    gecikmisKalemTanim: str(obj(tot?.gecikmis_kalem)?.kural),
  }
}

/**
 * Risk ekranının İŞLEM gerektiren sekmeleri ve sayıları (Mesaj 9 PUAN karar 2 + Mesaj 10 PUAN karar 1) — TEK TANIM:
 * Risk sekmeleri bu sayıları gösterir, üst çubuk Risk sayacı (`riskSayaci`) bunların toplamıdır. Yapısal göstergeler
 * (Yoğunlaşma, Dövizli taahhüt, Kilit kişi, Oynak tek kaynak) burada YOK — sayaca girmez.
 * Birimler: tek kaynak = ürün (grup), gecikmiş = sipariş, faturası gelmemiş = tedarikçi (liste tedarikçi başına),
 * onay kaydı boş = sipariş (eşik üstü, `/api/analytics/uyum` → `onaysiz.siparis`), gecikmiş açık kalem = kalem
 * (Mesaj 14 KAPI 1; termin yoksa kilitli → sayaca katkısı yok, 0 da yazılmaz). Bilinmeyen sayı null (0 uydurulmaz).
 */
export interface RiskIslemSayilari {
  tekKaynak: number | null
  gecikmis: number | null
  faturasiz: number | null
  onayBos: number | null
  gecikmisKalem: number | null
  gecikmisKalemKilitli: boolean
}
export function riskIslemSayilari(r: RiskData | null, uyumRaw: unknown): RiskIslemSayilari {
  return {
    tekKaynak: r?.singleGroups ?? null,
    gecikmis: r?.oldOrders ?? null,
    faturasiz: r?.lateSuppliers ?? null,
    onayBos: onayBosSayisi(uyumRaw),
    gecikmisKalem: r?.gecikmisKalem ?? null,
    gecikmisKalemKilitli: r?.gecikmisKalemKilitli ?? false,
  }
}
/** `/api/analytics/uyum` yanıtından eşik üstü onay kaydı boş sipariş sayısı; alan yoksa null. */
export function onayBosSayisi(raw: unknown): number | null {
  return num(obj(obj(raw)?.onaysiz)?.siparis)
}
/** Üst çubuk Risk sayacı = işlem gerektiren sekmelerin sayılarının toplamı; biri bilinmiyorsa null (sayaç çizilmez).
 * Kilitli tür (gecikmiş açık kalem, termin yok) toplama girmez — bilinmeyen değil, hesaplanamayan türdür. */
export function riskSayaci(s: RiskIslemSayilari): number | null {
  const parts = [s.tekKaynak, s.gecikmis, s.faturasiz, s.onayBos, ...(s.gecikmisKalemKilitli ? [] : [s.gecikmisKalem])]
  if (parts.some((p) => p === null)) return null
  return (parts as number[]).reduce((a, b) => a + b, 0)
}

/** Listelenen satırların toplamı (API yalnız ilk N'i verir; bu toplam "ilk N" toplamıdır). */
export function listedSum(values: (number | null)[]): number | null {
  const ns = values.filter(isNum)
  return ns.length ? ns.reduce((a, b) => a + b, 0) : null
}
