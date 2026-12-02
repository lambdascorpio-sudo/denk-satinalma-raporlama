import { tesisKirilimKolonu } from './satinalma/tabloFiltreBag'
import { useState, type ReactNode } from 'react'
import { useSearchParams } from 'react-router'
import { useQuery } from '@tanstack/react-query'
import { apiGet, buildUrl } from '../api/client'
import { useApiGet } from '../api/query'
import { errorCode, errorText } from '../components/ErrorBox'
import { useDisaAktar } from '../components/indirme'
import { useExcelEylemi } from '../components/IndirmeBildirimi'
import { useCurrentUser } from '../auth/MeContext'
import { useFilters, useTesisKapisi } from '../shell/filters'
import { useDrawerStack } from '../drawer/drawerState'
import {
  BulguSatiri,
  ActionBar,
  EmptyState,
  ErrorState,
  FindingRow,
  ListFooter,
  NoData,
  NoticeCard,
  PageFrame,
  Skeleton,
  TabStripPanel,
  Tabs,
  fmtAmount,
  fmtDate,
  fmtInt,
  type Column,
  type SentencePart,
  type TabsItem,
  useListeSayfasi,
} from '../ui'
import {
  parseOrderPage,
  parseRiskData,
  parseSupplierPage,
  riskIslemSayilari,
  type RiskData,
} from './satinalma/veri'
import { parseRiskTurleri, turSayisi, yapisalSutunlar, type Tur } from './satinalma/yapisal'
import { KatalogKilidi } from './satinalma/kilit'
import { GecikmisKalemGovde, parseGecikmisKalem } from './satinalma/gecikmisKalem'
import { FiltreliDataTable, tesisKirilimiVar, tesisKolonu } from './satinalma/tabloFiltreBag'
import { excelSatirSuzgeci, satirAnahtari } from '../ui/tabloKurali'
import { parseUyum, type Uyum } from './UyumPage'

/** Tanım metni API dayanağından gelir (Tur 4 M1: tanım ayarlarla değişir); gelmezse bu yazılır, uydurulmaz. */
export const TANIM_YOK = 'Tanım API dayanağında gelmedi.'
const tekKaynakTanim = (r: RiskData) => (r.singleTanim ? `Tek kaynak: ${r.singleTanim}.` : TANIM_YOK)

/**
 * Karar cümlesi kuralı: üç risk türü AYRI cümle parçasıdır, tutarları TOPLANMAZ (farklı birimler:
 * tek kaynak = maruz kalan harcama; faturası gelmemiş ve gecikmiş = açık tutar). Veri yoksa parça düşer.
 * (Tablet toplantı ekranı kullanır; Risk ekranında her sekmenin kendi bulgu satırı var.)
 */
export function buildRiskSentence(r: RiskData): SentencePart[] {
  const parts: SentencePart[] = []
  if (r.singleGroups !== null) {
    parts.push('Tek kaynaktan alınan ', {
      text: `${fmtInt(r.singleGroups)} ürün`,
      mono: true,
      title: 'Tek kaynak riski · tanım',
      detail: (
        <>
          {tekKaynakTanim(r)} {r.singleProductCount !== null && `Dönemde ${fmtInt(r.singleProductCount)} farklı ürün alındı.`}
        </>
      ),
    }, ' var')
  }
  if (r.lateItems !== null) {
    if (parts.length) parts.push('; ')
    parts.push('faturası gelmemiş (tümü) ', {
      text: `${fmtInt(r.lateItems)} kalem`,
      tone: r.lateItems > 0 ? 'uyari' : 'notr',
      mono: true,
      title: 'Faturası gelmemiş (tümü) · dayanak',
      detail: `${r.lateTanim ? `Tanım: ${r.lateTanim}` : 'Teslim alınmış, fatura durumu "Hiç" olan kalemler'}; ${fmtInt(r.lateSuppliers) ?? '—'} tedarikçide.`,
    }, ' bekliyor')
  }
  if (r.oldOrders !== null) {
    if (parts.length) parts.push('; ')
    // en eski TAM kümeden (sunucu); liste TRY'ye göre sıralı ve kesik olabilir → satırlardan hesaplanmaz
    const maxAge = r.oldMaxAge
    parts.push({
      text: `${fmtInt(r.oldOrders)} sipariş`,
      tone: r.oldOrders > 0 ? 'uyari' : 'notr',
      mono: true,
      title: 'Gecikmiş · dayanak',
      detail: `${r.oldTanim ? `Tanım: ${r.oldTanim}` : 'Tanım sunucudan gelmedi.'} (${fmtInt(r.oldItems) ?? '—'} kalem).${r.oldRefDate ? ` Veri tarihi ${r.oldRefDate}.` : ''}${r.oldFiltered ? '' : ' Bu sayı firma/yıl süzgecini almaz.'}`,
    }, r.oldThresholdDays !== null ? ` ${fmtInt(r.oldThresholdDays)} günü aştı` : ' gecikmiş (eşik bilinmiyor)')
    if (maxAge !== null) parts.push(`, en eskisi ${fmtInt(maxAge)} gündür teslim yok`)
  }
  if (parts.length) parts.push('.')
  return parts
}

type Old = RiskData['old'][number]
type Late = RiskData['late'][number]
type Single = RiskData['single'][number]
type Onay = Uyum['onaysiz']['rows'][number]

/**
 * Risk sekmeleri (mesaj10 N3): her tür bir sekme — önce İŞLEM gerektirenler (üst çubuk sayacına girer, tanım
 * `riskIslemSayilari`), sonra yapısal göstergeler (sayaca girmez), en sonda Kilitli. Tasarımdaki 8 türün 8'i de kodda var.
 */
