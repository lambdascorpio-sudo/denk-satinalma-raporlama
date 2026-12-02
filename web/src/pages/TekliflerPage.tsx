import { TelefonAraci } from '../ui/PageFrame'
import { VeriYetkisiKapsamDisi, useKapsamDisi } from './mobil/FirmaYetkisi'
import { useContext, useMemo, useState, type ReactNode } from 'react'
import { useKodAdiKisa } from './ayarlar/sozlukAdi'
import { useInfiniteQuery } from '@tanstack/react-query'
import { MeContext } from '../auth/MeContext'
import { KatalogKilidi } from './satinalma/kilit'
import { apiGet, buildUrl } from '../api/client'
import { useSearchParams } from 'react-router'
import { useApiGet } from '../api/query'
import { AramaSiniriNotu, AramaUyarisi, aramaSiniriHatasi, aramaSiniriMetni, errorCode, errorText } from '../components/ErrorBox'
import { useFilters, useTesisKapisi } from '../shell/filters'
import { TesisNotu } from '../shell/SuzgecKapsami'
import { useDrawerStack, type DrawerRef } from '../drawer/drawerState'
import { useSayfaCekmecesi } from '../drawer/cekmeceYoneticisi'
import {
  BulguSatiri,
  ActionBar,
  Button,
  EmptyState,
  ErrorState,
  PageFrame,
  kapsamMetni,
  bosTuruOzetten,
  Tabs,
  DataTable,
  FiltreliTablo,
  TabloGorunumMenusu,
  parseTabloOzeti,
  minTableWidth,
  type TabloOzeti,
  FindingRow,
  KpiStrip,
  ListFooter,
  Num,
  TabStripPanel,
  sentencePlain,
  fmtAmount,
  type KpiCardProps,
  NoData,
  NoticeCard,
  SelectionBar,
  Skeleton,
  Segmented,
  StatusBadge,
  fmtDate,
  fmtAnlamli,
  fmtInt,
  fmtPct,
  fmtSigned,
  neededDigits,
  type Column,
  type SentencePart,
  type SortState,
  CellStack,
  DotStrip,
  EntityLink,
  HBar,
  SeriesLegend,
  MetricStrip,
  OverflowTabs,
  SectionHead,
  MQ_PHONE,
  useMedia,
  SekmeDizini,
  SourceLine,
  TotalList,
  type StripItem,
  fmtSayi,
  useSutunGenislik,
  TabloArama,
  useTabloArama,
  useListeSayfasi,
} from '../ui'
import { AnalysisLock, arr, bool, findAnalysis, num, obj, str, useCaps, type Obj } from './satinalma/kapsam'
import { KuralIsareti, KuralKapsamSatiri } from './ayarlar/haric/KuralKapsami'
import { kaliciKuralOku, type KaliciKural } from './ayarlar/haric/haricVeri'
import { useSayfaCipi } from '../shell/FilterBar'
import { useSecim } from './secim/secimDeposu'
import { teklifSecimExcelUrl, useSecimEylemleri, useSeciminKaydetEylemi } from './secim/SecimParcalari'
import { ListeBolumu, ListelerPaneli, useListeBolumu } from './secim/Listeler'
import { useExcelEylemi } from '../components/IndirmeBildirimi'
import {
  GORELI_EK,
  HAZIR_SETLER,
  degerYukleyici,
  excelSutunlari,
  hamSatirlar,
  katalogVarsayilani,
  katalogaYerelSutunlar,
  parseTabloSiralama,
  satirSayaci,
  sunucuSiralamasi,
  tabloKolonlari,
  tesisKolonu,
  tesisMetni,
  useTabloAdresi,
  useTabloGorunumleri,
  useTabloKatalogu,
  type YerelSutun,
} from './satinalma/tabloFiltreBag'
import { dugmeDurumu, parseTeklifKarsilastirma, teklifPopup, ticariSart, yuklemeTipiAdi, type TkTicariSart } from '../drawer/teklifKarsilastirmaVeri'
import { TEKLIF_NEDENI } from './secim/veri'
import { miktarNedenMetni } from './satinalma/miktarNedeni'
import { hamEkli } from './satinalma/hamEk'
import { useDisaAktar } from '../components/indirme'

// ── Veri ────────────────────────────────────────────────────────────────────

/** Sunucunun hesaplanamama nedenleri (app/routers/quotes.py) — ekranda aynı metin. */
export const NEDEN: Readonly<Record<string, string>> = TEKLIF_NEDENI
const neden = (k: string) => NEDEN[k] ?? k

export interface Group {
  key: string
  company: string | null
  reqNo: string | null
  productCode: string | null
  productName: string | null
  currency: string | null
  quotes: number | null
  suppliers: number | null
  min: number | null
  /** Tur 81-B: fazla ödenenin kıyas fiyatı (kazananın kendi teklifleri hariç); rakip yoksa null */
  rakipEnUcuz: number | null
  max: number | null
  spread: number | null
  mixedCurrency: boolean
  excludedOtherCurrency: number | null
  /** Tur 77: sunucunun hazır etiketi; alan yanıtta hiç yoksa undefined (kapı kapalı ya da sunucu göndermiyor) */
  tesis?: string | null
  /** `orderTesis`: `orderIds` ile hizalı, sipariş başına tesis (alan yoksa undefined) */
  winner: { supplier: string | null; price: number | null; qty: number | null; orderNos: string[]; orderIds: number[]; orderTesis: (string | null | undefined)[] } | null
  overpaid: number | null
  status: string
  lastDate: string | null
  /** EK-H4 (F4): kalıcı kural gereği KPI şeridine girmeyen grup — liste/Excel gösterir, "Kural" işaretiyle */
  kuralHaric: boolean
  kuralId: number | null
  /** Tur 75-T: gruba bağlı siparişler (kazanan teklif eşleşmese de) */
  bagli: { id: number; no: string | null }[]
}

export function parseGroup(r: Obj): Group | null {
  const key = str(r.key)
  if (!key) return null
  const w = obj(r.winner)
  return {
    key,
    company: str(r.company_code),
    reqNo: str(r.internal_req_no),
    productCode: str(r.product_code),
    productName: str(r.product_name),
    currency: str(r.currency),
    quotes: num(r.quote_count),
    suppliers: num(r.supplier_count),
    min: num(r.min_price),
    rakipEnUcuz: num(r.rakip_en_ucuz),
    max: num(r.max_price),
    spread: num(r.spread_pct),
    mixedCurrency: bool(r.mixed_currency) === true,
    excludedOtherCurrency: num(r.excluded_other_currency),
    ...('tesis' in r ? { tesis: str(r.tesis) } : {}),
    winner: w
      ? {
          supplier: str(w.supplier_name),
          price: num(w.quote_price),
          qty: num(w.ordered_qty),
          // siparisler: kimlik sırasıyla order_ids ile hizalı, firma + tip + no ("01 · PO006 · 24")
          orderNos: Array.isArray(w.siparisler)
            ? w.siparisler.map((x) => { const o = obj(x) ?? {}; return [str(o.firma_adi) ?? str(o.firma_kodu), str(o.siparis_tipi_adi) ?? str(o.siparis_tipi), str(o.order_no)].filter(Boolean).join(' · ') })
            : Array.isArray(w.order_nos) ? w.order_nos.map(str).filter((x): x is string => x !== null) : [],
          orderIds: Array.isArray(w.siparisler)
            ? w.siparisler.map((x) => num(obj(x)?.id)).filter((x): x is number => x !== null)
            : Array.isArray(w.order_ids) ? w.order_ids.map(num).filter((x): x is number => x !== null) : [],
          orderTesis: Array.isArray(w.siparisler)
            ? w.siparisler.flatMap((x) => { const o = obj(x); return num(o?.id) === null ? [] : [o && 'tesis' in o ? str(o.tesis) : undefined] })
            : [],
        }
      : null,
    overpaid: num(r.overpaid),
    status: str(r.overpaid_status) ?? 'no_comparable_quote',
    lastDate: str(r.last_quote_date),
    kuralHaric: r.kural_haric === true,
    kuralId: num(r.kural_id),
    bagli: arr(r.bagli_siparisler)
      .map((x) => ({ id: num(x.id), no: str(x.order_no) }))
      .filter((x): x is { id: number; no: string | null } => x.id !== null),
  }
}

/** Tur 81-B: sunucu kuralının ekran metni (quotes.py DÜRÜSTLÜK) */
const FAZLA_ODENEN_KURALI = '(seçilen teklif − rakiplerin en ucuz teklifi) × sipariş miktarı; seçilen tedarikçinin kendi teklifleri rakip sayılmaz'

/** Satırın GERÇEK durumu (Mesaj 3 r3 düzeltme 1): "karşılaştırıldı" yalnız hesaplanan satırda. */
export function groupState(g: Pick<Group, 'status' | 'overpaid'>): { kind: 'uyari' | 'gercek-sifir' | 'veri-yok'; text: string } {
  if (g.status === 'computed' && g.overpaid !== null) return g.overpaid > 0 ? { kind: 'uyari', text: 'fark var' } : { kind: 'gercek-sifir', text: 'en ucuz seçildi' }
  return { kind: 'veri-yok', text: `hesaplanmaz · ${neden(g.status)}` }
}

export interface QuoteSummary {
  totalGroups: number | null
  noCompetition: number | null
  /** en az 2 teklifli (karşılaştırılabilir) grup */
  withCompetition: number | null
  /** fazla ödenen hesaplandı ve > 0 = "Fark var" durum süzgeciyle aynı küme */
  overpaidPositive: number | null
  /** siparişe bağlanamayan grup (link_status no_order) */
  noOrder: number | null
  mixedCurrency: number | null
  computed: number | null
  overpaidByCur: { currency: string; value: number }[]
  notComputed: { reason: string; count: number }[]
  quotesTotal: number | null
  quotesUsed: number | null
  /** Tur 79: kapsam dışı evrak tipine bağlı olduğu için hiçbir gruba girmeyen teklif satırı (sunucu dayanağı) */
  evrakDusenTeklif?: number | null
  /** Tur 79: kararı belli gruplardaki kaybeden satır ve grup sayısı (`kaybeden_var` süzgeciyle aynı küme) */
  kaybedenTeklif?: number | null
  kaybedenGrup?: number | null
  excluded: { reason: string; count: number }[]
  topProducts: { currency: string; name: string | null; code: string | null; overpaid: number | null; groups: number | null }[]
  /** Tur 10 T10B2: gerçekleşen tasarruf — Özet ek ucunun `tasarruf` bloğu (aynı fonksiyon); istenmediyse null */
  tasarruf: GerceklesenTasarruf | null
  /** EK-H4: KPI şeridinin kalıcı kural kapsamı (`basis.kalici_kural`, `liste_farki` dahil); kural yoksa null */
  kaliciKural: KaliciKural | null
}

export interface GerceklesenTasarruf {
  durum: string | null
  neden: string | null
  tl: { tutar: number | null; kalem: number | null; urun: number | null } | null
  doviz: { currency: string; tutar: number | null; kalem: number | null }[]
  eslesen: number | null
  kural: string | null
}

function parseTasarruf(raw: unknown): GerceklesenTasarruf | null {
  const t = obj(raw)
  if (!t) return null
  const tl = obj(t.try)
  return {
    durum: str(t.durum),
    neden: str(t.neden),
    tl: tl ? { tutar: num(tl.tutar), kalem: num(tl.kalem), urun: num(tl.urun) } : null,
    doviz: arr(t.doviz).map((d) => ({ currency: str(d.currency) ?? '?', tutar: num(d.tutar), kalem: num(d.kalem) })),
    eslesen: num(t.eslesen_kalem),
    kural: str(t.kural),
  }
}

export function parseSummary(raw: unknown): QuoteSummary | null {
  const o = obj(raw)
  if (!o) return null
  const b = obj(o.basis) ?? {}
  const pairs = (v: unknown) =>
    Object.entries(obj(v) ?? {})
      .map(([k, x]) => ({ k, v: num(x) }))
      .filter((p): p is { k: string; v: number } => p.v !== null)
  const tops = Object.entries(obj(o.top_overpaid_products) ?? {}).flatMap(([cur, list]) =>
    arr(list).map((p) => ({ currency: cur, name: str(p.product_name), code: str(p.product_code), overpaid: num(p.overpaid), groups: num(p.groups) })),
  )
  return {
    totalGroups: num(o.total_groups),
    noCompetition: num(o.groups_no_competition),
    withCompetition: num(o.groups_with_competition),
    overpaidPositive: num(o.groups_overpaid_positive),
    noOrder: num(o.groups_no_order),
    mixedCurrency: num(o.groups_mixed_currency),
    computed: num(b.groups_overpaid_computed),
    overpaidByCur: pairs(o.overpaid_by_currency).map((p) => ({ currency: p.k, value: p.v })).sort((a, b) => b.value - a.value),
    notComputed: pairs(b.overpaid_not_computed).map((p) => ({ reason: p.k, count: p.v })).sort((a, b) => b.count - a.count),
    quotesTotal: num(b.quotes_total),
    quotesUsed: num(b.quotes_used),
    kaybedenTeklif: num(o.kaybeden_teklif),
    kaybedenGrup: num(o.kaybeden_grup),
    evrakDusenTeklif: num(obj(b.evrak_kapsami)?.dusen_teklif),
    excluded: pairs(b.excluded_quotes).map((p) => ({ reason: p.k, count: p.v })).filter((p) => p.count > 0),
    topProducts: tops,
    tasarruf: parseTasarruf(o.gerceklesen_tasarruf),
    kaliciKural: kaliciKuralOku(b),
  }
}

/** Tur 91-G: dar sütunda rozet "…" ile kesilmez, kendi içinde sarar — bölünmez boşluk sayesinde yalnız ayraçtan
 *  ("Kaybeden ·" / "en düşük"), "en" tek başına alt satıra düşmez. */
const KAYBEDEN_EN_DUSUK ='Kaybeden · en düşük'

const EXCL: Record<string, string> = {
  no_req_no: 'talep numarası yok',
  no_supplier: 'tedarikçisi yok',
  no_price: 'fiyatı yok',
  no_currency: 'para birimi yok',
  other_currency: 'başka para biriminde; kuru bulunamadı, kıyaslanmaz',
}

