/**
 * Ürünler ekranının veri kuralları (satınalma alanı — Denk UI'ye girmez). Kaynak: `GET /api/products/`
 * (app/routers/products.py). KURAL: API'de olmayan değer uydurulmaz; boş → null ("veri yok"), 0 DEĞİL.
 * Para birimleri toplanmaz: fiyat ve tasarruf kendi para biriminde; yalnız harcama TL'ye kur çevrimlidir (sunucu).
 */
import { arr, bool, num, obj, str } from '../satinalma/kapsam'

export const URUN_SEKME = [
  { key: 'tumu', label: 'Tümü' },
  { key: 'a_sinifi', label: 'A sınıfı' },
  { key: 'tek_kaynakli', label: 'Tek kaynaklı' },
  { key: 'fiyati_sapan', label: 'Fiyatı sapan' },
  { key: 'tasarruf', label: 'Teklifle tasarruf fırsatı' },
  { key: 'kategorisiz', label: 'Kategorisiz' },
] as const
export type UrunSekme = (typeof URUN_SEKME)[number]['key']
export function parseUrunSekme(v: string | null): UrunSekme {
  return URUN_SEKME.some((t) => t.key === v) ? (v as UrunSekme) : 'tumu'
}

/** Ekran sıralama anahtarı → API `sort_by` (beyaz liste sunucuda). */
export const URUN_SIRALA: Record<string, string> = {
  urun: 'name',
  tutar: 'total_spend',
  pay: 'share',
  tedarikci: 'supplier_count',
  sapma: 'deviation_pct',
  siparis: 'order_count',
  son: 'last_order_date',
}

export type SapmaDurumu = 'notr' | 'sapan' | 'yukari' | 'asagi'
const durum = (v: unknown): SapmaDurumu | null => (v === 'notr' || v === 'sapan' || v === 'yukari' || v === 'asagi' ? v : null)

export interface UrunParaBirimi {
  currency: string
  items: number | null
  spendTry: number | null
  missingRate: number | null
  lastPrice: number | null
  lastPriceDate: string | null
  avgPrice: number | null
  avgN: number | null
  deviation: number | null
  state: SapmaDurumu | null
  notComparable: string | null
  saving: number | null
}

export interface UrunRow {
  id: number
  code: string | null
  name: string
  category: string | null
  categoryId: number | null
  spend: number | null
  missingRate: number | null
  share: number | null
  abc: 'A' | 'B' | 'C' | null
  suppliers: number | null
  lastPrice: number | null
  currency: string | null
  deviation: number | null
  state: SapmaDurumu | null
  notComparable: string | null
  orders: number | null
  items: number | null
  lastDate: string | null
  units: string[]
  /** Tur 41 B: iptal dışı miktar toplamı — YALNIZ tek ölçü biriminde (birim karışık/bilinmiyor → null + neden) */
  quantity: number | null
  quantityUnit: string | null
  quantityReason: string | null
  /** Tur 41 B: son alımın (en son iptal dışı kalem) kendi miktarı + birimi; 10× miktar işareti (yalnız işaret) */
  lastQuantity: number | null
  lastQuantityUnit: string | null
  lastQuantityClass: string | null
  /** Tur 43 (W43, DENETIM 1): teklif alma oranı 0–100 — sunucu `teklif_alma_orani` (app/routers/products.py _teklif_alma);
   *  alan gelmezse ya da ölçek dışıysa null → "veri yok" (0 değil). `teklifKalem` = teklifli kalem (`teklif_kalem`);
   *  `teklifSinanan` = oranın paydası (teklifli + önceki + olası + teklifsiz; bağlanamayan girmez) — biri yoksa null */
  teklifOrani: number | null
  teklifKalem: number | null
  teklifSinanan: number | null
  currencies: UrunParaBirimi[]
  singleSource: boolean
  belowThreshold: boolean
  /** tek bilinen tedarikçi ama tek kaynak değil: tek_siparis · az_siparis · kur_yok · esik_alti (rozet değil, gerekçe) */
  singleSupplierReason: string | null
  savings: { currency: string; saving: number }[]
  nameCount: number
  names: string[]
  risk: string[]
}