export const RISK_SEKME = [
  { key: 'tek', label: 'Tek kaynak', islem: true },
  { key: 'gecikmis', label: 'Gecikmiş', islem: true },
  { key: 'faturasiz', label: 'Faturası gelmemiş', islem: true },
  { key: 'onay', label: 'Onay kaydı boş', islem: true },
  // Mesaj 14 N1 + KAPI 1: kalem düzeyi, Risk sayacına girer (termin yoksa kilitli — sayaca katkısı yok)
  { key: 'gecikmis_kalem', label: 'Gecikmiş açık kalem', islem: true },
  { key: 'yogunlasma', label: 'Yoğunlaşma', islem: false },
  { key: 'dovizli_taahhut', label: 'Dövizli taahhüt', islem: false },
  { key: 'kilit_kisi', label: 'Kilit kişi', islem: false },
  { key: 'oynak_tek_kaynak', label: 'Oynak tek kaynak', islem: false },
  { key: 'kilitli', label: 'Kilitli', islem: false },
] as const
export type RiskSekme = (typeof RISK_SEKME)[number]['key']
const parseSekme = (v: string | null): RiskSekme => (RISK_SEKME.some((t) => t.key === v) ? (v as RiskSekme) : 'tek')

/**
 * Sunucu risk listesi: ilk istek 20 satır (uç varsayılanı); "sonrakini yükle" 50 artırır. Uç tek istekte en çok 500 verir
 * (`limit` ≤500) ama `offset` alır — 500'ü aşan liste 500'lük sayfalarla birleştirilir; tavan yok (Mesaj 40: satırlar
 * sessiz kesilmez).
 */
const ILK = 20
const ADIM = 50
const UST = 500

/** `limit` satırı 500'lük `offset` sayfalarıyla çeker; üç liste (tek kaynak, gecikmiş, faturasız) sayfa sayfa birleşir. */
export async function riskSayfalari(sorgu: Record<string, unknown>, limit: number, getir: (q: Record<string, unknown>) => Promise<unknown>): Promise<RiskData | null> {
  const sayfalar: RiskData[] = []
  for (let offset = 0; offset < limit; offset += UST) {
    const adet = Math.min(UST, limit - offset)
    const d = parseRiskData(await getir({ ...sorgu, limit: adet, ...(offset ? { offset } : {}) }))
    if (!d) break
    sayfalar.push(d)
    // üç listenin hiçbiri sayfayı doldurmadıysa sonrası yok
    if (Math.max(d.single.length, d.old.length, d.late.length) < adet) break
  }
  const [ilk, ...kalan] = sayfalar
  if (!ilk) return null
  return { ...ilk, single: [ilk.single, ...kalan.map((d) => d.single)].flat(), old: [ilk.old, ...kalan.map((d) => d.old)].flat(), late: [ilk.late, ...kalan.map((d) => d.late)].flat() }
}
/** Gecikmiş açık kalem listesi sayfa boyu (uç varsayılanı 50, üst sınır 500). */
const GK_ILK = 50
/** tümü yüklenirken sayfa boyu (uç üst sınırı) */
const GK_SAYFA = 500

const say = (n: number | null, birim: string) => (n === null ? null : `${fmtInt(n)} ${birim}`)

/** Ekran tablosu filtresi → Excel satır anahtarı (sunucu `export._RISK_ANAHTAR` ile aynı). */
export function riskSatirAnahtari(sekme: string, r: unknown): string {
  const o = (r ?? {}) as Record<string, unknown>
  switch (sekme) {
    case 'tek':
      return satirAnahtari(o.productId ?? o.product)
    case 'gecikmis':
    case 'onay':
      return satirAnahtari(o.orderId)
    case 'faturasiz':
      return satirAnahtari(o.supplierId ?? o.supplier)
    case 'gecikmis_kalem':
      return satirAnahtari(o.itemId)
    case 'yogunlasma':
      return satirAnahtari(o.company_id, o.grup)
    case 'dovizli_taahhut':
      // ekrandaki '—' (boş para birimi) değil sunucunun ham değeri — sunucu `satir_anahtari(currency)` ile aynı
      return satirAnahtari('kaynakPb' in o ? o.kaynakPb : o.currency)
    case 'kilit_kisi':
      return satirAnahtari(o.firma, o.grup, o.rol)
    default:
      return satirAnahtari(o.productId)
  }
}

/** Açık sekmenin tablosundaki satır sayısı (veri gelmediyse null). */
/** Risk Excel kilidi (Tur 61-E3, tek kaynak): Kilitli sekmesinde tablo yok; açık sekmede görünen satır 0 ise indirilecek
 *  bir şey yok. `null` = açık (düğme ve `e` çalışır). Satır sayısı bilinmiyorsa (yükleniyor) kilit yok. */
export function riskExcelKilidi(kartPaneli: boolean, gorunenSatir: number | null): string | null {
  if (kartPaneli) return 'Kilitli türlerde tablo yok'
  return gorunenSatir === 0 ? 'İndirilecek satır yok' : null
}