const money = (v: number | null, cur: string | null) => (v === null ? null : `${cur ?? ''} ${fmtInt(v)}`.trim())

/**
 * E5: birim fiyat yan yana okunan değerlerle AYNI ve GEREKLİ basamakla yazılır (4,60 ≠ 4,63).
 * Tam sayıya yuvarlanınca "en ucuz 5 = seçilen 5" görünüp fark çıkması yalan olurdu.
 */
export function priceText(v: number | null, peers: readonly (number | null | undefined)[]): string | null {
  return v === null ? null : fmtAnlamli(v, neededDigits([v, ...peers]))
}

/** Teklif grubu durum sekmeleri → API `status` (app/routers/quotes.py STATUS_FILTERS). */
export const TEKLIF_SEKME = [
  { key: 'tum', label: 'Tümü' },
  { key: 'fark_var', label: 'Fark var' },
  { key: 'fark_yok', label: 'En ucuz seçildi' },
  { key: 'rekabet_yok', label: 'Rekabet yok' },
  { key: 'karisik', label: 'Karışık para birimi' },
  { key: 'hesaplanamayan', label: 'Hesaplanamayan' },
  { key: 'kaybeden_var', label: 'Kaybedenler' },
] as const
export type TeklifSekme = (typeof TEKLIF_SEKME)[number]['key']
export function parseTeklifSekme(v: string | null): TeklifSekme {
  return TEKLIF_SEKME.some((t) => t.key === v) ? (v as TeklifSekme) : 'tum'
}

// ── Tasarruf bulucu (/api/quotes/savings) ───────────────────────────────────

export interface SavingRow {
  productId: number | null
  code: string | null
  name: string | null
  currency: string
  items: number | null
  orders: number | null
  quantity: number | null
  /** Tur 41 B: miktarın birimi; birim karışık/bilinmiyorsa quantity null + quantityReason */
  unit: string | null
  quantityReason: string | null
  actual: number | null
  cheapest: number | null
  saving: number | null
  itemsWithSaving: number | null
  minQuote: number | null
  /** Tur 91-B: rakip en ucuz TL karşılığıyla çevrildiyse orijinal fiyat/para birimi ve kur notu; değilse null */
  minQuoteHam: number | null
  minQuoteHamPb: string | null
  minQuoteKurNotu: string | null
}
export interface SavingCur {
  currency: string
  products: number | null
  items: number | null
  saving: number | null
  itemsWithSaving: number | null
}
export interface Savings {
  total: number | null
  rows: SavingRow[]
  /** para birimi başına TAM toplam — kur çevrilmez, birbirine EKLENMEZ */
  byCur: SavingCur[]
  /** Tur 17 H7: "Tasarruf fırsatı" TL tutarı (siparişin kuruyla) — Bulgular ile AYNI sayı; kur yok kalem hariç, sayılır */
  toplamTry: { tutar: number | null; kalem: number | null; kurYok: number | null } | null
  tanim: string | null
  paraBirimi: string | null
  windowDays: number | null
  itemsTotal: number | null
  matched: number | null
  matchedTalep: number | null
  /** yalnız pencerede teklifi olan kalem (olası teklif; eşleşme değil) — basis.olasi_teklif.kalem */
  olasiKalem: number | null
  withSaving: number | null
  atMin: number | null
  /** Tur 81: rakip teklifi olmayan kalem (tasarrufu 0 değil, hesaplanmadı) — basis.rakipsiz_kalem */
  rakipsizKalem: number | null
  excluded: { reason: string; text: string; count: number }[]
  /** Tur 63-I (Mesaj 41 G): kalıcı hariç tutma kuralı kapsam bloğu (`basis.kalici_kural`); kural yoksa null */
  kaliciKural: KaliciKural | null
}

export function parseSavings(raw: unknown): Savings | null {
  const o = obj(raw)
  if (!o) return null
  const b = obj(o.basis) ?? {}
  const reasons = obj(b.excluded_reasons) ?? {}
  const mb = obj(b.matched_by)
  return {
    total: num(o.total),
    rows: arr(o.data)
      .map((r): SavingRow | null => {
        const currency = str(r.currency)
        if (!currency) return null
        return {
          productId: num(r.product_id),
          code: str(r.product_code),
          name: str(r.product_name),
          currency,
          items: num(r.items),
          orders: num(r.orders),
          quantity: num(r.quantity),
          unit: str(r.unit),
          quantityReason: str(r.quantity_reason),
          actual: num(r.actual_amount),
          cheapest: num(r.cheapest_amount),
          saving: num(r.saving),
          itemsWithSaving: num(r.items_with_saving),
          minQuote: num(r.min_quote_price),
          minQuoteHam: num(r.min_quote_ham_fiyat),
          minQuoteHamPb: str(r.min_quote_ham_pb),
          minQuoteKurNotu: str(r.min_quote_kur_notu),
        }
      })
      .filter((x): x is SavingRow => x !== null),
    byCur: Object.entries(obj(o.totals_by_currency) ?? {})
      .map(([currency, v]) => {
        const t = obj(v)
        return { currency, products: num(t?.products), items: num(t?.items), saving: num(t?.saving), itemsWithSaving: num(t?.items_with_saving) }
      })
      .sort((a, b) => (b.saving ?? -1) - (a.saving ?? -1)),
    toplamTry: obj(o.toplam_try) ? { tutar: num(obj(o.toplam_try)?.tutar), kalem: num(obj(o.toplam_try)?.kalem), kurYok: num(obj(o.toplam_try)?.kur_yok) } : null,
    tanim: str(b.tanim),
    paraBirimi: str(b.para_birimi),
    windowDays: num(b.window_days),
    itemsTotal: num(b.items_total),
    matched: num(b.items_matched),
    matchedTalep: num(mb?.talep),
    olasiKalem: num(obj(b.olasi_teklif)?.kalem),
    withSaving: num(b.items_with_saving),
    atMin: num(b.already_at_or_below_min),
    rakipsizKalem: num(b.rakipsiz_kalem),
    excluded: Object.entries(obj(b.excluded) ?? {})
      .map(([reason, c]) => ({ reason, text: str(reasons[reason]) ?? reason, count: num(c) ?? 0 }))
      .filter((e) => e.count > 0)
      .sort((a, b) => b.count - a.count),
    kaliciKural: kaliciKuralOku(b),
  }
}

/** Fazla ödenen tutarlar PARA BİRİMİ BAŞINA ayrı yazılır, toplanmaz. */
export function buildTeklifSentence(s: QuoteSummary): SentencePart[] {
  const parts: SentencePart[] = []
  if (s.computed === null) return parts
  parts.push({ text: fmtInt(s.computed) ?? '', mono: true, title: 'Karşılaştırılan grup', detail: `Seçilen teklifin rakiplerin en ucuzuyla kıyaslanabildiği gruplar; ${fmtInt(s.totalGroups) ?? '—'} grubun ${fmtPct(s.totalGroups ? ((s.computed ?? 0) / s.totalGroups) * 100 : null) ?? '—'}’i.` }, ' grupta seçilen teklif en ucuzla karşılaştırılabildi')
  const pos = s.overpaidByCur.filter((c) => c.value > 0)
  if (pos.length) {
    parts.push('; en ucuzun seçilmediği yerlerde fark ')
    pos.forEach((c, i) => {
      if (i > 0) parts.push(i === pos.length - 1 ? ' ve ' : ', ')
      parts.push({ text: money(c.value, c.currency) ?? '', mono: true, tone: 'uyari', title: `Fazla ödenen · ${c.currency}`, detail: `${FAZLA_ODENEN_KURALI}; yalnız hesaplanan gruplarda. Para birimleri toplanmaz.` })
    })
  } else {
    parts.push('; hesaplanan gruplarda en ucuz teklif seçilmiş')
  }
  parts.push('.')
  const top = s.topProducts[0]
  if (top && top.overpaid !== null) {
    parts.push(' En çok fark biriken ürün: ', { text: top.name ?? top.code ?? '—', title: 'Ürün · fark', detail: `${fmtInt(top.groups) ?? '—'} grupta toplam ${money(top.overpaid, top.currency)}.` }, ` (${money(top.overpaid, top.currency)}).`)
  }
  return parts
}

// ── KPI şeridi (Tur 10 T10B · mesaj10 N1) — `/api/quotes/summary` ─────────────────────────────────────────

export function teklifKartlari(o: {
  s: QuoteSummary | null
  loading: boolean
  farkEtkin: boolean
  onFark: () => void
  kaybedenEtkin?: boolean
  onKaybeden?: () => void
  lock: ReactNode
}): KpiCardProps[] {
  const { s, loading } = o
  const pay = s && s.withCompetition !== null && s.totalGroups ? (s.withCompetition / s.totalGroups) * 100 : null
  const tl = s?.overpaidByCur.find((c) => c.currency === 'TL' || c.currency === 'TRY') ?? null
  const diger = (s?.overpaidByCur.filter((c) => c !== tl && c.value > 0).length ?? 0)
  const farkMetni = tl && tl.value > 0 ? `${fmtAmount(tl.value)} ${tl.currency} fark${diger ? ` · +${diger} para birimi` : ''}` : diger ? `${diger} para biriminde fark` : 'fark yok'
  return [
    {
      id: 'grup',
      label: 'Teklif grubu',
      value: fmtInt(s?.totalGroups),
      unit: 'grup',
      context: s?.evrakDusenTeklif ? `firma + talep no + ürün · ${fmtInt(s.evrakDusenTeklif)} teklif kapsam dışı evrak tipine bağlı olduğu için grupta yok` : 'firma + talep no + ürün',
      loading,
    },
    {
      id: 'rekabet',
      label: 'En az 2 teklifli',
      value: fmtInt(s?.withCompetition),
      unit: 'grup',
      context: pay !== null ? `${fmtPct(pay)} · karşılaştırılabilir` : undefined,
      visual: { kind: 'share', ratio: pay !== null ? pay / 100 : null, label: 'en az 2 teklifli grup payı' },
      loading,
    },
    // KAPI karar 5 (T10B2): Özet "Ortalama teklife göre fark" ile aynı fonksiyon; TL ve döviz ayrı (kur çevrilmez)
    tasarrufKarti(s?.tasarruf ?? null, loading),
    {
      id: 'en-ucuz-secilmedi',
      label: 'En ucuz seçilmedi · grup', // birim başlıkta: Bulgular'daki "En ucuz teklif seçilmedi" KALEM sayar (T12B)
      value: fmtInt(s?.overpaidPositive),
      unit: 'grup',
      context: s ? `${farkMetni} · para birimleri toplanmaz` : undefined,
      critical: (s?.overpaidPositive ?? 0) > 0,
      filter: { active: o.farkEtkin, onToggle: o.onFark, hint: 'tabloyu en ucuzun seçilmediği gruplara süzer' },
      loading,
    },
    {
      id: 'kaybeden-teklif',
      label: 'Kaybeden teklif',
      value: fmtInt(s?.kaybedenTeklif),
      unit: 'teklif',
      context: s?.kaybedenGrup != null ? `${fmtInt(s.kaybedenGrup)} grupta · kararı belli gruplar` : undefined,
      filter: o.onKaybeden ? { active: !!o.kaybedenEtkin, onToggle: o.onKaybeden, hint: 'tabloyu kaybeden teklifi olan gruplara süzer' } : undefined,
      loading,
    },
    { id: 'baglanamadi', label: 'Siparişe bağlanamadı', value: fmtInt(s?.noOrder), unit: 'grup', context: 'teklif var, sipariş eşleşmedi', loading },
    { id: 'red-nedeni', label: 'Red nedeni', state: 'kilitli', lock: o.lock },
  ]
}

/** "Ortalama teklife göre fark" kartı (eski ad Gerçekleşen tasarruf): TL tutarı değer; döviz tutarları bağlam satırında ayrı (toplanmaz). Hesaplanmadıysa neden. */
export function tasarrufKarti(t: GerceklesenTasarruf | null, loading: boolean): KpiCardProps {
  // Tur 17 H7: eksi olabilen bu ölçü "tasarruf" adını taşımaz; "tasarruf" yalnız en ucuz teklife göre fırsattır
  const base = { id: 'gerceklesen-tasarruf', label: 'Ortalama teklife göre fark' }
  if (t && t.durum !== 'hesaplandi') return { ...base, state: 'veri-yok', reason: t.neden ?? 'hesaplanamadı' }
  const doviz = (t?.doviz ?? []).filter((d) => d.tutar !== null)
  const dovizMetni = doviz.map((d) => `${fmtAmount(d.tutar)} ${d.currency}`).join(' · ')
  const [ilk, ...kalan] = doviz
  if (t && !t.tl && ilk) {
    return { ...base, value: fmtAmount(ilk.tutar), unit: ilk.currency, context: `${fmtInt(ilk.kalem)} kalem${kalan.length ? ` · ${kalan.map((d) => `${fmtAmount(d.tutar)} ${d.currency}`).join(' · ')}` : ''}`, loading }
  }
  return {
    ...base,
    value: t ? fmtAmount(t.tl?.tutar) : null,
    unit: 'TL',
    context: t ? `${fmtInt(t.tl?.kalem) ?? '—'} kalem${dovizMetni ? ` · ${dovizMetni}` : ''} · ortalama teklife göre` : undefined,
    loading,
  }
}

// ── Ekran ──────────────────────────────────────────────────────────────────

const SORT_KEYS: Record<string, string> = { fark: 'overpaid', yayilim: 'spread_pct', teklif: 'quote_count', urun: 'product_code', ucuz: 'min_price', tarih: 'last_quote_date' }
const PAGE = 200

/**
 * Mesaj 30 (G1): Teklifler › Grup karşılaştırma katalog kipi. Sayfanın zengin sütunları katalog sütunlarına bağlanır
 * (Seçilen, Fazla ödenen, Durum yerel); varsayılan görünüm eski tabloyla aynı. Eski sıralama anahtarı ↔ katalog
 * anahtarı aynı `sort_by`'a gider.
 */