export interface UrunBasis {
  spendTotal: number | null
  kurKurali: string | null
  shareDenominator: string | null
  abcKurali: string | null
  sapmaKurali: string | null
  esikler: {
    notr: number | null
    sapan: number | null
    minKalem: number | null
    tekKaynakEsik: number | null
    tekKaynakMinSiparis: number | null
    tekKaynakPencereAy: number | null
  }
  sekmeTanim: Record<string, string>
  tekKaynakTanim: string | null
  esikAltiTanim: string | null
  tasarrufTanim: string | null
  sayilar: {
    products: number | null
    items: number | null
    orders: number | null
    missingRate: number | null
    itemsNoProduct: number | null
    categoryPct: number | null
    unitPct: number | null
    /** birimi dolu ürün (products_with_unit) — "Birim bilinmiyor" kartı */
    withUnit: number | null
    multiCurrency: number | null
    multiName: number | null
  }
  karsilastirma: {
    compared: number | null
    excluded: { key: string; count: number | null; text: string }[]
  }
  ozet: {
    aProducts: number | null
    aSpend: number | null
    aShare: number | null
    aSingle: number | null
    outliers: number | null
    topSaving: {
      id: number
      name: string | null
      code: string | null
      currency: string
      saving: number
    }[]
  }
}

export interface UrunPage {
  total: number | null
  counts: Partial<Record<UrunSekme, number>>
  /** Sütun kuralı altında sayısı verilmeyen alanlar (JSON yolu → neden), ör. "counts.tasarruf". Kural yoksa boş. */
  kapsamDisi: Record<string, string>
  rows: UrunRow[]
  basis: UrunBasis | null
}

const abc = (v: unknown): UrunRow['abc'] => (v === 'A' || v === 'B' || v === 'C' ? v : null)
const posInt = (v: unknown): number | null => (typeof v === 'number' && Number.isInteger(v) && v > 0 ? v : null)
/** 0–1 aralığında oran; aralık dışı / sayı değil → null (uydurma yüzde gösterilmez) */
const yuzdeOran = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) && v >= 0 && v <= 100 ? v : null)
function sinanan(r: Record<string, unknown>): number | null {
  const l = [r.teklif_kalem, r.teklif_onceki_kalem, r.teklif_olasi_kalem, r.teklif_teklifsiz_kalem].map(num)
  return l.every((x): x is number => x !== null) ? l.reduce((a, x) => a + x, 0) : null
}
const strList = (v: unknown): string[] => (Array.isArray(v) ? v.map(str).filter((x): x is string => x !== null) : [])

function parseCur(c: Record<string, unknown>): UrunParaBirimi | null {
  const currency = str(c.currency)
  if (!currency) return null
  return {
    currency,
    items: num(c.item_count),
    spendTry: num(c.spend_try),
    missingRate: num(c.missing_rate_items),
    lastPrice: num(c.last_unit_price),
    lastPriceDate: str(c.last_price_date),
    avgPrice: num(c.avg_price),
    avgN: num(c.avg_n),
    deviation: num(c.deviation_pct),
    state: durum(c.deviation_state),
    notComparable: str(c.not_comparable),
    saving: num(c.saving),
  }
}

/** Tur 41 B: miktar boşken nedeni (sunucu products.MIKTAR_NEDENI ile aynı anahtarlar). */
export const MIKTAR_NEDENI: Record<string, string> = {
  kalem_yok: 'iptal dışı kalem yok',
  birim_yok: 'birimi bilinmeyen kalem var',
  birim_karisik: 'birden çok birim — toplanmaz',
  miktar_yok: 'miktarı boş ya da ≤ 0 kalem var',
}