function sekmeSatirAdedi(
  sekme: RiskSekme,
  d: { liste: RiskData | null; uyum: Uyum | null; gk: { satirlar: unknown[] } | null; yt: ReturnType<typeof parseRiskTurleri> | null },
): number | null {
  switch (sekme) {
    case 'tek':
      return d.liste ? d.liste.single.length : null
    case 'gecikmis':
      return d.liste ? d.liste.old.length : null
    case 'faturasiz':
      return d.liste ? d.liste.late.length : null
    case 'onay':
      return d.uyum ? d.uyum.onaysiz.rows.length : null
    case 'gecikmis_kalem':
      return d.gk ? d.gk.satirlar.length : null
    case 'yogunlasma':
      return d.yt ? d.yt.yogun.length : null
    case 'dovizli_taahhut':
      return d.yt ? d.yt.doviz.length : null
    case 'kilit_kisi':
      return d.yt ? d.yt.kisi.length : null
    case 'oynak_tek_kaynak':
      return d.yt ? d.yt.oynak.length : null
    default:
      return null
  }
}

export function RiskPage() {
  const [tabloSayfasi, setTabloSayfasi] = useListeSayfasi()
  const { apiQuery } = useFilters()
  const me = useCurrentUser()
  const [sp, setSp] = useSearchParams()
  const sekme = parseSekme(sp.get('tur'))
  const [limit, setLimit] = useState(ILK)
  const [limitAnahtar, setLimitAnahtar] = useState(JSON.stringify(apiQuery))
  const [gkLimit, setGkLimit] = useState(GK_ILK)
  const [gkTed, setGkTed] = useState<number | null>(null)
  const [gkFirma, setGkFirma] = useState<number | null>(null)
  const [gkTesis, setGkTesis] = useState<number | null>(null)
  // Tablo filtresi listenin TAMAMINDA (Z1): filtre kurulunca kalan sayfalar `offset` ile sırayla gelir (uç sayfa ≤500)
  const [gkTumu, setGkTumu] = useState(false)
  // ekrandaki tablo filtresi (istemci) → Excel satırları; sekme değişince tablo kendi bildirir (null)
  const [suz, setSuz] = useState<{ rows: unknown[]; etiketler: string[] } | null>(null)
  const setSuzulmus = (rows: unknown[] | null, etiketler: string[]) => setSuz(rows ? { rows, etiketler } : null)
  const suzgecAnahtar = JSON.stringify(apiQuery)
  if (limitAnahtar !== suzgecAnahtar) {
    // süzgeç değişince liste başa döner
    setLimitAnahtar(suzgecAnahtar)
    setLimit(ILK)
    setGkLimit(GK_ILK)
    setGkTumu(false)
  }
  // sayılar: üst çubuk sayacıyla AYNI uçlar ve sorgu (önbellek paylaşılır) — tek tanım
  const q = useApiGet('/api/analytics/risk', { query: apiQuery })
  const genis = useQuery({
    queryKey: ['risk-sayfali', apiQuery, limit],
    enabled: limit > ILK,
    queryFn: ({ signal }) => riskSayfalari(apiQuery, limit, (query) => apiGet('/api/analytics/risk', { query }, signal)),
  })
  const uyumQ = useApiGet('/api/analytics/uyum', { query: apiQuery })
  const turQ = useApiGet('/api/analiz/risk-turleri', { query: apiQuery })
  const gkQ = useApiGet(
    '/api/analiz/gecikmis-kalem',
    { query: { ...apiQuery, limit: gkLimit, ...(gkTed !== null ? { supplier_id: gkTed } : {}), ...(gkFirma !== null ? { firma_id: gkFirma } : {}), ...(gkTesis !== null ? { tesis_id: gkTesis } : {}) } },
    { enabled: sekme === 'gecikmis_kalem' },
  )
  const gkTumQ = useQuery({
    queryKey: ['gecikmis-kalem-tumu', apiQuery, gkTed, gkFirma, gkTesis],
    enabled: gkTumu && sekme === 'gecikmis_kalem',
    queryFn: async ({ signal }) => {
      const satirlar: NonNullable<ReturnType<typeof parseGecikmisKalem>>['satirlar'] = []
      for (let offset = 0; ; offset += GK_SAYFA) {
        const d = parseGecikmisKalem(
          await apiGet(
            '/api/analiz/gecikmis-kalem',
            { query: { ...apiQuery, limit: GK_SAYFA, offset, ...(gkTed !== null ? { supplier_id: gkTed } : {}), ...(gkFirma !== null ? { firma_id: gkFirma } : {}), ...(gkTesis !== null ? { tesis_id: gkTesis } : {}) } },
            signal,
          ),
        )
        if (!d) return null
        satirlar.push(...d.satirlar)
        if (!d.satirlar.length || satirlar.length >= (d.sayi ?? 0)) return { ...d, satirlar }
      }
    },
    staleTime: 60_000,
  })
  const gkSayfa = gkQ.data !== undefined ? parseGecikmisKalem(gkQ.data) : null
  const gk = gkTumu && gkTumQ.data ? gkTumQ.data : gkSayfa
  const { open } = useDrawerStack()
  const [resolveMsg, setResolveMsg] = useState<string | null>(null)
  const r = q.data ? parseRiskData(q.data) : null
  // göreli tarih filtresi (son 30 gün…) sunucu gibi VERİ tarihine göre (bugüne göre değil): risk ucunun basis.reference_date'i
  const riskRef = (() => {
    const b = (q.data as { basis?: { old_pending_orders?: { reference_date?: unknown } } } | undefined)?.basis?.old_pending_orders?.reference_date
    return typeof b === 'string' ? b : null
  })()
  const liste = limit > ILK && genis.data ? genis.data : r
  const uyum = uyumQ.data !== undefined ? parseUyum(uyumQ.data) : null
  const yt = turQ.data !== undefined ? parseRiskTurleri(turQ.data) : null
  const sayilar = riskIslemSayilari(r, uyumQ.data)
  const tur = (key: string): Tur | undefined => yt?.turler.find((t) => t.key === key)

  const setSekme = (k: RiskSekme) => {
    setResolveMsg(null)
    setSp((prev) => {
      const n = new URLSearchParams(prev)
      if (k === 'tek') n.delete('tur')
      else n.set('tur', k)
      return n
    })
  }

  async function openOrder(o: Old) {
    setResolveMsg(null)
    // E7: risk ucu sipariş kimliği veriyor — ada göre arama yalnız eski yanıt için yedek.
    if (o.orderId !== null) return open({ kind: 'siparis', id: o.orderId })
    if (!o.orderNo) return
    try {
      const page = parseOrderPage(await apiGet('/api/orders/', { query: { search: o.orderNo, page_size: 50 } }))
      const hits = page.rows.filter((x) => x.orderNo === o.orderNo && (!o.supplier || x.supplier === o.supplier))
      if (hits.length === 1 && hits[0]) open({ kind: 'siparis', id: hits[0].id })
      else setResolveMsg(`${o.orderNo} numaralı sipariş tek kayda eşlenemedi (${hits.length} eşleşme). Risk ucu sipariş kimliği vermiyor.`)
    } catch (e) {
      setResolveMsg(errorText(e))
    }
  }
  async function openSupplier(l: Late) {
    setResolveMsg(null)
    if (l.supplierId !== null) return open({ kind: 'tedarikci', id: l.supplierId })
    if (!l.supplier) return
    try {
      const page = parseSupplierPage(await apiGet('/api/suppliers/', { query: { search: l.supplier, page_size: 20 } }))
      const hits = page.rows.filter((x) => x.name === l.supplier)
      if (hits.length === 1 && hits[0]) open({ kind: 'tedarikci', id: hits[0].id })
      else setResolveMsg(`“${l.supplier}” tek tedarikçiye eşlenemedi (${hits.length} eşleşme). Risk ucu tedarikçi kimliği vermiyor.`)
    } catch (e) {
      setResolveMsg(errorText(e))
    }
  }

  // ── sekme etiketleri: sayı kendi biriminde; türler toplanmaz ──
  const sayiMetni: Record<RiskSekme, string | null> = {
    tek: say(sayilar.tekKaynak, 'ürün'),
    gecikmis: say(sayilar.gecikmis, 'sipariş'),
    faturasiz: say(sayilar.faturasiz, 'tedarikçi'),
    onay: say(sayilar.onayBos, 'sipariş'),
    gecikmis_kalem: sayilar.gecikmisKalemKilitli ? 'kilitli' : say(sayilar.gecikmisKalem, 'kalem'),
    yogunlasma: tur('yogunlasma') ? turSayisi(tur('yogunlasma') as Tur) : null,
    dovizli_taahhut: tur('dovizli_taahhut') ? turSayisi(tur('dovizli_taahhut') as Tur) : null,
    kilit_kisi: tur('kilit_kisi') ? turSayisi(tur('kilit_kisi') as Tur) : null,
    oynak_tek_kaynak: tur('oynak_tek_kaynak') ? turSayisi(tur('oynak_tek_kaynak') as Tur) : null,
    kilitli: yt ? `${fmtInt(yt.kilitli.length)} tür` : null,
  }
  const yukleniyor = (k: RiskSekme) =>
    k === 'onay' ? uyumQ.isPending : RISK_SEKME.find((t) => t.key === k)?.islem ? q.isPending : turQ.isPending
  const sekmeler: TabsItem<RiskSekme>[] = RISK_SEKME.map((t) => ({
    key: t.key,
    label: t.label,
    icon: t.key === 'kilitli' ? 'lock' : undefined,
    // yüklenirken sayı yazılmaz (boş); yanıt geldi ama sayı yoksa "veri yok"
    count: yukleniyor(t.key) ? '…' : sayiMetni[t.key],
    tone: t.key === sekme && t.islem ? 'kritik' : undefined,
    hint: t.islem ? 'işlem gerektirir · üst çubuk Risk sayacına girer' : t.key === 'kilitli' ? 'veri gelince açılır' : 'yapısal gösterge · sayaca girmez',
  }))

  // ── sütunlar ──
  const oldCols: Column<Old>[] = [
    { key: 'no', tur: 'kod', header: 'Sipariş', cell: (o) => o.orderNo ?? <NoData />, width: '130px', mono: true, phoneSlot: 'meta' },
    { key: 'ted', header: 'Tedarikçi', cell: (o) => <span className="dui-truncate" title={o.supplier ?? undefined}>{o.supplier ?? '—'}</span>, sortValue: (o) => o.supplier, width: 'minmax(180px, 2fr)', phoneSlot: 'title' },
    { key: 'onay', header: 'Onay', tur: 'tarih', cell: (o) => fmtDate(o.date) ?? <NoData />, sortValue: (o) => o.date, priority: 2 },
    ...(tesisKirilimiVar(r?.old ?? [], (o) => o.tesisKirilimi)
      ? [tesisKirilimKolonu<Old, Record<string, unknown>>((o) => o.tesisKirilimi, (k) => `${fmtAmount(k.total_spend as number | null, 'TL') ?? 'veri yok'} · ${fmtInt(k.pending_items as number | null) ?? '—'} kalem`)]
      : []),
    { key: 'gun', header: 'Açık gün', tur: 'sayi', cell: (o) => fmtInt(o.age) ?? <NoData />, sortValue: (o) => o.age, phoneSlot: 'badge' },
    { key: 'tutar', header: 'Açık tutar', tur: 'tutar', cell: (o) => fmtAmount(o.amount, 'TL') ?? <NoData />, sortValue: (o) => o.amount, phoneSlot: 'value' },
  ]
  const lateCols: Column<Late>[] = [
    { key: 'ted', header: 'Tedarikçi', cell: (l) => <span className="dui-truncate" title={l.supplier ?? undefined}>{l.supplier ?? '—'}</span>, sortValue: (l) => l.supplier, width: 'minmax(200px, 3fr)', phoneSlot: 'title' },
    { key: 'kalem', header: 'Kalem', tur: 'sayi', cell: (l) => fmtInt(l.count) ?? <NoData />, sortValue: (l) => l.count, phoneSlot: 'meta' },
    { key: 'tutar', header: 'Açık tutar', tur: 'tutar', cell: (l) => fmtAmount(l.amount, 'TL') ?? <NoData />, sortValue: (l) => l.amount, phoneSlot: 'value' },
  ]
  const singleCols: Column<Single>[] = [
    { key: 'urun', header: 'Ürün / hizmet', cell: (s) => <span className="dui-truncate" title={s.product ?? undefined}>{s.product ?? '—'}</span>, sortValue: (s) => s.product, width: 'minmax(220px, 3fr)', phoneSlot: 'title' },
    { key: 'ted', header: 'Tek tedarikçi', cell: (s) => <span className="dui-truncate" title={s.supplier ?? undefined}>{s.supplier ?? <NoData />}</span>, sortValue: (s) => s.supplier, width: 'minmax(160px, 2fr)', priority: 2 },
    { key: 'tutar', header: 'Maruz harcama', info: 'Maruz kalan harcama (TL)', tur: 'tutar', cell: (s) => fmtAmount(s.spend, 'TL') ?? <NoData />, sortValue: (s) => s.spend, phoneSlot: 'value' },
  ]
  const tesisAcik = useTesisKapisi()
  const onayCols: Column<Onay>[] = [
    { key: 'no', tur: 'kod', header: 'Sipariş', cell: (o) => o.orderNo ?? <NoData />, width: '130px', mono: true, phoneSlot: 'meta' },
    { key: 'ted', header: 'Tedarikçi', cell: (o) => <span className="dui-truncate" title={o.supplier ?? undefined}>{o.supplier ?? '—'}</span>, sortValue: (o) => o.supplier, width: 'minmax(180px, 2fr)', phoneSlot: 'title' },
    { key: 'firma', header: 'Firma', cell: (o) => <span className="dui-truncate">{o.company ?? '—'}</span>, sortValue: (o) => o.company, width: 'minmax(140px, 1.4fr)', priority: 2 },
    ...(tesisAcik ? [tesisKolonu<Onay>((o) => o.tesis)] : []),
    { key: 'tutar', header: 'Tutar', tur: 'tutar', cell: (o) => fmtAmount(o.tutar, 'TL') ?? <NoData />, sortValue: (o) => o.tutar, phoneSlot: 'value' },
  ]
  const ys = yapisalSutunlar(tesisKirilimiVar<{ tesisKirilimi: readonly unknown[] }>([...(yt?.yogun ?? []), ...(yt?.doviz ?? []), ...(yt?.kisi ?? [])], (x) => x.tesisKirilimi))

  // açık sekmenin veri durumu (yükleniyor / alınamadı) — Excel kilidi bunu bilmeden bayat veriden karar vermesin (Tur 61-H)
  let durum: ReactNode = null
  const hata = (baslik: string, e: unknown, yeniden: () => void) => (
    <ErrorState title={baslik} message={`${errorText(e)} — ekranda eski sayı bırakılmaz.`} code={errorCode(e)} onRetry={yeniden} />
  )
  if (RISK_SEKME.find((t) => t.key === sekme)?.islem && sekme !== 'onay' && sekme !== 'gecikmis_kalem') {
    if (q.isPending) durum = <Skeleton layout="tablo" label="Risk listesi yükleniyor" />
    else if (q.isError || !r || !liste) durum = hata('Risk verisi alınamadı', q.error, () => void q.refetch())
  }
  if (sekme === 'onay') {
    if (uyumQ.isPending) durum = <Skeleton layout="tablo" label="Onay kaydı listesi yükleniyor" />
    else if (uyumQ.isError || !uyum) durum = hata('Onay kaydı verisi alınamadı', uyumQ.error, () => void uyumQ.refetch())
  }
  if (sekme === 'gecikmis_kalem') {
    if (gkQ.isPending) durum = <Skeleton layout="tablo" label="Gecikmiş açık kalemler yükleniyor" />
    else if (gkQ.isError || !gk) durum = hata('Gecikmiş açık kalem verisi alınamadı', gkQ.error, () => void gkQ.refetch())
  }
  if (!RISK_SEKME.find((t) => t.key === sekme)?.islem) {
    if (turQ.isPending) durum = <Skeleton layout="tablo" label="Yapısal türler yükleniyor" />
    else if (turQ.isError || !yt) durum = hata('Yapısal türler alınamadı', turQ.error, () => void turQ.refetch())
  }

  const kartPaneli = sekme === 'kilitli'
  // açık sekmenin tablosunda (tablo filtresi sonrası) satır yoksa Excel kilitli + neden (eski çatıdaki "pasif" kuralı).
  // Tur 61-E3: kilit TEK kaynak — eylem çubuğundaki düğme de `e` kısayolu da bu nedene uyar (boş dosya inmez).
  // Tur 61-H (DOGRULAMA-61B Ş4): veri yükleniyor ya da alınamadıysa (eski veri önbellekte dursa da) satır sayısı BİLİNMİYOR
  // → kilit yok; tablo süzgeci (`suz`) de o eski satırlardandır, ondan önce bakılır.
  const gorunenSatir = durum ? null : suz ? suz.rows.length : sekmeSatirAdedi(sekme, { liste, uyum, gk, yt })
  const excelKilitNedeni = riskExcelKilidi(kartPaneli, gorunenSatir)
  // Tur 19A1 dışa aktarma: AÇIK sekmenin tablosu, ekrandaki süzgeç (yıl/firma/alan + gecikmiş kalem sekme süzgeci) ile;
  // Kilitli sekmesinde tablo yok → düğme ve `e` yok. Tabloda seçim yok (seçim Excel'i bu ekranda uygulanmaz).
  const disaAktar = useDisaAktar({
    secimSayisi: 0,
    secimUrl: null,
    listeUrl: kartPaneli
      ? null
      : buildUrl('/api/export/risk.xlsx', null, {
          ...apiQuery,
          sekme,
          ...(sekme === 'gecikmis_kalem' ? { supplier_id: gkTed ?? undefined, firma_id: gkFirma ?? undefined, tesis_id: gkTesis ?? undefined } : {}),
          ...excelSatirSuzgeci(suz ? suz.rows.map((x) => riskSatirAnahtari(sekme, x)) : null, suz?.etiketler),
        }),
    kisayol: excelKilitNedeni === null,
  })
  // Mesaj 40 (Tur 52 P1): Excel eylem çubuğunda (AÇIK sekmenin tablosu; uç tek sekmeyi verir). Kilitli sekmesinde tablo
  // yok → kilitli + neden (gizlenmez)
  const excelSpec = useExcelEylemi(disaAktar, { testId: 'risk-excel' })

  // ── sekme içeriği: bulgu cümlesi + ayrıntı + liste + alt çubuk sayısı ──
  let cumle: string | null = null
  let ayrinti: ReactNode = null
  let govde: ReactNode = null
  let sayac: string | null = null
  let dahaFazla: { label: string; busy: boolean; onLoad: () => void } | null = null
  const ipuclari = [
    { keys: ['j', 'k'], label: 'gezin' },
    { keys: ['↵'], label: 'aç' },
    ...(sekme === 'kilitli' ? [] : [{ keys: ['e'], label: 'dışa aktar' }]),
  ]
  const riskListe = <T,>(satir: T[], toplam: number | null, birim: string) => {
    sayac = `${fmtInt(satir.length)} / ${fmtInt(toplam) ?? '—'} ${birim}`
    if (toplam !== null && satir.length < toplam)
      dahaFazla = { label: `Sonraki ${fmtInt(Math.min(ADIM, toplam - satir.length))} ${birim}`, busy: genis.isFetching, onLoad: () => setLimit((n) => n + ADIM) }
  }

  if (!durum && r && liste && sekme === 'tek') {
    cumle = `${fmtInt(r.singleGroups) ?? '—'} ürün tek tedarikçiden alınıyor; maruz kalan harcama ${fmtAmount(r.singleAmount, 'TL') ?? 'veri yok'}.`
    ayrinti = (
      <ul className="dui-stack">
        <li>{tekKaynakTanim(r)}</li>
        {r.singleProductCount !== null && <li>Dönemde {fmtInt(r.singleProductCount)} farklı ürün alındı.</li>}
        <li>Liste maruz kalan harcamaya (TL karşılığı) göre sıralı · satır → ürün.</li>
      </ul>
    )
    riskListe(liste.single, r.singleGroups, 'ürün')
    govde = (
      <FiltreliDataTable refTarih={riskRef} tablo="risk-tek" onSuz={setSuzulmus} rows={liste.single} columns={singleCols} rowKey={(s) => String(s.productId ?? s.product)} label="Tek kaynaklı ürünler"
        onOpen={(s) => { if (s.productId !== null) open({ kind: 'urun', id: s.productId }) }}
        height="fill" onSayfa={setTabloSayfasi} minWidth={420} empty={<EmptyState kind="veri-yok" title="Tek kaynaklı ürün yok">Hesaplandı; bu süzgeçte kayıt yok (gerçek sıfır).</EmptyState>} />
    )
  } else if (!durum && r && liste && sekme === 'gecikmis') {
    cumle = `${fmtInt(r.oldOrders) ?? '—'} sipariş ${r.oldThresholdDays !== null ? `${fmtInt(r.oldThresholdDays)} günü aştı` : 'gecikmiş (eşik bilinmiyor)'}; açık tutar ${fmtAmount(r.oldAmount, 'TL') ?? 'veri yok'}${r.oldMaxAge !== null ? `, en eskisi ${fmtInt(r.oldMaxAge)} gündür teslim yok` : ''}.`
    ayrinti = (
      <ul className="dui-stack">
        <li>{r.oldTanim ? `Tanım: ${r.oldTanim}` : 'Tanım sunucudan gelmedi.'} ({fmtInt(r.oldItems) ?? '—'} kalem)</li>
        <li>Gün veri tarihine göre{r.oldRefDate ? ` (${r.oldRefDate})` : ''}.{r.oldFiltered ? '' : ' Bu sayı firma/yıl süzgecini almaz.'}</li>
        <li>Liste açık tutara (TL karşılığı) göre sıralı · satır → sipariş.</li>
      </ul>
    )
    riskListe(liste.old, r.oldOrders, 'sipariş')
    govde = (
      <FiltreliDataTable refTarih={riskRef} tablo="risk-gecikmis" onSuz={setSuzulmus} rows={liste.old} columns={oldCols} rowKey={(o) => String(o.orderId ?? `${o.orderNo}-${o.supplier}`)} label="Gecikmiş siparişler"
        onOpen={(o) => void openOrder(o)} height="fill" onSayfa={setTabloSayfasi} minWidth={640} initialSort={{ key: 'tutar', dir: 'desc' }}
        empty={<EmptyState kind="veri-yok" title="Gecikmiş sipariş yok">Hesaplandı; bu süzgeçte kayıt yok (gerçek sıfır).</EmptyState>} />
    )
  } else if (!durum && r && liste && sekme === 'faturasiz') {
    cumle = `${fmtInt(r.lateItems) ?? '—'} kalem teslim alındı, faturası gelmedi — ${fmtInt(r.lateSuppliers) ?? '—'} tedarikçide; açık tutar ${fmtAmount(r.lateAmount, 'TL') ?? 'veri yok'}.`
    ayrinti = (
      <ul className="dui-stack">
        <li>{r.lateTanim ? `Tanım: ${r.lateTanim}` : 'Teslim alınmış, fatura durumu "Hiç" olan kalemler.'}</li>
        <li>Liste tedarikçi başına · açık tutar TL karşılığı · satır → tedarikçi.</li>
      </ul>
    )
    riskListe(liste.late, r.lateSuppliers, 'tedarikçi')
    govde = (
      <FiltreliDataTable refTarih={riskRef} tablo="risk-faturasiz" onSuz={setSuzulmus} rows={liste.late} columns={lateCols} rowKey={(l) => String(l.supplierId ?? l.supplier)} label="Faturası gelmemiş tedarikçiler"
        onOpen={(l) => void openSupplier(l)} height="fill" onSayfa={setTabloSayfasi} minWidth={480} empty={<EmptyState kind="veri-yok" title="Faturası gelmemiş kalem yok">Hesaplandı; bu süzgeçte kayıt yok (gerçek sıfır).</EmptyState>} />
    )
  } else if (!durum && uyum && sekme === 'onay') {
    const on = uyum.onaysiz
    cumle = `${on.esik ?? 'Eşik'} üstü ${fmtInt(on.siparis)} siparişte onay kaydı boş; toplam ${fmtAmount(on.toplam, 'TL') ?? 'veri yok'}. Onaysız demek değildir.`
    ayrinti = (
      <ul className="dui-stack">
        <li>Onay bilgisi alanı boş ve sipariş tutarı eşiğin üstünde (eşik Ayarlar’dan). ERP’ye yazılmamış olabilir.</li>
        {on.kurYok > 0 && <li>Kur yok {fmtInt(on.kurYok)} sipariş değerlendirilemedi.</li>}
        {on.eksi > 0 && <li>Eksi tutarlı (iade) {fmtInt(on.eksi)} sipariş listeye girmez.</li>}
        <li>Yer tutucu onaylı sipariş bu listede değil (Süreç ve uyum ekranında ayrı sayılır).</li>
      </ul>
    )
    sayac = `${fmtInt(on.rows.length)} / ${fmtInt(on.siparis)} sipariş`
    govde = (
      <FiltreliDataTable refTarih={riskRef} tablo="risk-onay" onSuz={setSuzulmus} rows={on.rows} columns={onayCols} rowKey={(o) => String(o.orderId ?? o.orderNo)} label="Onay kaydı boş siparişler"
        onOpen={(o) => { if (o.orderId !== null) open({ kind: 'siparis', id: o.orderId }) }}
        height="fill" onSayfa={setTabloSayfasi} minWidth={560} empty={<EmptyState kind="veri-yok" title="Eşik üstü onay kaydı boş sipariş yok">Hesaplandı; bu süzgeçte kayıt yok (gerçek sıfır).</EmptyState>} />
    )
  } else if (!durum && gk && sekme === 'gecikmis_kalem') {
    cumle =
      gk.durum === 'kilitli'
        ? 'Gecikmiş açık kalem hesaplanamaz: söz verilen teslim tarihi (termin) yüklenmedi. Sayı gösterilmez; 0 değildir.'
        : gk.sayi === 0
          ? `Gecikmiş açık kalem yok; ${fmtInt(gk.terminliAcik) ?? '—'} terminli açık kalemin hepsi süresi içinde.`
          : `${fmtInt(gk.sayi) ?? '—'} kalemin termini geçti, teslimi tamamlanmadı; açık tutar ${fmtAmount(gk.tutar, 'TL') ?? 'veri yok'}, ortalama gecikme ${gk.ortGecikme !== null ? `${fmtInt(Math.round(gk.ortGecikme))} gün` : 'veri yok'}.`
    ayrinti = (
      <ul className="dui-stack">
        <li>{gk.kural ? `Tanım: ${gk.kural}.` : TANIM_YOK}</li>
        {gk.tutarKurali && <li>Tutar: {gk.tutarKurali}.</li>}
        <li>Gün veri tarihine göre{gk.refDate ? ` (${gk.refDate})` : ''}. İptal edilen kalem hiçbir sayaca girmez. Liste gecikmeye göre sıralı · satır → kalem.</li>
      </ul>
    )
    if (gk.durum === 'hesaplandi' && gk.sayi) {
      sayac = `${fmtInt(gk.satirlar.length)} / ${fmtInt(gk.sayi)} kalem`
      if (gk.satirlar.length < gk.sayi && gkLimit < UST)
        dahaFazla = { label: `Sonraki ${fmtInt(Math.min(ADIM, UST - gkLimit))} kalem`, busy: gkQ.isFetching, onLoad: () => setGkLimit((n) => Math.min(UST, n + ADIM)) }
    }
    govde = (
      <GecikmisKalemGovde g={gk} tedarikci={gkTed} firma={gkFirma} tesis={gkTesis} onSuz={setSuzulmus}
        tamYuklu={gk.sayi === null || gk.satirlar.length >= gk.sayi} tumunuYukle={() => setGkTumu(true)}
        onTedarikci={(id) => { setGkTed(id); setGkLimit(GK_ILK) }} onFirma={(id) => { setGkFirma(id); setGkTesis(null); setGkLimit(GK_ILK) }}
        onTesis={(id) => { setGkTesis(id); setGkLimit(GK_ILK) }}
        onOpen={(x) => open({ kind: 'kalem', id: x.itemId })} />
    )
  } else if (!durum && yt && sekme === 'kilitli') {
    cumle = `${fmtInt(yt.kilitli.length)} risk türü veri gelince açılır; boş tablo gösterilmez.`
    govde = (
      <div className="dui-grid-2" data-testid="risk-kilitli">
        {yt.kilitli.map((k) => (
          <KatalogKilidi key={k.key} sutun={k.sutun} title={k.baslik} need={`${k.gereken} sütunu`}>
            {k.neden}
          </KatalogKilidi>
        ))}
      </div>
    )
  } else if (!durum && yt) {
    const t = tur(sekme)
    const kural = yt.kurallar[sekme] ?? ''
    cumle = t ? `${RISK_SEKME.find((x) => x.key === sekme)?.label}: ${turSayisi(t) ?? 'veri yok'} · ${t.alt}. Yapısal gösterge — Risk sayacına girmez.` : null
    ayrinti = kural ? <p>{kural}</p> : null
    if (sekme === 'yogunlasma') {
      sayac = `${fmtInt(yt.yogun.length)} firma × kategori`
      govde = <FiltreliDataTable refTarih={riskRef} tablo="risk-yogunlasma" onSuz={setSuzulmus} rows={yt.yogun} columns={ys.yogun} rowKey={(x) => `${x.company_id}-${x.grup}`} label="Yoğunlaşma" onOpen={(x) => { if (x.company_id !== null) open({ kind: 'firma', id: x.company_id }) }} height="fill" onSayfa={setTabloSayfasi} minWidth={720} empty={<EmptyState kind="veri-yok" title="Eşik üstü firma × kategori yok" />} />
    } else if (sekme === 'dovizli_taahhut') {
      sayac = `${fmtInt(yt.doviz.length)} para birimi`
      govde = <FiltreliDataTable refTarih={riskRef} tablo="risk-dovizli" onSuz={setSuzulmus} rows={yt.doviz} columns={ys.doviz} rowKey={(x) => x.currency} label="Dövizli açık taahhüt" height="fill" onSayfa={setTabloSayfasi} minWidth={520} empty={<EmptyState kind="veri-yok" title="Dövizli açık sipariş yok" />} />
    } else if (sekme === 'kilit_kisi') {
      sayac = `${fmtInt(yt.kisi.length)} bağımlılık`
      govde = <FiltreliDataTable refTarih={riskRef} tablo="risk-kilit-kisi" onSuz={setSuzulmus} rows={yt.kisi} columns={ys.kisi} rowKey={(x) => `${x.firma}-${x.grup}-${x.rol}`} label="Kilit kişi" height="fill" onSayfa={setTabloSayfasi} minWidth={560} empty={<EmptyState kind="veri-yok" title="Eşik üstü tek kişi bağımlılığı yok" />} />
    } else {
      sayac = `${fmtInt(yt.oynak.length)} ürün`
      govde = <FiltreliDataTable refTarih={riskRef} tablo="risk-oynak" onSuz={setSuzulmus} rows={yt.oynak} columns={ys.oynak} rowKey={(x) => String(x.productId)} label="Oynak tek kaynak" onOpen={(x) => { if (x.productId !== null) open({ kind: 'urun', id: x.productId }) }} height="fill" onSayfa={setTabloSayfasi} minWidth={480} empty={<EmptyState kind="veri-yok" title="Eşik üstü oynak tek kaynak ürün yok" />} />
    }
  }

  const excelEylem = excelKilitNedeni ? { ...excelSpec, kilit: excelKilitNedeni } : excelSpec

  return (
      <PageFrame
        density="liste"
        className="page dui-listpage dui-ritim"
        yol="İzle"
        baslik="Risk"
        amac="Tek kaynak, gecikme, fatura ve onay riskleri; yapısal göstergeler ayrı"
        eylemler={
          <ActionBar eylemler={{ excel: { ...excelEylem, sayi: sayac } }} label="Risk eylemleri" />
        }
        sekmeler={<Tabs size="md" items={sekmeler} active={sekme} onChange={setSekme} label="Risk türleri" idBase="risk" />}
      >
        <BulguSatiri>
            <FindingRow
              sentence={cumle}
              detail={ayrinti ?? undefined}
              loading={!durum && !govde}
              storageKey={me ? `denk.bulgu.risk.${me.id}` : undefined}
              empty={durum ? 'Bu türün verisi alınamadı.' : undefined}
            />
        </BulguSatiri>
        {resolveMsg && (
          <NoticeCard kind="kismi" title="Çekmece açılamadı">
            {resolveMsg}
          </NoticeCard>
        )}
        <TabStripPanel idBase="risk" active={sekme}>
          {durum ?? govde}
        </TabStripPanel>
        {!kartPaneli && <ListFooter sayfa={tabloSayfasi} hints={ipuclari} count={sayac ?? undefined} more={dahaFazla} />}
      </PageFrame>
  )
}