const GRUP_ESKI_KATALOG: Record<string, string> = { urun: 'product_name', teklif: 'quote_count', ucuz: 'min_price', secilen: 'yerel_secilen', yayilim: 'spread_pct', fark: 'yerel_fark', durum: 'yerel_durum' }
const GRUP_KATALOG_ESKI: Record<string, string> = Object.fromEntries(Object.entries(GRUP_ESKI_KATALOG).map(([a, b]) => [b, a]))
export const GRUP_YEREL: YerelSutun[] = [
  { anahtar: 'yerel_secilen', ad: 'Seçilen', tur: 'sayi', grup: 'tutar', kural: 'kazanan (siparişe dönen) teklifin fiyatı' },
  { anahtar: 'yerel_fark', ad: 'Fazla ödenen', tur: 'sayi', siralanir: true, grup: 'tutar', kural: `${FAZLA_ODENEN_KURALI}; grubun para biriminde` },
  { anahtar: 'yerel_durum', ad: 'Durum', tur: 'durum' },
]
export const GRUP_VARSAYILAN = ['product_name', 'tesis', 'teklif_verenler', 'secilen_tedarikci', 'quote_count', 'min_price', 'yerel_secilen', 'spread_pct', 'yerel_fark', 'yerel_durum']
/** Grup sıralaması → liste ucu: eski `sort_by` (iki kipte aynı) ya da katalog `siralama`. */
export function grupSiralamasi(sort: SortState, katalog: Parameters<typeof sunucuSiralamasi>[0]): { sort_by: string; sort_dir: 'asc' | 'desc'; siralama?: string } {
  const eski = sort ? (SORT_KEYS[sort.key] ?? SORT_KEYS[GRUP_KATALOG_ESKI[sort.key] ?? '']) : undefined
  if (sort && eski) return { sort_by: eski, sort_dir: sort.dir }
  const s = sunucuSiralamasi(katalog, sort)
  // `siralama` sunucuda sort_by/sort_dir'i ezer; Excel ile liste aynı parametreyi taşır
  return s ? { sort_by: 'overpaid', sort_dir: sort?.dir ?? 'desc', siralama: s } : { sort_by: 'overpaid', sort_dir: 'desc' }
}

/** Tasarruf fırsatı tablosu (katalog `tasarruf`, satır = ürün × para birimi). */
const TAS_ESKI_KATALOG: Record<string, string> = { urun: 'product_name', kalem: 'items', miktar: 'quantity', enucuz: 'min_quote_price', tasarruf: 'saving' }
export const TAS_VARSAYILAN = ['product_name', 'items', 'quantity', 'min_quote_price', 'saving']
const tasarrufAnahtari = (id: unknown, code: unknown, cur: unknown) => `${typeof id === 'number' ? id : String(code ?? '')}-${String(cur ?? '')}`
export type TasarrufSatiri = SavingRow & { ham: Record<string, unknown> }
export function tasarrufSayfasi(raw: unknown): (Omit<Savings, 'rows'> & { rows: TasarrufSatiri[]; tabloOzet: TabloOzeti | null; atanmamisGizli: boolean }) | null {
  const p = parseSavings(raw)
  if (!p) return null
  const ham = hamSatirlar(raw, (r) => tasarrufAnahtari(r.product_id, r.product_code, r.currency))
  const o = raw && typeof raw === 'object' ? (raw as Record<string, unknown>) : {}
  return {
    ...p,
    rows: p.rows.map((r) => ({ ...r, ham: ham.get(tasarrufAnahtari(r.productId, r.code, r.currency)) ?? {} })),
    tabloOzet: parseTabloOzeti(o.tablo_ozet),
    atanmamisGizli: obj(o.basis)?.atanmamis_gizli === true,
  }
}

export function TekliflerPage() {
  // Sütun bazlı veri yetkisi (Tur 5 F): kural varken teklif hiç görünmez — sessiz "0 teklif" yerine dürüst durum
  const kapsamDisi = useKapsamDisi('teklif')
  if (kapsamDisi)
    return (
      <PageFrame density="liste" kabuk={false} className="page dui-listpage dui-listpage--pano" baslik="Teklifler" testId="teklifler-kapsam-disi">
        <VeriYetkisiKapsamDisi tur="teklif" alanlar={kapsamDisi} />
      </PageFrame>
    )
  return <TekliflerIcerik />
}

/** Teklifler üst sekmeleri (mesaj10 N3): Grup karşılaştırma · Tasarruf — her biri kendi bulgu satırı ve listesiyle. */
export const TEKLIF_UST_SEKME = [
  { key: 'grup', label: 'Grup karşılaştırma' },
  { key: 'tasarruf', label: 'Tasarruf fırsatı' },
] as const
export type TeklifUstSekme = (typeof TEKLIF_UST_SEKME)[number]['key']
const SAVING_PAGE = 50