export function parseUrunRow(r: Record<string, unknown>): UrunRow | null {
  const id = posInt(r.product_id)
  if (id === null) return null
  const sv = obj(r.saving_by_currency)
  return {
    id,
    code: str(r.code),
    name: str(r.name) ?? `#${id}`,
    category: str(r.category_name),
    categoryId: posInt(r.category_id),
    spend: num(r.total_spend),
    missingRate: num(r.missing_rate_items),
    share: num(r.share_pct),
    abc: abc(r.abc_class),
    suppliers: num(r.supplier_count),
    lastPrice: num(r.last_unit_price),
    currency: str(r.currency),
    deviation: num(r.deviation_pct),
    state: durum(r.deviation_state),
    notComparable: str(r.not_comparable),
    orders: num(r.order_count),
    items: num(r.item_count),
    lastDate: str(r.last_order_date),
    units: strList(r.units),
    quantity: num(r.quantity),
    quantityUnit: str(r.quantity_unit),
    quantityReason: str(r.quantity_reason),
    lastQuantity: num(r.last_quantity),
    lastQuantityUnit: str(r.last_quantity_unit),
    lastQuantityClass: str(r.last_quantity_class),
    teklifOrani: yuzdeOran(r.teklif_alma_orani),
    teklifKalem: num(r.teklif_kalem),
    teklifSinanan: sinanan(r),
    currencies: arr(r.currencies)
      .map(parseCur)
      .filter((x): x is UrunParaBirimi => x !== null),
    singleSource: bool(r.single_source) === true,
    belowThreshold: bool(r.below_threshold) === true,
    singleSupplierReason: str(r.single_supplier_reason),
    savings: sv
      ? Object.entries(sv)
          .map(([currency, v]) => ({ currency, saving: num(v) }))
          .filter((x): x is { currency: string; saving: number } => x.saving !== null)
      : [],
    nameCount: num(r.name_count) ?? 1,
    names: strList(r.names),
    risk: strList(r.risk),
  }
}

function parseBasis(b: Record<string, unknown>): UrunBasis {
  const e = obj(b.esikler)
  const s = obj(b.sayilar)
  const k = obj(b.karsilastirma)
  const oz = obj(b.ozet)
  const nedenler = obj(k?.nedenler) ?? {}
  const sayac = obj(k?.karsilastirilamayan) ?? {}
  const sekme = obj(b.sekme_tanimlari) ?? {}
  return {
    spendTotal: num(b.spend_total_try),
    kurKurali: str(b.kur_kurali),
    shareDenominator: str(b.share_denominator),
    abcKurali: str(b.abc_kurali),
    sapmaKurali: str(b.sapma_kurali),
    esikler: {
      notr: num(e?.sapma_notr_pct),
      sapan: num(e?.sapma_sapan_pct),
      minKalem: num(e?.fiyat_min_kalem),
      tekKaynakEsik: num(e?.tek_kaynak_esik_try),
      tekKaynakMinSiparis: num(e?.tek_kaynak_min_siparis),
      tekKaynakPencereAy: num(e?.tek_kaynak_pencere_ay),
    },
    sekmeTanim: Object.fromEntries(Object.entries(sekme).flatMap(([key, v]) => (str(v) ? [[key, str(v) as string]] : []))),
    tekKaynakTanim: str(obj(b.tek_kaynak)?.tanim),
    esikAltiTanim: str(b.esik_alti_tanim),
    tasarrufTanim: str(b.tasarruf_tanim),
    sayilar: {
      products: num(s?.products),
      items: num(s?.items),
      orders: num(s?.orders),
      missingRate: num(s?.missing_rate_items),
      itemsNoProduct: num(s?.items_no_product),
      categoryPct: num(s?.category_coverage_pct),
      unitPct: num(s?.unit_coverage_pct),
      withUnit: num(s?.products_with_unit),
      multiCurrency: num(s?.multi_currency_products),
      multiName: num(s?.multi_name_products),
    },
    karsilastirma: {
      compared: num(k?.karsilastirilan),
      excluded: Object.keys(sayac).map((key) => ({
        key,
        count: num(sayac[key]),
        text: str(nedenler[key]) ?? key,
      })),
    },
    ozet: {
      aProducts: num(oz?.a_products),
      aSpend: num(oz?.a_spend_try),
      aShare: num(oz?.a_share_pct),
      aSingle: num(oz?.a_single_source),
      outliers: num(oz?.price_outliers),
      topSaving: arr(oz?.top_saving_by_currency).flatMap((t) => {
        const id = posInt(t.product_id)
        const currency = str(t.currency)
        const saving = num(t.saving)
        return id !== null && currency && saving !== null ? [{ id, name: str(t.name), code: str(t.code), currency, saving }] : []
      }),
    },
  }
}

export function parseUrunPage(d: unknown): UrunPage {
  const o = obj(d)
  const c = obj(o?.counts) ?? {}
  const b = obj(o?.basis)
  return {
    total: num(o?.total),
    counts: Object.fromEntries(URUN_SEKME.flatMap((t) => (num(c[t.key]) !== null ? [[t.key, num(c[t.key]) as number]] : []))),
    kapsamDisi: Object.fromEntries(
      Object.entries(obj(o?.kapsam_disi) ?? {}).flatMap(([k, v]) => {
        const neden = str(obj(v)?.neden)
        return neden ? [[k, neden]] : []
      }),
    ),
    rows: arr(o?.data)
      .map(parseUrunRow)
      .filter((x): x is UrunRow => x !== null),
    basis: b ? parseBasis(b) : null,
  }
}

/** Risk rozetleri öncelik sırasıyla (1280 kuralı: sütunda 1 rozet + "+N"). Tasarruf tutarı para birimi başına. */
export type RiskRozet = {
  key: string
  text: string
  kind: 'tehlike' | 'uyari' | 'kismi' | 'firsat'
}
export function riskRozetleri(r: UrunRow, fmt: (v: number) => string): RiskRozet[] {
  const out: RiskRozet[] = []
  if (r.singleSource) out.push({ key: 'tek_kaynak', text: 'tek kaynak', kind: 'tehlike' })
  if (r.state === 'sapan' && r.deviation !== null)
    out.push({
      key: 'fiyati_sapan',
      text: `fiyat +%${r.deviation.toLocaleString('tr-TR', { maximumFractionDigits: r.deviation >= 100 ? 0 : 1, minimumFractionDigits: r.deviation >= 100 ? 0 : 1 })}`,
      kind: 'uyari',
    })
  for (const s of r.savings)
    out.push({
      key: `tasarruf-${s.currency}`,
      text: `daha ucuz teklif · ${fmt(s.saving)} ${s.currency}`,
      kind: 'firsat',
    })
  if ((r.missingRate ?? 0) > 0) out.push({ key: 'kur_yok', text: 'kur yok', kind: 'kismi' })
  return out
}

/** Sapma okunuşu: işaretli yüzde, ±eşik içi NÖTR (renksiz). */
export function sapmaTonu(state: SapmaDurumu | null): 'iyi' | 'kotu' | 'notr' {
  if (state === 'sapan' || state === 'yukari') return 'kotu'
  if (state === 'asagi') return 'iyi'
  return 'notr'
}

export const KARSILASTIRILAMAZ_KISA: Record<string, string> = {
  fiyat_yok: 'fiyat yok',
  yetersiz_kalem: 'tek alım',
  birim_karisik: 'birim karışık',
}

/** Tek tedarikçili ama tek kaynak sayılmayan ürünün gerekçesi (mesaj7 r2: "tek tedarikçi · tek sipariş"). */
export const TEK_TEDARIKCI_NEDENI: Record<string, string> = {
  tek_siparis: 'tek tedarikçi · tek sipariş',
  az_siparis: 'tek tedarikçi · az sipariş',
  kur_yok: 'tek tedarikçi · harcama kur yok',
  esik_alti: 'tek tedarikçi · eşik altı',
}
export function tekTedarikciMetni(r: UrunRow): string | null {
  return r.singleSupplierReason ? (TEK_TEDARIKCI_NEDENI[r.singleSupplierReason] ?? null) : null
}