function TekliflerIcerik() {
  const [tabloSayfasi, setTabloSayfasi] = useListeSayfasi()
  const { apiQuery } = useFilters()
  const firmaAdi = useKodAdiKisa()      // Tur 38: grup firması Kod sözlüğü adıyla (yoksa kod)
  const { open } = useDrawerStack()
  const [sp, setSp] = useSearchParams()
  const grup = sp.get('grup')
  const ust: TeklifUstSekme = sp.get('sekme') === 'tasarruf' ? 'tasarruf' : 'grup'
  const sekme = parseTeklifSekme(sp.get('durum'))
  const pb = sp.get('pb') || null
  const { caps } = useCaps()
  const [sort, setSort] = useState<SortState>({ key: 'fark', dir: 'desc' })
  const [tasSort, setTasSort] = useState<SortState>(null)
  // Mesaj 30 (G1): iki tablonun kataloğu; adres (`tf`, `sutunlar`, `tg`) etkin sekmenin tablosuna aittir — sekme
  // değişince temizlenir (setUst)
  const gKatalogHam = useTabloKatalogu('teklifler', apiQuery)
  const gKatalog = useMemo(() => (gKatalogHam ? katalogVarsayilani(katalogaYerelSutunlar(gKatalogHam, GRUP_YEREL), GRUP_VARSAYILAN) : null), [gKatalogHam])
  const tKatalogHam = useTabloKatalogu('tasarruf', apiQuery)
  const tKatalog = useMemo(() => (tKatalogHam ? katalogVarsayilani(tKatalogHam, TAS_VARSAYILAN) : null), [tKatalogHam])
  const gAdres = useTabloAdresi(ust === 'grup' ? gKatalog : null)
  const tAdres = useTabloAdresi(ust === 'tasarruf' ? tKatalog : null)
  const gTf = ust === 'grup' && gKatalog && gAdres.tf.length ? gAdres.tf : undefined
  const tTf = ust === 'tasarruf' && tKatalog && tAdres.tf.length ? tAdres.tf : undefined
  const { genislikler: gGenislik, onResize: gGenislikYaz } = useSutunGenislik('teklifler')
  const { genislikler: tGenislik, onResize: tGenislikYaz } = useSutunGenislik('tasarruf')
  // Tur 33-A: Ara ekranı "tümünü gör" / teklif sonucu ?ara= ile gelir. Tur 64-A: ortak tablo araması — URL `ara` tek
  // kaynak (yenilenince kalır); sunucuya giden = son GEÇERLİ yazım (Tur 35-A sınırını aşan yazım gönderilmez)
  const arama = useTabloArama('ara', { gecerli: (q) => !aramaSiniriMetni(q) })
  const search = arama.taslak
  const aranan = arama.deger
  const [tCur, setTCur] = useState<string | null>(null)
  const sumQ = useApiGet('/api/quotes/summary', { query: { ...apiQuery, tasarruf: true } })
  const listFilter = { ...apiQuery, status: sekme === 'tum' ? undefined : sekme, currency: pb ?? undefined }
  const listQuery = { ...listFilter, ...grupSiralamasi(sort, gKatalogHam), search: aranan.trim() || undefined, tf: gTf }
  // Sunucu sayfalaması: süzgeç/durum/sıralama/arama sorgu anahtarında → biri değişince (çip kaldırma dahil) liste BAŞA döner
  const listQ = useInfiniteQuery({
    queryKey: ['quote-groups', listQuery],
    initialPageParam: 1,
    queryFn: async ({ pageParam, signal }) => obj(await apiGet('/api/quotes/comparisons', { query: { ...listQuery, page: pageParam, page_size: PAGE } }, signal)),
    getNextPageParam: (last, pages) => {
      const loaded = pages.reduce((n, p) => n + arr(p?.data).length, 0)
      const t = num(last?.total)
      return t !== null && loaded < t && arr(last?.data).length > 0 ? pages.length + 1 : undefined
    },
  })
  // Tur 65-A: Tasarruf sekmesi de aynı tablo aramasını (URL `ara`) sunucuya verir — liste ve Excel aynı süzülür
  const tasQuery = { ...apiQuery, currency: tCur ?? undefined, tf: tTf, siralama: sunucuSiralamasi(tKatalogHam, tasSort), search: aranan.trim() || undefined }
  const tasQ = useInfiniteQuery({
    queryKey: ['quote-savings', tasQuery],
    initialPageParam: 0,
    queryFn: async ({ pageParam, signal }) => tasarrufSayfasi(await apiGet('/api/quotes/savings', { query: { ...tasQuery, limit: SAVING_PAGE, offset: pageParam } }, signal)),
    getNextPageParam: (last, pages) => {
      const loaded = pages.reduce((n, p) => n + (p?.rows.length ?? 0), 0)
      return last && last.total !== null && loaded < last.total && last.rows.length > 0 ? loaded : undefined
    },
  })
  const exportUrl = buildUrl('/api/export/quotes.xlsx', null, {
    ...listFilter,
    sort_by: listQuery.sort_by,
    sort_dir: listQuery.sort_dir,
    search: listQuery.search,
    ...(gKatalog ? { tf: gTf, siralama: listQuery.siralama, sutunlar: excelSutunlari(gAdres.sutunlar, gKatalogHam) } : {}),
  })
  const s = sumQ.data !== undefined ? parseSummary(sumQ.data) : null
  const ilk = listQ.data?.pages[0] ?? null
  const groups = (listQ.data?.pages ?? [])
    .flatMap((p) =>
      arr(p?.data).map((r) => {
        const g = parseGroup(r)
        return g ? { ...g, ham: r as Record<string, unknown> } : null
      }),
    )
    .filter((g): g is Group & { ham: Record<string, unknown> } => g !== null)
  const total = num(ilk?.total)
  const listeKurali = kaliciKuralOku(obj(ilk)?.basis)
  const sv = tasQ.data?.pages[0] ?? null
  const tasRows = (tasQ.data?.pages ?? []).flatMap((p) => p?.rows ?? [])
  const gOzet = gKatalog ? parseTabloOzeti(obj(ilk)?.tablo_ozet) : null
  const currencies = [...new Set([...(s?.overpaidByCur.map((c) => c.currency) ?? []), ...(pb ? [pb] : [])])].sort()

  const setParam = (key: string, v: string | null) =>
    setSp((prev) => {
      const n = new URLSearchParams(prev)
      if (v) n.set(key, v)
      else n.delete(key)
      return n
    })
  const setGrup = (k: string | null) => setParam('grup', k)
  // Panel sanal pencereden çıkınca bağlantısı kopar: "Aynı talep" açık durumu burada, satır anahtarıyla durur
  const [digerAcikGruplar, setDigerAcikGruplar] = useState<ReadonlySet<string>>(() => new Set<string>())
  const digerDegistir = (k: string) => setDigerAcikGruplar((a) => {
    const y = new Set(a)
    if (!y.delete(k)) y.add(k)
    return y
  })
  const teklifPaneli = (g: { key: string }) => <TeklifPaneli groupKey={g.key} onAyrinti={setGrup} digerAcik={digerAcikGruplar.has(g.key)} onDiger={digerDegistir} />

  const cols: Column<Group>[] = [
    {
      key: 'urun', tur: 'metin',
      header: 'Ürün',
      cell: (g) => (
        <CellStack
          title={[g.productName, g.productCode, g.company && `${firmaAdi('firma_kodu', g.company)} (${g.company})`].filter(Boolean).join(' · ')}
          primary={g.productName ?? <NoData />}
          secondary={[g.productCode, firmaAdi('firma_kodu', g.company)].filter(Boolean).join(' · ') || undefined}
        />
      ),
      width: 'minmax(200px, 3fr)',
      phoneSlot: 'title',
    },
    { key: 'teklif', header: 'Teklif', tur: 'sayi', cell: (g) => fmtInt(g.quotes) ?? <NoData />, priority: 2 },
    { key: 'ucuz', header: 'En ucuz', tur: 'tutar', cell: (g) => priceText(g.min, [g.winner?.price, g.max]) ?? '—', priority: 2 },
    { key: 'secilen', header: 'Seçilen', tur: 'tutar', cell: (g) => priceText(g.winner?.price ?? null, [g.min, g.max]) ?? '—' },
    { key: 'yayilim', header: 'Yayılım', tur: 'sayi', cell: (g) => fmtPct(g.spread) ?? '—', priority: 3 },
    {
      key: 'fark',
      header: 'Fazla ödenen',
      info: FAZLA_ODENEN_KURALI,
      cell: (g) => (g.status === 'computed' && g.overpaid !== null ? `${g.currency ?? ''} ${fmtSigned(g.overpaid, 0)}` : `${g.currency ?? ''} hesaplanmaz`),
      tur: 'sayi',
      width: '140px',
      mono: true,
      phoneSlot: 'value',
    },
    {
      key: 'durum', tur: 'durum',
      header: 'Durum',
      cell: (g) => {
        const st = groupState(g)
        return (
          <>
            <StatusBadge kind={st.kind}>{st.text}</StatusBadge>
            {g.kuralHaric && (
              <>
                {' '}
                <KuralIsareti kuralId={g.kuralId} kk={listeKurali} testId="teklif-kural-isareti" />
              </>
            )}
          </>
        )
      },
      width: 'minmax(170px, 1.5fr)',
      phoneSlot: 'badge',
    },
  ]
  const tasCols: Column<SavingRow>[] = [
    {
      key: 'urun', tur: 'metin',
      header: 'Ürün',
      cell: (r) => (
        <CellStack title={[r.name, r.code].filter(Boolean).join(' · ')} primary={r.name ?? r.code ?? <NoData />} secondary={r.code ?? undefined} />
      ),
      width: 'minmax(220px, 3fr)',
      phoneSlot: 'title',
    },
    { key: 'kalem', header: 'Kalem', tur: 'sayi', cell: (r) => (r.items === null ? <NoData /> : `${fmtInt(r.itemsWithSaving) ?? '—'} / ${fmtInt(r.items)}`), priority: 2 },
    // Tur 41 B: birim bazında — farklı birimler toplanmaz (boş + neden ipucunda)
    { key: 'miktar', header: 'Miktar', tur: 'sayi', cell: (r) => (r.quantity === null ? <span title={miktarNedenMetni(r.quantityReason) ?? undefined}><NoData /></span> : `${fmtSayi(r.quantity) ?? ''}${r.unit ? ` ${r.unit}` : ''}`), priority: 3 },
    { key: 'enucuz', header: 'Rakip en ucuz', info: 'Rakip en ucuz teklif', tur: 'tutar', cell: (r) => (r.minQuote === null ? <NoData /> : hamEkli(`${r.currency} ${priceText(r.minQuote, [])}`, r.minQuoteHam, r.minQuoteHamPb, r.minQuoteKurNotu)), priority: 2 },
    { key: 'tasarruf', header: 'Tasarruf', tur: 'tutar', cell: (r) => (r.saving === null ? <NoData /> : `${r.currency} ${fmtInt(r.saving)}`), phoneSlot: 'value' },
  ]
  const me = useContext(MeContext)
  const sortable = new Set(Object.keys(SORT_KEYS))
  const sortedCols = cols.map((c) => (sortable.has(c.key) ? { ...c, sortValue: () => null } : c))

  // Durum süzgeci çipi "Etkin süzgeç" satırında (T10B2) — kart ("En ucuz seçilmedi") ya da "⋯" menüsündeki durum
  const durumAdi = sekme === 'fark_var' ? 'En ucuz seçilmedi · grup' : sekme === 'tum' ? null : (TEKLIF_SEKME.find((t) => t.key === sekme)?.label ?? null)
  useSayfaCipi('teklif-durum', 'Durum', ust === 'grup' ? durumAdi : null, ['durum'])
  const kilitli = findAnalysis(caps, 'teklif_karsilastirma')?.status === 'kapali'
  // Sekme değişince tablo adresi (filtre, sütunlar, görünüm) temizlenir: iki tablo ayrı katalog taşır
  const setUst = (k: TeklifUstSekme) =>
    setSp((prev) => {
      const n = new URLSearchParams(prev)
      if (k === 'tasarruf') n.set('sekme', 'tasarruf')
      else n.delete('sekme')
      for (const a of ['tf', 'sutunlar', 'tg']) n.delete(a)
      return n
    })
  // Sekme sayıları kendi biriminde: grup · tasarruf listesi satırı (ürün × para birimi)
  const grupSayi = sumQ.isPending ? '…' : s?.totalGroups != null ? `${fmtInt(s.totalGroups)} grup` : null
  const tasSayi = tasQ.isPending ? '…' : sv?.total != null ? `${fmtInt(sv.total)} satır` : null
  const ustSekmeler = TEKLIF_UST_SEKME.map((t) => ({
    key: t.key,
    label: t.label,
    count: t.key === 'grup' ? grupSayi : tasSayi,
    title: t.key === 'grup' ? 'teklif grubu = firma + talep no + ürün' : 'tasarruf listesi satırı = ürün × para birimi',
  }))
  const durumOgeleri =
    ust === 'grup' && !kilitli
      ? TEKLIF_SEKME.filter((t) => t.key !== 'tum').map((t) => ({
          key: `durum-${t.key}`,
          label: t.key === sekme ? `${t.label} (süzgeci kaldır)` : t.label,
          icon: 'filter' as const,
          onSelect: () => setParam('durum', t.key === sekme ? null : t.key),
        }))
      : undefined

  let tasCumle: string | null = null
  if (sv) {
    const pbler = sv.byCur.filter((c) => c.saving !== null).map((c) => `${c.currency} ${fmtInt(c.saving)}`).join(' · ')
    const tt = sv.toplamTry
    const tlMetni = tt && tt.tutar !== null ? `${fmtInt(tt.tutar)} TL (siparişin kuruyla${tt.kurYok ? `, kur yok ${fmtInt(tt.kurYok)} kalem hariç` : ''})` : null
    // Tur 81: rakipsiz kalemde fırsat 0 değil, hesaplanmadı; hepsi rakipsizse tutar cümlesi kurulmaz
    const rakipsizMetni = sv.rakipsizKalem ? `${fmtInt(sv.rakipsizKalem)} kalemde rakip teklifi yok, fırsat hesaplanmadı.` : null
    tasCumle = !sv.byCur.length
      ? 'Bu seçimde teklifle eşleşen kalem yok — tasarruf 0 değil, hesaplanamadı.'
      : [
          pbler ? `${fmtInt(sv.withSaving) ?? '—'} kalemde rakiplerin en ucuz teklifiyle alınsaydı tasarruf fırsatı${tlMetni ? ` ${tlMetni}` : ''} · para birimi başına: ${pbler}.` : null,
          rakipsizMetni,
        ].filter(Boolean).join(' ') || null
  }

  const gorunenGrup = useMemo(() => groups.map((g) => g.key), [groups])
  const secim = useSecim('teklifler', { tur: 'teklif', sayfaAdi: 'Teklifler', gorunenler: gorunenGrup })
  // Seçili grup Excel'i süzgeçten bağımsız (Tur 18E2): yalnız grup anahtarları + sıralama
  const secimUrl = teklifSecimExcelUrl(secim.ids, { sort_by: listQuery.sort_by, sort_dir: listQuery.sort_dir })
  // Tur 19B: "Seçimi kaydet" teklifte AÇIK — kayıtlı liste grup anahtarını metin olarak tutar (Teklifler › Listeler)
  const [bolum, setBolum] = useListeBolumu()
  const teklifKaydet = useSeciminKaydetEylemi('teklif', secim.ids)
  const secimEylem = [...useSecimEylemleri({ tur: 'teklif', ids: secim.ids, hedef: 'teklif', excel: secimUrl }), teklifKaydet.eylem]
  // Tasarruf sekmesi Excel'i: ekrandaki tasarruf listesiyle aynı süzgeç (yıl/firma/para birimi)
  const tasarrufUrl = buildUrl('/api/export/savings.xlsx', null, tKatalog ? { ...tasQuery, sutunlar: excelSutunlari(tAdres.sutunlar, tKatalogHam) } : tasQuery)
  const gGorunum = useTabloGorunumleri({
    tablo: 'teklifler',
    katalog: ust === 'grup' ? gKatalog : null,
    adres: gAdres,
    siralama: sort ? `${sort.key}:${sort.dir}` : null,
    setSiralama: (v) => setSort(v ? parseTabloSiralama(v, { key: 'fark', dir: 'desc' }) : { key: 'fark', dir: 'desc' }),
  })
  const tGorunum = useTabloGorunumleri({
    tablo: 'tasarruf',
    katalog: ust === 'tasarruf' ? tKatalog : null,
    adres: tAdres,
    siralama: tasSort ? `${tasSort.key}:${tasSort.dir}` : null,
    setSiralama: (v) => setTasSort(v ? parseTabloSiralama(v, { key: 'saving', dir: 'desc' }) : null),
  })
  const gKolonlar = gKatalog
    ? tabloKolonlari<Group & { ham: Record<string, unknown> }>(
        gKatalog,
        gAdres.sutunlar,
        Object.fromEntries(sortedCols.map((c) => [GRUP_ESKI_KATALOG[c.key] ?? c.key, c as unknown as Column<Group & { ham: Record<string, unknown> }>])),
        gGenislik,
      )
    : []
  const gSort: SortState = sort && gKatalog ? { key: GRUP_ESKI_KATALOG[sort.key] ?? sort.key, dir: sort.dir } : sort && !gKatalog ? { key: GRUP_KATALOG_ESKI[sort.key] ?? sort.key, dir: sort.dir } : sort
  const tKolonlar = tKatalog
    ? tabloKolonlari<TasarrufSatiri>(
        tKatalog,
        tAdres.sutunlar,
        Object.fromEntries(tasCols.map((c) => [TAS_ESKI_KATALOG[c.key] ?? c.key, c as unknown as Column<TasarrufSatiri>])),
        tGenislik,
      )
    : []
  const gorunumMenusu = (ad: string, g: ReturnType<typeof useTabloGorunumleri>) => (
    <TabloGorunumMenusu
      tabloAdi={ad}
      gorunumler={g.gorunumler}
      aktifId={g.aktifId}
      degisti={g.degisti}
      hata={g.hata}
      onAc={g.onAc}
      onKaydet={() => void g.onKaydet()}
      onYeni={g.onYeni}
      onGeriAl={g.onGeriAl}
    />
  )
  const disaAktar = useDisaAktar(
    ust === 'grup'
      ? { secimSayisi: secim.ids.length, secimUrl, listeUrl: exportUrl }
      : { secimSayisi: 0, secimUrl: null, listeUrl: tasarrufUrl },
  )
  // Mesaj 40: Excel eylem çubuğunda (çatıda değil). Tümü = süzgeçli liste; seçim varsa "Tümü / Seçili" sorulur.
  // `e` kısayolu yukarıdaki `disaAktar`ta kalır (seçim varsa seçimi indirir — Tur 18E2 tek kural).
  const daListe = useDisaAktar({ secimSayisi: 0, secimUrl: null, listeUrl: ust === 'grup' ? exportUrl : tasarrufUrl, kisayol: false })
  const excelToplam = ust === 'grup' ? total : (sv?.total ?? null)
  const excelEylemi = useExcelEylemi(daListe, {
    sayi: kapsamMetni(excelToplam, ust === 'grup' ? 'grup' : 'satır'),
    secili: ust === 'grup' ? secim.ids.length : 0,
    tumu: excelToplam,
    onKapsam: (k) => (k === 'secili' ? disaAktar.calistir() : daListe.calistir()),
    testId: ust === 'grup' ? 'teklif-excel' : 'tasarruf-excel',
  })
  const excel = kilitli ? { ...excelEylemi, kilit: 'Teklif karşılaştırması bu veride kapalı' } : excelEylemi
  const grupGovde = aramaSiniriHatasi(listQ.error) ? (
    <AramaSiniriNotu error={listQ.error} />
  ) : listQ.isError ? (
    <ErrorState title="Teklif grupları alınamadı" message={errorText(listQ.error)} code={errorCode(listQ.error)} onRetry={() => void listQ.refetch()} />
  ) : listQ.isPending ? (
    <Skeleton layout="tablo" label="Teklif grupları yükleniyor" />
  ) : gKatalog ? (
    <FiltreliTablo
      katalog={gKatalog}
      filtreler={gAdres.filtreler}
      onFiltreler={gAdres.setFiltreler}
      sutunlar={gAdres.sutunlar}
      onSutunlar={gAdres.setSutunlar}
      degerYukle={degerYukleyici('teklifler', apiQuery)}
      ozet={gOzet}
      ozetBekliyor={listQ.isFetching && !listQ.isFetchingNextPage}
      hazirSetler={HAZIR_SETLER}
      goreliEk={GORELI_EK}
      terfi={gAdres.terfi}
      terfiNotu={gAdres.terfiNotu}
      indir={gAdres.indir}
      birakilincaSay={satirSayaci('/api/quotes/comparisons', { ...listQuery, tf: undefined })}
      gorunum={gorunumMenusu('Teklif grupları', gGorunum)}
    >
      {(h) => (
        <DataTable
          rows={groups}
          columns={gKolonlar}
          rowKey={(g) => g.key}
          label="Teklif grupları"
          satirAyrinti={teklifPaneli}
          selectable
          selected={secim.secili}
          onSelectionChange={secim.tablodan}
          sort={gSort}
          onSortChange={setSort}
          height="fill"
          onSayfa={setTabloSayfasi}
          minWidth={Math.max(900, minTableWidth(gKolonlar, { selectable: true }))}
          headerExtra={h.basEki}
          headerClass={h.basSinifi}
          pinFirst
          onResize={gGenislikYaz}
          elleGenislik={gGenislik}
          onSiraDegis={gKatalog ? gAdres.setSutunlar : undefined}
          empty={<EmptyState kind={bosTuruOzetten(gOzet, gAdres.filtreler.length > 0 || !!search || sekme !== 'tum')} title={gAdres.filtreler.length ? 'Bu filtrelerle teklif grubu yok' : 'Bu seçimde teklif grubu yok'} testId="teklif-bos" />}
        />
      )}
    </FiltreliTablo>
  ) : (
    <DataTable
      rows={groups}
      columns={sortedCols}
      rowKey={(g) => g.key}
      label="Teklif grupları"
      satirAyrinti={teklifPaneli}
      selectable
      selected={secim.secili}
      onSelectionChange={secim.tablodan}
      sort={gSort}
      onSortChange={setSort}
      height="fill"
      onSayfa={setTabloSayfasi}
      minWidth={900}
      empty={<EmptyState kind={bosTuruOzetten(null, !!search || sekme !== 'tum')} title="Bu seçimde teklif grubu yok" testId="teklif-bos" />}
    />
  )
  const tasGovde = tasQ.isPending ? (
    <Skeleton layout="tablo" label="Tasarruf yükleniyor" />
  ) : tasQ.isError ? (
    <ErrorState title="Tasarruf bulucu alınamadı" message={`${errorText(tasQ.error)} — ekranda eski sayı bırakılmaz.`} code={errorCode(tasQ.error)} onRetry={() => void tasQ.refetch()} />
  ) : !sv ? (
    <EmptyState kind="veri-yok" title="Tasarruf yanıtı okunamadı" />
  ) : tKatalog ? (
    <FiltreliTablo
      katalog={tKatalog}
      filtreler={tAdres.filtreler}
      onFiltreler={tAdres.setFiltreler}
      sutunlar={tAdres.sutunlar}
      onSutunlar={tAdres.setSutunlar}
      degerYukle={degerYukleyici('tasarruf', apiQuery, { currency: tCur })}
      ozet={sv.tabloOzet}
      ozetBekliyor={tasQ.isFetching && !tasQ.isFetchingNextPage}
      hazirSetler={HAZIR_SETLER}
      goreliEk={GORELI_EK}
      terfi={tAdres.terfi}
      terfiNotu={tAdres.terfiNotu}
      indir={tAdres.indir}
      birakilincaSay={satirSayaci('/api/quotes/savings', { ...tasQuery, tf: undefined })}
      gorunum={gorunumMenusu('Tasarruf fırsatı', tGorunum)}
    >
      {(h) => (
        <DataTable
          rows={tasRows}
          columns={tKolonlar}
          rowKey={(r) => `${r.productId ?? r.code}-${r.currency}`}
          label="Tasarruf bulunan ürünler"
          onOpen={(r) => {
            if (r.productId !== null) open({ kind: 'urun', id: r.productId })
          }}
          sort={tasSort}
          onSortChange={setTasSort}
          height="fill"
          onSayfa={setTabloSayfasi}
          minWidth={Math.max(720, minTableWidth(tKolonlar, {}))}
          headerExtra={h.basEki}
          headerClass={h.basSinifi}
          pinFirst
          onResize={tGenislikYaz}
          elleGenislik={tGenislik}
          onSiraDegis={tKatalog ? tAdres.setSutunlar : undefined}
          empty={<EmptyState kind={bosTuruOzetten(sv.tabloOzet, tAdres.filtreler.length > 0 || tCur !== null || !!aranan)} title={aranan ? 'Aramaya uyan ürün yok' : tAdres.filtreler.length ? 'Bu filtrelerle ürün yok' : 'Bu süzgeçte ürün yok'} testId="tasarruf-bos" />}
        />
      )}
    </FiltreliTablo>
  ) : (
    <DataTable
      rows={tasRows}
      columns={tasCols}
      rowKey={(r) => `${r.productId ?? r.code}-${r.currency}`}
      label="Tasarruf bulunan ürünler"
      onOpen={(r) => {
        if (r.productId !== null) open({ kind: 'urun', id: r.productId })
      }}
      height="fill"
      onSayfa={setTabloSayfasi}
      minWidth={720}
      empty={<EmptyState kind={bosTuruOzetten(null, tCur !== null || !!aranan)} title={aranan ? 'Aramaya uyan ürün yok' : 'Bu süzgeçte ürün yok'} testId="tasarruf-bos" />}
    />
  )
  const tasPbler = [...new Set([...(sv?.byCur.map((c) => c.currency) ?? []), ...(tCur ? [tCur] : [])])]
  const ipuclari = [
    { keys: ['j', 'k'], label: 'gezin' },
    { keys: ['↵'], label: 'aç' },
  ]

  return (
      <PageFrame
        density="liste"
        className="page dui-listpage dui-ritim"
        baslik="Teklifler"
        amac="Teklif gruplarında kazanan ile rakiplerin en ucuz teklifinin farkı; rakip en ucuzla alınsaydı tasarruf."
        dahaFazla={durumOgeleri}
        eylemler={
          <ActionBar eylemler={ust === 'grup' && bolum === 'listeler' ? {} : { excel }} label="Teklifler eylemleri" />
        }
        sekmeler={
          <Tabs
            size="md"
            items={ustSekmeler.map((t) => ({ key: t.key, label: t.label, count: t.count, hint: t.title }))}
            active={ust}
            onChange={setUst}
            label="Teklif görünümü"
            idBase="teklifler"
          />
        }
        suzgec={
          ust === 'grup' ? (
            <>
              {currencies.length > 1 && (
                <Segmented
                  label="Para birimi"
                  value={pb ?? 'tum'}
                  onChange={(v) => setParam('pb', v === 'tum' ? null : v)}
                  options={[{ value: 'tum', label: 'Tümü' }, ...currencies.map((c) => ({ value: c, label: c }))]}
                />
              )}
              <ListeBolumu bolum={bolum} onChange={setBolum} />
            </>
          ) : tasPbler.length > 0 ? (
            <Segmented
              label="Tasarruf para birimi"
              value={tCur ?? 'tum'}
              onChange={(v) => setTCur(v === 'tum' ? null : v)}
              options={[{ value: 'tum', label: 'Tümü' }, ...tasPbler.map((c) => ({ value: c, label: c }))]}
            />
          ) : undefined
        }
      >
        {!kilitli && (
          <TelefonAraci className="dui-ritim__kpi">
            <KpiStrip
              cards={teklifKartlari({
                s,
                loading: sumQ.isPending,
                farkEtkin: ust === 'grup' && sekme === 'fark_var',
                kaybedenEtkin: ust === 'grup' && sekme === 'kaybeden_var',
                onKaybeden: () => setParam('durum', ust === 'grup' && sekme === 'kaybeden_var' ? null : 'kaybeden_var'),
                onFark: () =>
                  setSp((prev) => {
                    const n = new URLSearchParams(prev)
                    n.delete('sekme')
                    // Tasarruf'tan gruba geçiş: tablo adresi Tasarruf kataloğuna aitti (setUst ile aynı kural)
                    if (ust === 'tasarruf') for (const a of ['tf', 'sutunlar', 'tg']) n.delete(a)
                    if (ust === 'grup' && sekme === 'fark_var') n.delete('durum')
                    else n.set('durum', 'fark_var')
                    return n
                  }),
                lock: <KatalogKilidi need="Teklif durumu / red nedeni" size="metric" title="Red nedeni" />,
              })}
              label="Teklif göstergeleri"
            />
          </TelefonAraci>
        )}
        {!kilitli && <TesisNotu atanmamisGizli={ust === 'grup' ? obj(obj(ilk)?.basis)?.atanmamis_gizli === true : sv?.atanmamisGizli === true} />}
        {!kilitli && (
          <BulguSatiri>
              {ust === 'grup' ? (
                <FindingRow
                  sentence={s && s.computed !== null ? sentencePlain(buildTeklifSentence(s)) : null}
                  loading={sumQ.isPending}
                  storageKey={me ? `denk.bulgu.teklifler.${me.id}` : undefined}
                />
              ) : (
                <FindingRow sentence={tasCumle} loading={tasQ.isPending} storageKey={me ? `denk.bulgu.teklifler-tasarruf.${me.id}` : undefined} />
              )}
          </BulguSatiri>
        )}
        {ust === 'tasarruf' && <KuralKapsamSatiri kk={sv?.kaliciKural ?? null} testId="tasarruf-kural-kapsam" />}
        {ust === 'grup' && bolum !== 'listeler' && <KuralKapsamSatiri kk={s?.kaliciKural ?? listeKurali} testId="teklif-kural-kapsam" />}
        {sumQ.isError && (
          <ErrorState testId="teklif-ozet-hata" title="Teklif özeti alınamadı" message={`${errorText(sumQ.error)} — ekranda eski sayı bırakılmaz.`} code={errorCode(sumQ.error)} onRetry={aramaSiniriHatasi(sumQ.error) ? undefined : () => void sumQ.refetch()} />
        )}
        <AnalysisLock caps={caps} analysisKey="teklif_karsilastirma" what="Teklifler gruplanamaz; fark uydurulmaz.">
          <TabStripPanel idBase="teklifler" active={ust}>
            {ust === 'grup' ? (
              bolum === 'listeler' ? (
                <ListelerPaneli tur="teklif" />
              ) : (
                <TabloArama arama={arama} etiket="Teklif ara" yer="Ürün, tedarikçi, talep no, fiyat, tarih…" yerKisa="Ürün, tedarikçi" testId="teklif-ara" ek={<AramaUyarisi q={search} />}>
                  {grupGovde}
                </TabloArama>
              )
            ) : (
              <TabloArama arama={arama} etiket="Tasarruf ara" yer="Ürün kodu, ürün adı, para birimi, tutar…" yerKisa="Ürün kodu ya da adı" testId="tasarruf-ara" ek={<AramaUyarisi q={search} />}>
                {tasGovde}
              </TabloArama>
            )}
          </TabStripPanel>
        </AnalysisLock>
        {ust === 'grup' && bolum !== 'listeler' && (
          <SelectionBar
            count={secim.ids.length}
            unit="teklif grubu"
            summary={(() => {
              const pb = [...new Set(groups.filter((g) => secim.secili.has(g.key)).map((g) => g.currency ?? '—'))]
              return pb.length ? `para birimi: ${pb.join(', ')}${pb.length > 1 ? ' — ayrı birimler toplanmaz' : ''}` : undefined
            })()}
            note={secim.gizli > 0 ? `${fmtInt(secim.gizli)} seçili bu süzgeçte görünmüyor · seçimde kalır` : undefined}
            actions={secimEylem}
            onClear={secim.temizle}
            emptyHint="Teklif grubu seçerek karşılaştırın (2–6 grup)"
          />
        )}
        {teklifKaydet.diyalog}
        <GroupDrawer groupKey={grup} onClose={() => setGrup(null)} />
        {!kilitli &&
          (ust === 'grup' ? (
            <ListFooter sayfa={tabloSayfasi}
              hints={ipuclari}
              count={total !== null ? `${fmtInt(groups.length)} / ${fmtInt(total)} grup` : undefined}
              more={listQ.hasNextPage ? { label: `Sonraki ${fmtInt(PAGE)} grubu yükle`, busy: listQ.isFetchingNextPage, onLoad: () => void listQ.fetchNextPage() } : null}
            />
          ) : (
            <ListFooter sayfa={tabloSayfasi}
              hints={ipuclari}
              count={sv?.total != null ? `${fmtInt(tasRows.length)} / ${fmtInt(sv.total)} satır` : undefined}
              more={tasQ.hasNextPage ? { label: `Sonraki ${fmtInt(SAVING_PAGE)} satırı yükle`, busy: tasQ.isFetchingNextPage, onLoad: () => void tasQ.fetchNextPage() } : null}
            />
          ))}
      </PageFrame>
  )
}

type GrupSekme = 'ozet' | 'teklifler' | 'kosullar' | 'kalemler' | 'siparisler'
const GRUP_SEKMELERI: readonly GrupSekme[] = ['ozet', 'teklifler', 'kosullar', 'kalemler', 'siparisler']

/** Sekme haritası (Tur 36-D · m25-teklif-grubu-r): sekme → soru; sayılar yanıttan (bilinmiyorsa rozet yok). */

export function grupSekmeleri(g: Group | null, teklifSayisi: number | null): { key: GrupSekme; label: string; soru: string; count?: number | null }[] {
  return [
    { key: 'ozet', label: 'Özet', soru: 'Kazanan en düşük mü?' },
    { key: 'teklifler', label: 'Teklifler', soru: 'Kim ne teklif etti?', count: teklifSayisi },
    { key: 'kosullar', label: 'Ticari şartlar', soru: 'Kazanan ve en ucuz fiyat' },
    { key: 'kalemler', label: 'Kalemler', soru: 'Hangi kalemler istendi?', count: g ? 1 : null },
    { key: 'siparisler', label: 'Bağlı siparişler', soru: 'Hangi siparişe dönüştü?', count: g?.winner ? g.winner.orderIds.length : null },
  ]
}

/**
 * Teklif grubu çekmecesi (Tur 36-D · m25-teklif-grubu-r): Özet (üst şerit + kazanan ve en düşük fiyat ekseni + sekme
 * dizini) · Teklifler · Koşullar (neden en düşük değil — termin/vade/gerekçe içeri aktarılmıyor: veri yok) · Kalemler ·
 * Bağlı siparişler. Tedarikçi, ürün ve sipariş adları Varlık bağlantısı (grubun YANINA açılır).
 */
/** Tur 45-B: TL teklifte kur uygulanmaz (para birimi boşsa bilinmez → TL sayılmaz). */
const tlMi = (c: string | null) => c === 'TRY' || c === 'TL'

/**
 * Tur 75-T (karar: "teklif çekmecesinde karşılaştırmayı ekleyebilir miyiz"): sipariş çekmecesindeki "Karşılaştırmayı
 * göster" pop-up'ı (kalem × tedarikçi, aynı uç ve aynı hesap) grubun bağlı siparişi üzerinden açılır — grup tek ürün,
 * karşılaştırma siparişin bütün kalemleri. Siparişe bağlanmamış grupta kapalı, nedeni altında.
 */
function GrupKarsilastirmaDugmesi({ orderId, orderNo, coklu }: { orderId: number | null; orderNo: string | null; coklu: boolean }) {
  const q = useApiGet('/api/orders/{order_id}/teklif-karsilastirma', { path: { order_id: orderId ?? 0 } }, { enabled: orderId !== null })
  const d = q.data ? parseTeklifKarsilastirma(q.data) : null
  const dd = orderId === null ? { kapali: true, neden: 'Grup bir siparişe bağlanmadı; karşılaştırma siparişin kalemleri üzerinden kurulur' } : dugmeDurumu(d)
  const neden = q.isError ? 'Karşılaştırma bilgisi alınamadı' : dd.neden
  const id = `grup-tk-neden-${orderId ?? 'yok'}`
  return (
    <div className="dui-stack" data-testid="grup-karsilastirma">
      <Button
        icon="columns-3"
        disabled={dd.kapali || q.isPending && orderId !== null}
        aria-describedby={neden ? id : undefined}
        data-testid="grup-karsilastirmayi-goster"
        onClick={(e) => orderId !== null && teklifPopup.ac(orderId, `Teklif karşılaştırması · ${orderNo ?? orderId}`, e.currentTarget)}
      >
        {coklu && orderNo ? `Karşılaştırmayı göster · ${orderNo}` : 'Karşılaştırmayı göster'}
      </Button>
      {neden && (
        <span className="dui-qualifier" id={id}>
          {neden}
        </span>
      )}
    </div>
  )
}

/** Tur 79: açılır satırın teklif satırı. `/api/quotes/comparisons/{key}` yanıtından; sıra kazanan → kaybeden → karar yok, fiyat artan. */
export interface PanelTeklifi {
  id: string
  supplier: string | null
  supplierId: number | null
  price: number | null
  currency: string | null
  fark: number | null
  vade: string | null
  tarih: string | null
  durum: string | null
  neden: string | null
  /** grubun en düşük fiyatı (çekmecedeki `is_lowest` ile aynı alan) */
  enDusuk: boolean
  birim: string | null
  miktar: number | null
  haric: string | null
  /** Tur 91-B: TL karşılığıyla çevrildiyse orijinal fiyat/para birimi + kur notu */
  ham: number | null
  hamPb: string | null
  kurNotu: string | null
  /** bu satırda birleşen ham teklif satırı */
  adet: number
  siparisler: { id: number; no: string | null }[]
}
const DURUM_SIRASI: Readonly<Record<string, number>> = { kazandi: 0, kaybetti: 1 }
/**
 * Tur 79 (karar: "konsolide görmek isterim"): tedarikçi + fiyat + para birimi + birim + miktar + vade + tarih + durum + hariç nedeni aynı satırlar TEK satır,
 * siparişleri birleşir. Fiyatı ya da tedarikçisi bilinmeyen satır birleşmez: iki bilinmeyen "aynı" sayılmaz.
 */
function konsolideTeklifler(satirlar: PanelTeklifi[]): PanelTeklifi[] {
  const birlesik = new Map<string, PanelTeklifi>()
  for (const x of satirlar) {
    const kim = x.supplierId ?? x.supplier
    const anahtar = kim === null || x.price === null ? `ayri:${x.id}` : JSON.stringify([kim, x.price, x.currency, x.birim, x.miktar, x.vade, x.tarih, x.durum, x.haric])
    const var_ = birlesik.get(anahtar)
    if (!var_) {
      birlesik.set(anahtar, x)
      continue
    }
    var_.adet += x.adet
    for (const s of x.siparisler) if (!var_.siparisler.some((v) => v.id === s.id)) var_.siparisler.push(s)
  }
  return [...birlesik.values()]
}
export function panelTeklifleri(raw: unknown): PanelTeklifi[] {
  return konsolideTeklifler(arr(obj(raw)?.quotes)
    .map((r, i) => ({
      id: String(num(r.id) ?? `s${i}`),
      supplier: str(r.supplier_name),
      supplierId: (num(r.supplier_id) ?? 0) > 0 ? num(r.supplier_id) : null,
      price: num(r.price),
      currency: str(r.currency),
      fark: num(r.fark_kazanana_pct),
      vade: ticariSart(r.ticari_sartlar).odemeKosulu,
      tarih: str(r.quote_date),
      durum: str(r.durum),
      neden: str(r.durum_neden),
      enDusuk: bool(r.is_lowest) === true,
      birim: str(r.unit),
      miktar: num(r.quantity),
      haric: str(r.excluded_reason),
      ham: num(r.ham_fiyat),
      hamPb: str(r.ham_pb),
      kurNotu: str(r.kur_notu),
      adet: 1,
      siparisler: arr(r.bagli_siparis).flatMap((s) => {
        const id = num(s.id)
        return id === null ? [] : [{ id, no: str(s.order_no) }]
      }),
    })))
    .sort((a, b) => (DURUM_SIRASI[a.durum ?? ''] ?? 2) - (DURUM_SIRASI[b.durum ?? ''] ?? 2) || (a.price ?? Infinity) - (b.price ?? Infinity))
}
export function DurumRozeti({ durum, neden, enDusuk }: { durum: string | null; neden?: string | null; enDusuk?: boolean }) {
  // Tur 79 (412): neden ipucu rozetin İÇİNDE. Rozeti saran kutu telefon kartının `> .dui-badge` kuralını kaçırıp sağ kenarı kırpıyordu.
  const metin = (t: string) => <span title={neden ?? undefined}>{t}</span>
  return durum === 'kazandi' ? <StatusBadge kind="normal" icon="check">{metin('Kazanan')}</StatusBadge> : durum === 'kaybetti' ? <StatusBadge kind="uyari">{metin(enDusuk ? 'Kaybeden · en düşük' : 'Kaybeden')}</StatusBadge> : <StatusBadge kind="veri-yok">{metin('Karar yok')}</StatusBadge>
}
interface AyniTalepUrunu {
  key: string
  ad: string | null
  kod: string | null
  teklif: number | null
  tedarikci: number | null
  son: string | null
}

const SIPARIS_GORUNEN = 2

function TeklifPaneli({ groupKey, onAyrinti, digerAcik, onDiger }: { groupKey: string; onAyrinti: (k: string) => void; digerAcik: boolean; onDiger: (k: string) => void }) {
  const q = useApiGet('/api/quotes/comparisons/{key}', { path: { key: groupKey } })
  const { open: acHam } = useDrawerStack()
  const phone = useMedia(MQ_PHONE)
  if (q.isPending) return <Skeleton layout="tablo" label="Teklifler yükleniyor" />
  if (q.isError) return <ErrorState title="Teklifler alınamadı" message={errorText(q.error)} code={errorCode(q.error)} onRetry={() => void q.refetch()} />
  const o = obj(q.data)
  const g = o ? parseGroup(obj(o.group) ?? {}) : null
  const satirlar = panelTeklifleri(q.data)
  const diger: AyniTalepUrunu[] = arr(o?.ayni_talep).flatMap((r) => {
    const key = str(r.key)
    return key === null ? [] : [{ key, ad: str(r.product_name), kod: str(r.product_code), teklif: num(r.quote_count), tedarikci: num(r.supplier_count), son: str(r.last_quote_date) }]
  })
  // Uzun ad kırpılır, "× N" görünür kalır (CellStack: ad + yanında ek)
  const tedarikci = (x: PanelTeklifi) => (
    <CellStack
      title={x.supplier ?? undefined}
      primary={
        x.supplierId !== null ? (
          <EntityLink onOpen={() => acHam({ kind: 'tedarikci', id: x.supplierId as number })} title="Tedarikçi çekmecesini aç">
            {x.supplier ?? `Tedarikçi #${x.supplierId}`}
          </EntityLink>
        ) : (
          x.supplier ?? <NoData />
        )
      }
      extra={
        x.adet > 1 ? (
          <span className="dui-qualifier" title={`${fmtInt(x.adet)} aynı teklif satırı birleşti`} data-testid="teklif-paneli-adet">
            {' × '}
            <Num>{fmtInt(x.adet)}</Num>
          </span>
        ) : undefined
      }
    />
  )
  const fiyat = (x: PanelTeklifi) => (x.price === null ? <NoData /> : hamEkli(`${fmtAnlamli(x.price)} ${x.currency ?? ''}`.trim(), x.ham, x.hamPb, x.kurNotu))
  // Kazanan farkın tabanıdır (0 değil, "—"); kaybedende boş = farklı para birimi ya da fiyat yok
  const fark = (x: PanelTeklifi) => (x.durum === 'kazandi' ? '—' : x.fark === null ? <NoData /> : fmtPct(x.fark, { signed: true }))
  // İlk 2 sipariş bağlantı, kalanı sayıyla söylenir (sessiz kesilmez; numaraları ipucunda, tamamı Ayrıntı'da)
  const siparisNo = (s: PanelTeklifi['siparisler'][number]) => s.no ?? `#${s.id}`
  const siparis = (x: PanelTeklifi) => {
    if (x.siparisler.length === 0) return '—'
    const kalan = x.siparisler.slice(SIPARIS_GORUNEN)
    return (
      <>
        {x.siparisler.slice(0, SIPARIS_GORUNEN).map((s, i) => (
          <span key={s.id}>
            {i > 0 && ' · '}
            <EntityLink onOpen={() => acHam({ kind: 'siparis', id: s.id })} title="Sipariş çekmecesini aç">{siparisNo(s)}</EntityLink>
          </span>
        ))}
        {kalan.length > 0 && <span title={kalan.map(siparisNo).join(', ')}>{` · ${fmtInt(kalan.length)} daha`}</span>}
      </>
    )
  }
  const siparisMetni = (x: PanelTeklifi) => {
    const kalan = x.siparisler.length - SIPARIS_GORUNEN
    return [...x.siparisler.slice(0, SIPARIS_GORUNEN).map(siparisNo), ...(kalan > 0 ? [`${fmtInt(kalan)} daha`] : [])].join(' · ')
  }
  const satirSayisi = satirlar.reduce((n, x) => n + x.adet, 0)
  const tedarikciSayisi = new Set(satirlar.map((x) => x.supplierId ?? x.supplier).filter((k) => k !== null)).size
  const enDusukKaybedenVar = satirlar.some((x) => x.enDusuk && x.durum === 'kaybetti')
  const kolonlar: Column<PanelTeklifi>[] = phone
    ? [
        { key: 'ted', header: 'Tedarikçi', cell: tedarikci, text: (x) => x.supplier ?? '', phoneSlot: 'title' },
        { key: 'durum', header: 'Durum', tur: 'durum', cell: (x) => <DurumRozeti durum={x.durum} neden={x.neden} enDusuk={x.enDusuk} />, phoneSlot: 'badge' },
        { key: 'fiyat', header: 'Fiyat', tur: 'tutar', cell: fiyat, phoneSlot: 'value' },
        { key: 'fark', header: 'Fark %', tur: 'sayi', cell: fark, phoneSlot: 'meta' },
        {
          key: 'alt',
          header: 'Vade · Sipariş',
          info: 'Vade · Tarih · Bağlı sipariş',
          cell: (x) => (
            <>
              {x.vade ?? <NoData />} · {fmtDate(x.tarih) ?? <NoData />} · {siparis(x)}
            </>
          ),
          phoneSlot: 'alt',
        },
      ]
    : [
        { key: 'ted', header: 'Tedarikçi', cell: tedarikci, text: (x) => (x.adet > 1 ? `${x.supplier ?? ''} × ${fmtInt(x.adet)}` : x.supplier ?? ''), width: 'minmax(160px, 2fr)', compact: 'id' },
        { key: 'fiyat', header: 'Fiyat', tur: 'tutar', cell: fiyat, compact: 'value' },
        { key: 'fark', header: 'Fark %', tur: 'sayi', cell: fark, compact: 'value' },
        { key: 'vade', header: 'Vade', cell: (x) => x.vade ?? <NoData />, text: (x) => x.vade ?? '', width: 'minmax(88px, 1fr)', compact: 'sub' },
        { key: 'tarih', header: 'Tarih', tur: 'tarih', cell: (x) => fmtDate(x.tarih) ?? <NoData />, compact: 'sub' },
        { key: 'durum', header: 'Durum', tur: 'durum', cell: (x) => <DurumRozeti durum={x.durum} neden={x.neden} enDusuk={x.enDusuk} />, width: enDusukKaybedenVar ? '176px' : '104px', compact: 'status' },
        { key: 'siparis', header: 'Bağlı sipariş', cell: siparis, text: siparisMetni, width: 'minmax(216px, 2fr)', compact: 'detail' },
      ]
  const digerKolonlar: Column<AyniTalepUrunu>[] = [
    { key: 'urun', header: 'Ürün', cell: (x) => <CellStack title={[x.ad, x.kod].filter(Boolean).join(' · ')} primary={x.ad ?? x.kod ?? <NoData />} secondary={x.kod ?? undefined} />, text: (x) => x.ad ?? x.kod ?? '', width: 'minmax(160px, 3fr)', phoneSlot: 'title', compact: 'id' },
    { key: 'teklif', header: 'Teklif', tur: 'sayi', cell: (x) => (x.teklif === null ? <NoData /> : phone ? `${fmtInt(x.teklif)} teklif` : fmtInt(x.teklif)), phoneSlot: 'value', compact: 'value' },
    { key: 'tedarikci', header: 'Tedarikçi', tur: 'sayi', cell: (x) => (x.tedarikci === null ? <NoData /> : phone ? `${fmtInt(x.tedarikci)} tedarikçi` : fmtInt(x.tedarikci)), phoneSlot: 'meta', compact: 'value' },
    { key: 'son', header: 'Son teklif', tur: 'tarih', cell: (x) => fmtDate(x.son) ?? <NoData />, compact: 'sub' },
  ]
  return (
    <div className="dui-stack" data-testid="teklif-paneli">
      {satirSayisi > 0 && (
        <span className="dui-qualifier" data-testid="teklif-paneli-ozet">
          <Num>{fmtInt(satirSayisi)}</Num> satır{tedarikciSayisi > 0 && <>, <Num>{fmtInt(tedarikciSayisi)}</Num> tedarikçi</>}
        </span>
      )}
      <DataTable rows={satirlar} columns={kolonlar} rowKey={(x) => x.id} label="Grubun teklifleri" fit={!phone} minWidth={0} overscan={satirlar.length} empty={<EmptyState kind="veri-yok" title="Bu grupta teklif yok" />} />
      <div className="dui-toolbar">
        <Button onClick={() => onAyrinti(groupKey)} data-testid="teklif-paneli-ayrinti">Ayrıntı</Button>
        {g && (g.bagli.length ? g.bagli.slice(0, 3) : [{ id: null, no: null }]).map((b) => (
          <GrupKarsilastirmaDugmesi key={b.id ?? 'yok'} orderId={b.id} orderNo={b.no} coklu={g.bagli.length > 1} />
        ))}
        {diger.length > 0 && (
          <Button aria-expanded={digerAcik} onClick={() => onDiger(groupKey)} data-testid="teklif-paneli-ayni-talep">
            {`Aynı talepte ${fmtInt(diger.length)} ürün daha`}
          </Button>
        )}
      </div>
      {digerAcik && (
        <DataTable rows={diger} columns={digerKolonlar} rowKey={(x) => x.key} label="Aynı talepteki diğer ürünler" fit={!phone} minWidth={0} overscan={diger.length} onOpen={(x) => onAyrinti(x.key)} />
      )}
    </div>
  )
}

function GroupDrawer({ groupKey, onClose }: { groupKey: string | null; onClose: () => void }) {
  const firmaAdi = useKodAdiKisa()      // Tur 38
  const q = useApiGet('/api/quotes/comparisons/{key}', { path: { key: groupKey ?? '' } }, { enabled: groupKey !== null })
  // Tur 77: kapı kapalıyken tesis hiç yazılmaz; alan yanıtta yoksa da yazılmaz (`tesisMetni`)
  const tesisAcik = useTesisKapisi(groupKey !== null)
  // Tur 37-P: grup KÖK çekmecedir; içinden açılan her varlık ikinci yuvaya gider (bu bileşen çekmece ağacının dışında
  // çağrıldığı için açıkça `cocuk`)
  const { open: acHam } = useDrawerStack()
  const open = (r: DrawerRef) => acHam(r, { cocuk: true })
  const [sekme, setSekmeHam] = useState<GrupSekme>('ozet')
  const setSekme = (k: string) => setSekmeHam((GRUP_SEKMELERI as readonly string[]).includes(k) ? (k as GrupSekme) : 'ozet')
  const o = groupKey ? obj(q.data) : null
  const g = o ? parseGroup(obj(o.group) ?? {}) : null
  const urunId = o ? num(obj(o.group)?.product_id) : null
  const quotes = arr(o?.quotes).map((r) => ({
    id: num(r.id),
    supplier: str(r.supplier_name),
    supplierId: num(r.supplier_id) !== null && (num(r.supplier_id) as number) > 0 ? num(r.supplier_id) : null,
    price: num(r.price),
    qty: num(r.quantity),
    unit: str(r.unit),
    currency: str(r.currency),
    date: str(r.quote_date),
    winner: bool(r.is_winner) === true,
    lowest: bool(r.is_lowest) === true,
    durum: str(r.durum),
    durumNeden: str(r.durum_neden),
    excluded: str(r.excluded_reason),
    note: str(r.notes), // DENETIM-36D B3: ERP "Notlar" (içe aktarılan alan); boş = null
    rfq: str(r.rfq_no), // Tur 45-B: teklif no (RFQ) + teklif kuru (döviz teklifte)
    kur: num(r.exchange_rate),
    ham: num(r.ham_fiyat), // Tur 91-B: TL karşılığıyla çevrilen teklifin orijinali + kur notu
    hamPb: str(r.ham_pb),
    kurNotu: str(r.kur_notu),
    // Tur 91-E: `kur` teklifin KENDİ kuru (bilgi); çevrilen satırda kıyasta kullanılan teklif PB kuru `kiyasKuru` (kaynağı
    // `kurKaynak`: sipariş günü kuru → teklifin kendi kuru) ve grubun (kıyas) para biriminin kuru `kiyasPbKuru` ayrı
    kurKaynak: str(r.kur_kaynak),
    kiyasKuru: num(r.kiyas_kuru),
    kiyasPbKuru: num(r.kiyas_pb_kuru),
    // m29a (Mesaj 29): ticari şartlar + tutar (fiyat × kazananın sipariş miktarı) + toplam maliyet (yalnız nakliye dahil)
    sart: ticariSart(r.ticari_sartlar),
    tutar: num(r.tutar),
    toplam: num(r.toplam_maliyet),
    toplamNot: str(r.toplam_maliyet_notu),
  }))
  const go = o ? obj(o.group) : null
  const to = o ? obj(o.ticari_ozet) : null
  const nb = to ? obj(to.nakliye_bedeli) : null
  const tik = {
    fiyatFarki: go ? num(go.fiyat_farki) : null,
    toplamFarki: go ? num(go.toplam_maliyet_farki) : null,
    toplamNotu: go ? str(go.toplam_maliyet_notu) : null,
    sartFarki: go ? str(go.sart_farki) : null,
    nbBilinen: nb ? num(nb.bilinen) : null,
    nbGereken: nb ? num(nb.gereken) : null,
    ytBilinen: to ? num(obj(to.yukleme_tipi)?.bilinen) : null,
    kural: to ? str(to.kural) : null,
  }
  type Q = (typeof quotes)[number]
  // Tur 91-E (teklif karşılaştırmasıyla aynı karar): "Kur" teklifin KENDİ kuru (bilgi); TL karşılığıyla çevrilen satırda
  // kıyasta kullanılan kur küçük ekte kaynağıyla, değeri ve grubun para biriminin kuru ipucunda. Çevrim yoksa hücre eski.
  const kurHucresi = (x: Q) => {
    const pb = x.hamPb ?? x.currency
    const kiyas = x.hamPb && x.kiyasKuru !== null && !tlMi(x.hamPb) ? `kıyasta kullanılan ${x.hamPb} kuru ${fmtSayi(x.kiyasKuru, 4) ?? ''}` : null
    const kiyasPb = x.hamPb && x.kiyasPbKuru !== null && !tlMi(x.currency) ? `${x.currency ?? ''} kuru ${fmtSayi(x.kiyasPbKuru, 4) ?? ''}` : null
    const ipucu = [x.kurNotu, kiyas, kiyasPb].filter((s): s is string => !!s).join(' · ') || undefined
    if (tlMi(pb)) return x.hamPb ? <span title={ipucu}>—</span> : '—'
    if (!x.hamPb) return x.kur === null ? <NoData /> : fmtSayi(x.kur, 4)
    // kendi kuru boş: değer yok (0 değil), kıyasta kullanılan kur yine ipucunda
    if (x.kur === null) return <span title={ipucu}><NoData /></span>
    return (
      <span title={ipucu}>
        {fmtSayi(x.kur, 4)}
        <span className="dui-gtable__ek"> ({x.kurKaynak === 'siparis' ? 'kıyasta sipariş kuru' : 'kıyasta bu kur'})</span>
      </span>
    )
  }
  const allPrices = [...quotes.map((x) => x.price), g?.min ?? null, g?.winner?.price ?? null]
  const tedarikci = (x: Q) =>
    x.supplierId !== null ? (
      <EntityLink onOpen={() => open({ kind: 'tedarikci', id: x.supplierId as number })} title="Tedarikçi çekmecesini aç">
        {x.supplier ?? `Tedarikçi #${x.supplierId}`}
      </EntityLink>
    ) : (
      <span className="dui-truncate" title={x.supplier ?? undefined}>{x.supplier ?? <NoData />}</span>
    )
  const cols: Column<Q>[] = [
    // Tur 35-D: tedarikçi adı → tedarikçi çekmecesi grubun YANINA açılır
    { key: 'ted', header: 'Tedarikçi', cell: tedarikci, text: (x) => x.supplier ?? '', width: 'minmax(104px, 2fr)', phoneSlot: 'title', compact: 'id' },
    { key: 'fiyat', header: 'Birim fiyat', tur: 'tutar', cell: (x) => (x.price === null ? <NoData /> : hamEkli(`${priceText(x.price, allPrices)} ${x.currency ?? ''}`.trim(), x.ham, x.hamPb, x.kurNotu)), phoneSlot: 'value', compact: 'value' },
    { key: 'tarih', header: 'Tarih', tur: 'tarih', cell: (x) => fmtDate(x.date) ?? <NoData />, priority: 2, compact: 'sub' },
    {
      key: 'durum', tur: 'durum',
      header: 'Durum',
      cell: (x) =>
        x.excluded ? <StatusBadge kind="veri-yok">karşılaştırmada yok · {EXCL[x.excluded] ?? x.excluded}</StatusBadge> : x.winner ? <StatusBadge kind="normal" icon="check">kazanan</StatusBadge> : x.durum === 'kaybetti' ? <StatusBadge kind="uyari">{x.lowest ? KAYBEDEN_EN_DUSUK : 'Kaybeden'}</StatusBadge> : x.lowest ? <StatusBadge kind="gercek-sifir">en düşük</StatusBadge> : x.durum === 'karar_yok' ? <span title={x.durumNeden ?? undefined}><StatusBadge kind="veri-yok">Karar yok</StatusBadge></span> : '—',
      width: 'minmax(96px, 1.5fr)',
      phoneSlot: 'badge',
      compact: 'status',
    },
    { key: 'not', header: 'Not', cell: (x) => (x.note ? <span className="dui-truncate" title={x.note}>{x.note}</span> : <NoData />), text: (x) => x.note ?? '', width: 'minmax(104px, 2fr)', priority: 2, compact: 'sub' },
    // Tur 45-B: TÜM teklifler için kimlik + ticari şartlar (önceden yalnız kazanan/en ucuz özetinde) — dar kipte satır ayrıntısı
    { key: 'rfq', header: 'Teklif no', tur: 'kod', cell: (x) => x.rfq ?? <NoData />, text: (x) => x.rfq ?? '', priority: 3, compact: 'detail' },
    { key: 'miktar', header: 'Miktar', tur: 'sayi', cell: (x) => (x.qty === null ? <NoData /> : `${fmtSayi(x.qty)} ${x.unit ?? ''}`.trim()), priority: 3, compact: 'detail' },
    { key: 'odeme', header: 'Ödeme', cell: (x) => x.sart.odemeKosulu ?? <NoData />, text: (x) => x.sart.odemeKosulu ?? '', width: '104px', priority: 3, compact: 'detail' },
    { key: 'teslim', header: 'Teslim gün', tur: 'sayi', cell: (x) => (x.sart.teslimGunu === null ? <NoData /> : `${fmtInt(x.sart.teslimGunu)} gün`), priority: 3, compact: 'detail' },
    { key: 'yukleme', header: 'Yükleme', cell: (x) => yuklemeTipiAdi(x.sart.yuklemeTipi) ?? <NoData />, width: '104px', priority: 3, compact: 'detail' },
    { key: 'son', header: 'Son tarih', tur: 'tarih', cell: (x) => fmtDate(x.sart.gecerlilikTarihi) ?? <NoData />, priority: 3, compact: 'detail' },
    // kur yalnız döviz teklifte anlamlı: TL teklifte "—" (uygulanmaz), dövizde boşsa veri yok
    { key: 'kur', header: 'Kur', tur: 'sayi', cell: kurHucresi, priority: 3, compact: 'detail' },
  ]
  const st = g ? groupState(g) : null
  const sekmeler = grupSekmeleri(g, q.data ? quotes.length : null)
  const kazanan = quotes.find((x) => x.winner) ?? null
  const enDusuk = quotes.find((x) => x.lowest) ?? null
  const kiyas = quotes.filter((x) => !x.excluded && x.price !== null).sort((a, b) => (a.price as number) - (b.price as number))
  const ekseniMax = kiyas.length ? (kiyas[kiyas.length - 1]?.price ?? 0) : 0
  // m29a (m29 karar 6): teklif başına iki nokta — fiyat × miktar ve toplam maliyet (bilinmiyorsa nokta yok, etiket söyler)
  const noktalar = kiyas
    .filter((x) => x.tutar !== null)
    .map((x) => ({
      key: String(x.id),
      label: `${x.supplier ?? '—'}${x.winner ? ' · kazanan' : ''}${x.toplam === null ? ` · ${yuklemeTipiAdi(x.sart.yuklemeTipi) ?? 'yükleme tipi yok'}, toplam bilinmiyor` : ''}`,
      points: [
        { key: 'tutar', value: x.tutar as number, tone: 0 as const, title: `fiyat × miktar ${fmtInt(x.tutar)}` },
        ...(x.toplam !== null ? [{ key: 'toplam', value: x.toplam, tone: 1 as const, title: `toplam maliyet ${fmtInt(x.toplam)}` }] : []),
      ],
    }))
  const noktaMax = Math.max(0, ...noktalar.flatMap((r) => r.points.map((p) => p.value)))
  const serit: StripItem[] = g
    ? [
        { key: 'teklif', label: 'Teklif', value: fmtInt(g.quotes), sub: g.suppliers !== null ? `${fmtInt(g.suppliers)} tedarikçi` : undefined },
        { key: 'kazanan', label: 'Kazanan', value: g.winner?.price !== null && g.winner?.price !== undefined ? priceText(g.winner.price, allPrices) : null, unit: g.currency ?? undefined, sub: g.winner?.supplier ?? 'kazanan belirsiz' },
        { key: 'endusuk', label: 'En ucuz fiyat', value: g.min !== null ? priceText(g.min, allPrices) : null, unit: g.currency ?? undefined, sub: enDusuk?.supplier ?? undefined },
        {
          key: 'fark',
          label: 'Fiyat farkı',
          value: g.status === 'computed' && g.overpaid !== null ? fmtSigned(g.overpaid, 0) : null,
          unit: g.status === 'computed' ? (g.currency ?? undefined) : undefined,
          sub: g.status === 'computed' ? '(kazanan − rakip en düşük) × miktar' : neden(g.status),
          mark: g.status === 'computed' && (g.overpaid ?? 0) > 0 ? 'dikkat' : undefined,
        },
        // m29a (KAPI 5): bilinen toplam maliyet farkı — yalnız en ucuz seçilmediyse; bilinmiyorsa "veri yok" + neden
        ...(tik.fiyatFarki !== null
          ? [
              {
                key: 'tmfark',
                label: 'Toplam maliyet farkı',
                value: tik.toplamFarki !== null ? fmtSigned(tik.toplamFarki, 0) : null,
                unit: tik.toplamFarki !== null ? (g.currency ?? undefined) : undefined,
                sub: tik.toplamFarki !== null ? 'bilinen' : 'bilinmiyor',
                info: tik.toplamNotu ?? tik.kural ?? undefined,
              },
            ]
          : []),
        {
          key: 'nakliye',
          label: 'Nakliye bedeli',
          value: tik.nbGereken ? `${fmtInt(tik.nbBilinen) ?? 'veri yok'} / ${fmtInt(tik.nbGereken)}` : null,
          sub: tik.nbGereken ? 'hariç tekliflerde bilinen' : tik.ytBilinen ? 'nakliye hariç teklif yok' : 'yükleme tipi bilinmiyor',
          info: tik.kural ?? undefined,
        },
      ]
    : []
  // Tur 81-B: grubun en ucuzu rakipten değil, kazananın kendi teklifiyse "En ucuz" ile "Fiyat farkı" neden farklı, söylenir
  const kendiDahaUcuz = !!g && g.min !== null && g.rakipEnUcuz !== null && g.min < g.rakipEnUcuz
    && g.winner?.price !== null && g.winner?.price !== undefined && g.min < g.winner.price
  const kazananSatiri = (etiket: string, x: Q | null, deger: (x: Q) => ReactNode) => (
    <>
      <dt>{etiket}</dt>
      <dd>{x ? deger(x) : <NoData />}</dd>
    </>
  )
  // Tur 23-B: kendi DrawerStack'ini çizmez — çekmece yüzeyine kaydolur (yan yana yerleşim, örtme yok, dock)
  useSayfaCekmecesi(
    groupKey === null
      ? null
      : {
          anahtar: `grup-${groupKey}`,
          etiket: g?.productCode ?? 'Teklif grubu',
          onClose,
          title: g?.productCode ?? g?.productName ?? 'Teklif grubu',
          sub: g ? [g.productName, firmaAdi('firma_kodu', g.company), tesisAcik ? tesisMetni(g.tesis) : null, g.reqNo && `talep ${g.reqNo}`].filter(Boolean).join(' · ') : undefined,
          tabs: <OverflowTabs label="Teklif grubu sekmeleri" idBase={`grup-${groupKey}`} active={sekme} onChange={setSekme} items={sekmeler.map((x) => ({ key: x.key, label: x.label, count: x.count, hint: x.soru }))} />,
          content: q.isPending ? (
            <Skeleton layout="kart" label="Teklif grubu yükleniyor" />
          ) : q.isError ? (
            <NoticeCard kind="hata" title="Teklif grubu alınamadı">{errorText(q.error)}</NoticeCard>
          ) : g ? (
            <div className="dui-stack" data-testid="teklif-grubu">
              {(sekme === 'ozet' || sekme === 'teklifler') && (
                <div className="dui-toolbar">
                  {(g.bagli.length ? g.bagli.slice(0, 3) : [{ id: null, no: null }]).map((b) => (
                    <GrupKarsilastirmaDugmesi key={b.id ?? 'yok'} orderId={b.id} orderNo={b.no} coklu={g.bagli.length > 1} />
                  ))}
                </div>
              )}
              {sekme === 'ozet' && (
                <>
                  {st && <StatusBadge kind={st.kind}>{st.text}</StatusBadge>}
                  <MetricStrip label="Teklif grubu şeridi" items={serit} />
                  {kendiDahaUcuz && <p data-testid="grup-rakip-notu">Kazananın kendi teklifleri farklı fiyatlı; rakiplerin en ucuzu {priceText(g.rakipEnUcuz, allPrices)} {g.currency ?? ''}</p>}
                  {noktalar.length > 0 && (
                    <section className="dui-stack" data-testid="grup-toplam-maliyet">
                      <SectionHead title="Fiyat ve toplam maliyet" count={`${g.currency ?? ''} · fiyat × miktar → toplam`.trim()} info={tik.kural ?? undefined} />
                      <SeriesLegend
                        label="Nokta anlamı"
                        items={[
                          { key: 'tutar', label: 'fiyat × miktar', tone: 0 },
                          { key: 'toplam', label: 'toplam maliyet', tone: 1 },
                        ]}
                      />
                      <DotStrip rows={noktalar} max={noktaMax} ticks={[0, noktaMax / 2, noktaMax]} formatTick={(v) => fmtInt(v) ?? ''} label="Teklif başına fiyat ve toplam maliyet" />
                      {tik.sartFarki && <p data-testid="grup-sart-cumle">{tik.sartFarki}</p>}
                    </section>
                  )}
                  <section className="dui-stack">
                    <SectionHead title="Kazanan ve en düşük" count={g.currency ?? undefined} info="Teklifler fiyat sırasıyla; başka para birimli teklif TL karşılığıyla grubun para birimine çevrilir (orijinali fiyatın yanında), kuru bulunamayan kıyaslanmaz." />
                    {kiyas.length > 0 && ekseniMax > 0 ? (
                      <div className="dui-stack" role="group" aria-label="Teklif fiyatları">
                        {kiyas.map((x) => (
                          <HBar
                            key={String(x.id)}
                            label={x.supplier ?? '—'}
                            value={x.price}
                            max={ekseniMax}
                            valueText={priceText(x.price as number, allPrices)}
                            note={x.winner && x.lowest ? 'kazanan · en düşük' : x.winner ? 'kazanan' : x.lowest ? 'en düşük' : undefined}
                            tone={x.winner && !x.lowest ? 'uyari' : 'notr'}
                          />
                        ))}
                      </div>
                    ) : (
                      <NoData />
                    )}
                    {(g.excludedOtherCurrency ?? 0) > 0 && <span className="dui-card__sub">{`${fmtInt(g.excludedOtherCurrency)} teklif başka para biriminde — kuru bulunamadı, kıyaslanmaz`}</span>}
                  </section>
                  <SekmeDizini items={sekmeler.filter((x) => x.key !== 'ozet').map((x) => ({ key: x.key, label: x.label, desc: x.soru, count: x.count }))} onOpen={setSekme} />
                  <SourceLine label="Teklifler" file={null} date={g.lastDate} />
                </>
              )}
              {sekme === 'teklifler' && (
                <TotalList title="Teklifler" label="Gruptaki teklifler" rows={quotes} total={quotes.length} columns={cols} rowKey={(x) => String(x.id)} mode="sekme" tabLabel="Teklifler" />
              )}
              {sekme === 'kosullar' && (
                <div className="dui-stack">
                  <section className="dui-stack">
                    <SectionHead title="Kazanan ve en ucuz fiyat" count="ticari şartlar" info="Teklif dökümünün Yükleme Tipi, Ödeme Koşulu, Teslim Günü ve Teklif Son Tarihi sütunları. Ödeme şekli teklifte, teslim şekli hiçbir dökümde yok. Farklı olan şart turuncu noktalı." />
                    <SartTablosu kazanan={kazanan} enUcuz={enDusuk} tedarikci={tedarikci} />
                    {tik.sartFarki && <p data-testid="grup-sart-farki">{tik.sartFarki}</p>}
                    <dl className="dui-kv">
                      {kazananSatiri('Birim fiyat', kazanan, (x) => `${x.price === null ? '—' : priceText(x.price, allPrices)} · en ucuz ${enDusuk?.price === null || enDusuk?.price === undefined ? '—' : priceText(enDusuk.price, allPrices)} ${g.currency ?? ''}`.trim())}
                      {kazananSatiri('Teklif tarihi', kazanan, (x) => `${fmtDate(x.date) ?? '—'} · en ucuz ${fmtDate(enDusuk?.date) ?? '—'}`)}
                      {kazananSatiri('Seçim gerekçesi (ERP notu)', kazanan, (x) => (x.note ? <span data-testid="grup-secim-notu">{x.note}</span> : <NoData>veri yok</NoData>))}
                    </dl>
                  </section>
                  <NoticeCard kind="bilgi" title="Fırsat işaretidir, suçlama değil">
                    En düşük teklif kalite, teslim ya da vade nedeniyle elenmiş olabilir.
                  </NoticeCard>
                </div>
              )}
              {sekme === 'kalemler' && (
                <TotalList
                  title="Kalemler"
                  label="İstenen kalemler"
                  rows={[g]}
                  total={1}
                  columns={[
                    {
                      key: 'urun',
                      header: 'Malzeme',
                      width: 'minmax(160px, 2fr)',
                      compact: 'id',
                      text: (x: Group) => x.productName ?? x.productCode ?? '',
                      cell: (x: Group) =>
                        urunId !== null && urunId > 0 ? (
                          <EntityLink onOpen={() => open({ kind: 'urun', id: urunId })} title="Ürün çekmecesini aç">
                            {x.productName ?? x.productCode ?? `Ürün #${urunId}`}
                          </EntityLink>
                        ) : (
                          (x.productName ?? x.productCode ?? <NoData />)
                        ),
                    },
                    { key: 'kod', header: 'Kod', compact: 'sub', tur: 'kod', cell: (x: Group) => x.productCode ?? <NoData /> },
                    { key: 'teklif', header: 'Teklif', compact: 'value', tur: 'sayi', cell: (x: Group) => fmtInt(x.quotes) ?? <NoData /> },
                    { key: 'kazanan', header: 'Kazanan', width: 'minmax(104px, 1.5fr)', compact: 'status', cell: (x: Group) => x.winner?.supplier ?? <NoData /> },
                  ]}
                  rowKey={(x) => x.key}
                  mode="sekme"
                  tabLabel="Kalemler"
                />
              )}
              {sekme === 'siparisler' &&
                (g.winner && g.winner.orderIds.length > 0 ? (
                  <TotalList
                    title="Bağlı siparişler"
                    label="Bağlı siparişler"
                    rows={g.winner.orderIds.map((id, i) => ({ id, no: g.winner?.orderNos[i] ?? null, tesis: g.winner?.orderTesis[i] }))}
                    total={g.winner.orderIds.length}
                    columns={[
                      {
                        key: 'no', tur: 'kod',
                        header: 'Sipariş',
                        width: 'minmax(120px, 1fr)',
                        mono: true,
                        compact: 'id',
                        text: (x: { id: number; no: string | null }) => x.no ?? `#${x.id}`,
                        // Tur 23-B: sipariş grubun YANINA açılır (grup açık kalır)
                        cell: (x: { id: number; no: string | null }) => (
                          <EntityLink onOpen={() => open({ kind: 'siparis', id: x.id })} title="Sipariş çekmecesini aç">
                            {x.no ?? `#${x.id}`}
                          </EntityLink>
                        ),
                      },
                      { key: 'ted', header: 'Tedarikçi', width: 'minmax(120px, 2fr)', compact: 'sub', cell: () => g.winner?.supplier ?? <NoData /> },
                      ...(tesisAcik ? [{ ...tesisKolonu((x: { tesis?: string | null }) => x.tesis), compact: 'sub' as const }] : []),
                    ]}
                    rowKey={(x) => String(x.id)}
                    onOpen={(x) => open({ kind: 'siparis', id: x.id })}
                    openLabel="Sipariş çekmecesini aç"
                    mode="sekme"
                    tabLabel="Bağlı siparişler"
                  />
                ) : (
                  <NoticeCard kind="veri-yok" title="Siparişe bağlantı yok">Kazanan teklif bir siparişle eşleşmedi.</NoticeCard>
                ))}
            </div>
          ) : (
            <EmptyState kind="veri-yok" title="Teklif grubu bulunamadı" />
          ),
        },
  )
  return null
}

type SartTeklifi = { id: number | null; supplier: string | null; sart: TkTicariSart; toplam: number | null; toplamNot: string | null }

/** m29a (m29 karar 6): "Ticari şartlar" sekmesi — kazanan ile en ucuz fiyat yan yana; farklı olan şart turuncu noktalı. */
function SartTablosu<Q extends SartTeklifi>({ kazanan, enUcuz, tedarikci }: { kazanan: Q | null; enUcuz: Q | null; tedarikci: (x: Q) => ReactNode }) {
  type Satir = { key: string; ad: string; a: ReactNode | null; b: ReactNode | null; farkli: boolean }
  const bedel = (x: Q | null) => {
    const yt = x?.sart.yuklemeTipi ?? null
    if (!x || yt === null) return null
    if (yt === 'nakliye_dahil') return 'dahil'
    if (yt === 'kendi_aracimiz') return 'bizde · bedel yok'
    return 'bilinmiyor'
  }
  const deger = (v: string | number | null | undefined) => (v === null || v === undefined || v === '' ? null : String(v))
  // "farklı olan şart" yalnız teklifin KENDİ şart sütunlarında (türetilmiş bedel/toplam satırı işaretlenmez); nokta en ucuz sütununda
  const satir = (key: string, ad: string, a: string | null, b: string | null, sart = true): Satir => ({ key, ad, a, b, farkli: sart && a !== null && b !== null && a !== b })
  const k = kazanan
  const e = enUcuz
  const satirlar: Satir[] = [
    satir('yukleme', 'Yükleme tipi', yuklemeTipiAdi(k?.sart.yuklemeTipi ?? null), yuklemeTipiAdi(e?.sart.yuklemeTipi ?? null)),
    satir('bedel', 'Nakliye bedeli', bedel(k), bedel(e), false),
    satir('toplam', 'Toplam maliyet', k ? (k.toplam !== null ? fmtInt(k.toplam) : 'bilinmiyor') : null, e ? (e.toplam !== null ? fmtInt(e.toplam) : 'bilinmiyor') : null, false),
    satir('odeme', 'Ödeme koşulu', deger(k?.sart.odemeKosulu), deger(e?.sart.odemeKosulu)),
    satir('odeme-sekli', 'Ödeme şekli', null, null),
    satir('teslim-sekli', 'Teslim şekli', null, null),
    satir('teslim', 'Teslim günü', k?.sart.teslimGunu != null ? `${fmtInt(k.sart.teslimGunu)} gün` : null, e?.sart.teslimGunu != null ? `${fmtInt(e.sart.teslimGunu)} gün` : null),
    satir('son', 'Teklif son tarihi', fmtDate(k?.sart.gecerlilikTarihi ?? null), fmtDate(e?.sart.gecerlilikTarihi ?? null)),
  ]
  const hucre = (v: ReactNode | null, farkli: boolean) =>
    v === null ? (
      <NoData />
    ) : (
      <span className="dui-num">
        {farkli && <span className="dui-pivot__nokta dui-pivot__nokta--uyari" role="img" aria-label="farklı şart" />}
        {v}
      </span>
    )
  const ayni = k !== null && e !== null && k.id === e.id
  const cols: Column<Satir>[] = [
    { key: 'sart', header: 'Şart', cell: (r) => r.ad, width: 'minmax(120px, 1fr)', phoneSlot: 'title' },
    // Tur 63-E EK-2: başlık sabit kısa (tedarikçi adı başlığı veriden genişletmez) — ad ipucunda
    { key: 'kazanan', header: 'Kazanan', ...(k ? { info: `Kazanan: ${k.supplier ?? '—'}` } : {}), text: () => k?.supplier ?? '', cell: (r) => hucre(r.a, false), width: 'minmax(120px, 1fr)', phoneSlot: 'meta' },
    ...(ayni ? [] : [{ key: 'enucuz', header: 'En ucuz fiyat', ...(e ? { info: `En ucuz fiyat: ${e.supplier ?? '—'}` } : {}), text: () => e?.supplier ?? '', cell: (r: Satir) => hucre(r.b, r.farkli), width: 'minmax(120px, 1fr)', phoneSlot: 'value' as const }]),
  ]
  return (
    <div data-testid="grup-sart-tablosu">
      {k && <span className="dui-card__sub">Kazanan: {tedarikci(k)}{e && !ayni && <> · en ucuz fiyat: {tedarikci(e)}</>}</span>}
      <DataTable rows={satirlar} columns={cols} rowKey={(r) => r.key} label="Kazanan ve en ucuz fiyatın ticari şartları" minWidth={420} />
    </div>
  )
}
