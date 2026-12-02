import { TelefonAraci } from '../ui/PageFrame'
import { useMemo, type ReactNode } from 'react'
import { useSearchParams } from 'react-router'
import { useSayfaCipi } from '../shell/FilterBar'
import { useSecim } from './secim/secimDeposu'
import { ListeBolumu, ListelerPaneli, useListeBolumu } from './secim/Listeler'
import { secimExcelUrl, useSecimEylemleri, useSeciminKaydetEylemi } from './secim/SecimParcalari'
import { useExcelEylemi } from '../components/IndirmeBildirimi'
import { useDisaAktar } from '../components/indirme'
import { KatalogKilidi } from './satinalma/kilit'
import { useInfiniteQuery } from '@tanstack/react-query'
import { apiGet, buildUrl } from '../api/client'
import { AramaSiniriNotu, AramaUyarisi, aramaSiniriHatasi, aramaSiniriMetni, errorCode, errorText } from '../components/ErrorBox'
import { useDrawerStack } from '../drawer/drawerState'
import { GradeText, useScorecards } from '../drawer/TedarikciCekmece'
import {
  BulguSatiri,
  ActionBar,
  DataTable,
  EmptyState,
  ErrorState,
  FiltreliTablo,
  KpiStrip,
  type KpiCardProps,
  ListFooter,
  NoData,
  NoticeCard,
  PageFrame,
  kapsamMetni,
  SelectionBar,
  Skeleton,
  Sparkline,
  StatusBadge,
  CellStack,
  fmtAmount,
  fmtDate,
  fmtInt,
  fmtPct,
  minTableWidth,
  parseTabloOzeti,
  TabloGorunumMenusu,
  type Column,
  type SortState,
  type TabloOzeti,
  useSutunGenislik,
  TabloArama,
  useTabloArama,
  useListeSayfasi,
} from '../ui'
import { useApiGet } from '../api/query'
import { otifKarti, useOtifDurumu, type OtifDurumu } from './SiparislerPage'
import { useFilters } from '../shell/filters'
import { parseSupplierPage, type Scorecard, type SupplierRow } from './satinalma/veri'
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
  useTabloAdresi,
  useTabloGorunumleri,
  useTabloKatalogu,
  type YerelSutun,
} from './satinalma/tabloFiltreBag'

const PAGE = 500
const SORT_API: Record<string, string> = { ad: 'name', tutar: 'total_spend', pay: 'spend_share', siparis: 'order_count', son: 'last_order_date' }

/** Sekme → API `sekme` (Tur 4 M1: app/routers/suppliers.py). */
export const TED_SEKME = [
  { key: 'tum', label: 'Tümü', api: undefined },
  { key: 'stratejik', label: 'Stratejik', api: 'stratejik' },
  { key: 'tek_kaynakli', label: 'Tek kaynaklı', api: 'tek_kaynakli' },
] as const
export type TedSekme = (typeof TED_SEKME)[number]['key']
export function parseTedSekme(v: string | null): TedSekme {
  return TED_SEKME.some((t) => t.key === v) ? (v as TedSekme) : 'tum'
}

/**
 * Mesaj 30 (G1): katalog kipi. Sayfanın zengin sütunları katalog sütunlarına (ya da yerel sütun olarak) bağlanır;
 * varsayılan görünüm eski tabloyla aynı sütunlar. Eski kısa sıralama anahtarı ↔ katalog anahtarı aynı `sort_by`'a gider
 * (katalog gelince liste yeniden istenmez).
 */
const ESKI_KATALOG: Record<string, string> = { ad: 'name', tutar: 'total_spend', pay: 'yerel_pay', egilim: 'yerel_egilim', risk: 'yerel_risk', siparis: 'order_count', son: 'last_order_date', otif: 'yerel_otif', karne: 'yerel_karne', zamaninda: 'yerel_zamaninda', durum: 'yerel_durum' }
const KATALOG_ESKI: Record<string, string> = Object.fromEntries(Object.entries(ESKI_KATALOG).map(([a, b]) => [b, a]))
export const TED_YEREL: YerelSutun[] = [
  { anahtar: 'yerel_pay', ad: 'Pay', tur: 'sayi', siralanir: true, grup: 'tutar', kural: 'tedarikçinin harcamasının süzgeçteki toplam harcamaya oranı' },
  { anahtar: 'yerel_egilim', ad: '6 ay', grup: 'tutar' },
  { anahtar: 'yerel_risk', ad: 'Risk' },
  { anahtar: 'yerel_otif', ad: 'Tam teslim', tur: 'sayi' },
  { anahtar: 'yerel_karne', ad: 'Karne' },
  { anahtar: 'yerel_zamaninda', ad: 'Zamanında ve tam', tur: 'sayi' },
  { anahtar: 'yerel_durum', ad: 'Durum', tur: 'durum' },
]
export const TED_VARSAYILAN = ['name', 'total_spend', 'yerel_pay', 'yerel_egilim', 'yerel_risk', 'order_count', 'last_order_date', 'yerel_otif', 'yerel_karne', 'yerel_zamaninda', 'yerel_durum']

/** Adresteki sıralama (eski kısa anahtar ya da katalog anahtarı); bozuksa harcama ↓. */
function parseSort(v: string | null): SortState {
  return parseTabloSiralama(v, { key: 'tutar', dir: 'desc' })
}
/** Sıralama → liste ucu: eski `sort_by` (iki kipte aynı) ya da katalog `siralama`. */
export function tedarikciSiralamasi(sort: SortState, katalog: Parameters<typeof sunucuSiralamasi>[0]): { sort_by?: string; sort_dir?: 'asc' | 'desc'; siralama?: string } {
  if (!sort) return {}
  const eski = SORT_API[sort.key] ?? SORT_API[KATALOG_ESKI[sort.key] ?? '']
  if (eski) return { sort_by: eski, sort_dir: sort.dir }
  const s = sunucuSiralamasi(katalog, sort)
  return s ? { siralama: s } : { sort_by: 'total_spend', sort_dir: 'desc' }
}

export type TedarikciSatiri = SupplierRow & { ham: Record<string, unknown> }
export function tedarikciSayfasi(raw: unknown): Omit<ReturnType<typeof parseSupplierPage>, 'rows'> & { rows: TedarikciSatiri[]; tabloOzet: TabloOzeti | null } {
  const p = parseSupplierPage(raw)
  const ham = hamSatirlar(raw, (r) => (typeof r.id === 'number' ? String(r.id) : null))
  const o = raw && typeof raw === 'object' ? (raw as Record<string, unknown>) : {}
  return { ...p, rows: p.rows.map((r) => ({ ...r, ham: ham.get(String(r.id)) ?? {} })), tabloOzet: parseTabloOzeti(o.tablo_ozet) }
}

function riskParcalari(r: SupplierRow): string[] {
  if (!r.risk) return []
  return [
    r.risk.single ? `${fmtInt(r.risk.single)} tek kaynak` : null,
    r.risk.delayed ? `${fmtInt(r.risk.delayed)} gecikmiş` : null,
    r.risk.uninvoiced ? `${fmtInt(r.risk.uninvoiced)} faturasız` : null,
  ].filter((x): x is string => x !== null)
}

function columns(sc: Map<number, Scorecard> | null): Column<SupplierRow>[] {
  return [
    {
      key: 'ad', tur: 'metin',
      header: 'Tedarikçi',
      // Uzun ad satırda kısalır; tam ad ve VKN araç ipucunda (tasarım: "uzun adlar kısaltılmaz, kırpılır").
      cell: (r) => (
        <span className="dui-truncate" title={[r.name, r.vkn ? `VKN ${r.vkn}` : null, r.orderCount !== null ? `${fmtInt(r.orderCount)} sipariş` : null].filter(Boolean).join(' · ')}>
          {r.name}
        </span>
      ),
      sortValue: (r) => r.name,
      width: 'minmax(220px, 3fr)',
      phoneSlot: 'title',
    },
    {
      key: 'tutar',
      header: 'Harcama (TL)',
      cell: (r) =>
        r.spend === null ? (
          <NoData />
        ) : (
          <span title={(r.missingRate ?? 0) > 0 ? `${fmtInt(r.missingRate)} döviz kaleminde kur yok; toplama girmedi` : 'kur çevrimli TL'}>
            {fmtAmount(r.spend)}
            {(r.missingRate ?? 0) > 0 ? '*' : ''}
          </span>
        ),
      sortValue: (r) => r.spend,
      tur: 'tutar',
      width: '120px',
      mono: true,
      phoneSlot: 'value',
    },
    { key: 'pay', header: 'Pay', tur: 'sayi', cell: (r) => fmtPct(r.share) ?? <NoData />, sortValue: (r) => r.share, priority: 2 },
    {
      key: 'egilim',
      header: '6 ay',
      cell: (r) =>
        r.trend6m.length === 0 ? (
          <NoData />
        ) : (
          <Sparkline values={r.trend6m.map((m) => m.spend)} width={72} height={18} label={`son 6 ay harcama: ${r.trend6m.map((m) => `${m.month} ${m.spend === null ? 'veri yok' : fmtAmount(m.spend)}`).join(', ')}`} />
        ),
      width: '84px',
      priority: 3,
    },
    {
      key: 'risk', tur: 'durum',
      header: 'Risk',
      // Tur 94-E (Tedarikçiler 1440: sütun sabit 270 px alt sınırla gereğinden genişti): genişlik içerikten ölçülür (`text`,
      // durum türü kesilmez, metin gibi 360'a büyümez); (i) rozet payını da ölçüme katar
      info: 'Açık riskler: tek kaynak ürün · gecikmiş sipariş · faturası gelmemiş sipariş sayısı',
      text: (r) => riskParcalari(r).join(' · '),
      cell: (r) => {
        if (!r.risk) return <NoData />
        const parts = riskParcalari(r)
        return parts.length ? (
          <span className="dui-truncate" title={parts.join(' · ')}>
            <StatusBadge kind="uyari">{parts.join(' · ')}</StatusBadge>
          </span>
        ) : (
          <span className="dui-card__sub">yok</span>
        )
      },
      width: 'minmax(120px, 1fr)',
      priority: 2,
    },
    { key: 'siparis', header: 'Sipariş', tur: 'sayi', cell: (r) => fmtInt(r.orderCount) ?? <NoData />, sortValue: (r) => r.orderCount, priority: 2 },
    { key: 'son', header: 'Son sipariş', tur: 'tarih', cell: (r) => fmtDate(r.lastOrder) ?? <NoData />, sortValue: (r) => r.lastOrder, priority: 3, phoneSlot: 'meta' },
    {
      key: 'otif',
      header: 'Tam teslim',
      cell: (r) => {
        const s = sc?.get(r.id)
        return s?.otif != null ? fmtPct(s.otif) : <span title="Karne yok ya da teslim durumu bilinmiyor">—</span>
      },
      tur: 'sayi',
      width: '70px',
      mono: true,
      priority: 2,
    },
    { key: 'karne', tur: 'kod', header: 'Karne', cell: (r) => <GradeText sc={sc?.get(r.id)} />, width: '64px', mono: true, priority: 2 },
    {
      // Mesaj 14 N2 + KAPI 2: Zamanında (gerçek OTIF) ayrı sütun, karne harfine KATILMAZ; dayanak altında, az veri renksiz işaret
      key: 'zamaninda',
      // Tur 63-E EK-2: "Tam teslim" başlığı OTIF sütununda da var (aynı başlık iki sütunda olmaz) — bu gerçek OTIF "Zamanında"
      header: 'Zamanında', info: 'Zamanında ve tam teslim',
      cell: (r) => <ZamanindaHucre sc={sc?.get(r.id)} />,
      tur: 'sayi',
      width: '120px',
      mono: true,
      priority: 2,
    },
    {
      key: 'durum', tur: 'durum',
      header: 'Durum',
      cell: (r) => (r.orderCount === 0 || r.orderCount === null ? <StatusBadge kind="bos">sipariş yok</StatusBadge> : r.groupCo ? <StatusBadge kind="notr">grup şirketi</StatusBadge> : null),
      width: '140px',
      phoneSlot: 'badge',
    },
  ]
}

/** Karne › Zamanında hücresi: oran + "N kalemden" (az veri işaretli, renksiz); veri yok ≠ %0. */
export function ZamanindaHucre({ sc }: { sc: Scorecard | undefined }) {
  if (!sc) return <span title="Karne yok (2'den az sipariş ya da karne alınamadı)">—</span>
  if (sc.zamaninda === null)
    return <CellStack primary={<NoData>veri yok</NoData>} secondary={sc.zamanindaNeden ?? 'termin yüklenmedi'} />
  return (
    <CellStack
      primary={fmtPct(sc.zamaninda)}
      secondary={`${fmtInt(sc.zamanindaN) ?? '—'} kalemden${sc.zamanindaAzVeri ? ' · az veri' : ''}`}
      title="Zamanında: termininde ve tam teslim edilen kalemlerin oranı. Karne harfine katılmaz; ayrı sütundur."
    />
  )
}

/** Liste süzgeç şeridi —sunucunun `basis.suzgec`'inden (tek kaynak: suppliers.SUZGEC_KURALI); gelmediyse yazılmaz. */
export function suzgecMetni(s: { uygulandi: boolean; kural: string | null } | null): string {
  if (!s) return ''
  if (!s.uygulandi) return 'Süzgeç seçili değil: liste tüm firma ve dönemlerdeki tedarikçileri gösterir. '
  return `Süzgeç uygulandı${s.kural ? ` (${s.kural})` : ''}. `
}

// ── KPI şeridi (Tur 10 T10B · mesaj10 N1) — `/api/suppliers/?ozet=true` ─────────────────────────────────────

export interface TedarikciOzeti {
  aktif: number | null
  ilkN: number | null
  ilkNTry: number | null
  toplamTry: number | null
  ilkNPct: number | null
  tekUrun: number | null
  tekTedarikci: number | null
  tekTry: number | null
  /** Tur 10 T10B3 (KAPI B3): tutara/paya girmeyen kursuz kalem — kapsam geneli ve tek kaynak ürünlerinde */
  kurYokKalem: number | null
  tekKurYokKalem: number | null
  /** Tur 10 T10B2: kimlik tekrarı (Bulgular "Tedarikçi kimlik tekrarı" ile aynı tanım); null = kapsamda tedarikçi yok */
  kimlik: { kayit: number | null; kume: number | null; tedarikci: number | null } | null
  /** Tur 10 T10B2: tedarikçi başına kazanma oranının medyanı (Mesaj 9 PUAN karar 1 paydası) */
  kazanma: { medyanPct: number | null; tedarikci: number | null; minPayda: number | null; kapsamDisi: string | null } | null
  /** dayanak cümleleri (sunucudan) */
  basis: string[]
}
const rec = (v: unknown): Record<string, unknown> | null => (v && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null)
const nm = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null)

export function parseTedarikciOzeti(raw: unknown): TedarikciOzeti | null {
  const o = rec(rec(raw)?.ozet)
  if (!o) return null
  const tk = rec(o.tek_kaynak)
  return {
    aktif: nm(o.aktif_tedarikci),
    ilkN: nm(o.ilk_n),
    ilkNTry: nm(o.ilk_n_try),
    toplamTry: nm(o.toplam_try),
    ilkNPct: nm(o.ilk_n_pay_pct),
    tekUrun: nm(tk?.urun),
    tekTedarikci: nm(tk?.tedarikci),
    tekTry: nm(tk?.tutar_try),
    kurYokKalem: nm(o.kur_yok_kalem),
    tekKurYokKalem: nm(tk?.kur_yok_kalem),
    kimlik: rec(o.kimlik_tekrari) ? { kayit: nm(rec(o.kimlik_tekrari)?.kayit), kume: nm(rec(o.kimlik_tekrari)?.kume), tedarikci: nm(rec(o.kimlik_tekrari)?.tedarikci) } : null,
    kazanma: kazanmaOku(rec(o.kazanma_orani)),
    basis: Object.values(rec(o.basis) ?? {}).filter((x): x is string => typeof x === 'string'),
  }
}

function kazanmaOku(k: Record<string, unknown> | null): TedarikciOzeti['kazanma'] {
  if (!k) return null
  const kd = rec(k.kapsam_disi)
  return {
    medyanPct: nm(k.medyan_pct),
    tedarikci: nm(k.tedarikci),
    minPayda: nm(k.min_payda),
    kapsamDisi: kd ? (typeof kd.neden === 'string' ? kd.neden : 'veri yetkisi kapsamı dışında') : null,
  }
}

export function tedarikciKartlari(o: {
  oz: TedarikciOzeti | null
  loading: boolean
  tekKaynakEtkin: boolean
  onTekKaynak: () => void
  lock: ReactNode
  /** Tur 94-C A5: verilmezse kart kilitli (eski çağıran) */
  otif?: OtifDurumu
}): KpiCardProps[] {
  const { oz, loading } = o
  const n = oz?.ilkN ?? 10
  const kurYok = (k: number | null | undefined) => (k ? ` · kur yok ${fmtInt(k)} kalem` : '')
  return [
    { id: 'aktif', label: 'Aktif tedarikçi', value: fmtInt(oz?.aktif), unit: 'tedarikçi', context: 'dönemde en az 1 sipariş', loading },
    {
      id: 'ilk-n',
      label: `İlk ${n} payı`,
      value: fmtPct(oz?.ilkNPct),
      unit: 'harcama',
      context: oz?.ilkNPct != null ? `${fmtAmount(oz.ilkNTry)} / ${fmtAmount(oz.toplamTry)} TL${kurYok(oz.kurYokKalem)}` : `kur çevrimli harcama yok${kurYok(oz?.kurYokKalem)}`,
      visual: { kind: 'share', ratio: oz?.ilkNPct != null ? oz.ilkNPct / 100 : null, label: `ilk ${n} tedarikçinin harcama payı` },
      loading,
    },
    {
      id: 'tek-kaynak',
      label: 'Tek kaynak',
      // Mesaj 10 PUAN karar 6 (KAPI T10B3 Ş2): kart süzünce liste TEDARİKÇİ gösterir → ana değer liste birimi
      value: fmtInt(oz?.tekTedarikci),
      unit: 'tedarikçi',
      context: oz ? `${fmtInt(oz.tekUrun) ?? '—'} ürün · ${oz.tekTry !== null ? `${fmtAmount(oz.tekTry)} TL` : 'tutar veri yok'}${kurYok(oz.tekKurYokKalem)}` : undefined,
      critical: (oz?.tekTedarikci ?? 0) > 0,
      filter: { active: o.tekKaynakEtkin, onToggle: o.onTekKaynak, hint: 'tabloyu tek kaynaklı tedarikçilere süzer' },
      loading,
    },
    // KAPI karar 5 (T10B2): mevcut tanımlara bağlandı — kimlik tekrarı Bulgular'ın veri kalitesi kuralı, kazanma oranı
    // tedarikçi başına oranın (Kazandı ÷ (Kazandı + Elendi + Bölündü)) medyanı; hesaplanamayan "veri yok", 0 değil
    {
      id: 'kimlik-tekrari',
      label: 'Kimlik tekrarı',
      value: oz ? fmtInt(oz.kimlik?.kayit) : null,
      unit: 'kayıt',
      context: oz?.kimlik ? `${fmtInt(oz.kimlik.kume)} küme · ${fmtInt(oz.kimlik.tedarikci)} tedarikçi tarandı` : oz ? 'kapsamda tedarikçi yok' : undefined,
      loading,
    },
    oz?.kazanma?.kapsamDisi
      ? { id: 'kazanma', label: 'Kazanma oranı', state: 'veri-yok', reason: oz.kazanma.kapsamDisi }
      : {
          id: 'kazanma',
          label: 'Kazanma oranı',
          value: fmtPct(oz?.kazanma?.medyanPct),
          unit: 'medyan',
          context: oz?.kazanma
            ? oz.kazanma.medyanPct !== null
              ? `${fmtInt(oz.kazanma.tedarikci)} tedarikçi · en az ${fmtInt(oz.kazanma.minPayda)} sonuçlu grup`
              : `en az ${fmtInt(oz.kazanma.minPayda)} sonuçlu grubu olan tedarikçi yok`
            : undefined,
          loading,
        },
    otifKarti('teslim-guvenilirligi', 'Teslim güvenilirliği', o.otif, o.lock),
  ]
}

export function TedarikcilerPage() {
  const [tabloSayfasi, setTabloSayfasi] = useListeSayfasi()
  const { apiQuery } = useFilters()
  const [sp, setSp] = useSearchParams()
  // Tur 64-A: ortak tablo araması (URL `ara`; sunucuda tüm kayıtlar — görünen her sütun, tutar/tarih Türkçe yazımla)
  const arama = useTabloArama('ara', { gecerli: (q) => !aramaSiniriMetni(q) })
  const ara = arama.deger
  const sekme = parseTedSekme(sp.get('sekme'))
  const sekmeApi = TED_SEKME.find((t) => t.key === sekme)?.api
  const sort = parseSort(sp.get('siralama'))
  const { open } = useDrawerStack()
  const { q: scQ, map } = useScorecards()
  // Mesaj 30 (G1): tablo filtresi — katalog gelirse; tf yalnız listeye + Excel'e (KPI/sayaç Süzgeç'le kalır)
  const katalogHam = useTabloKatalogu('tedarikciler', apiQuery)
  const katalog = useMemo(() => (katalogHam ? katalogVarsayilani(katalogaYerelSutunlar(katalogHam, TED_YEREL), TED_VARSAYILAN) : null), [katalogHam])
  const adres = useTabloAdresi(katalog)
  const { genislikler: genislik, onResize: genislikYaz } = useSutunGenislik('tedarikciler')

  function setParam(key: string, value: string | null) {
    setSp((prev) => {
      const next = new URLSearchParams(prev)
      if (value === null || value === '') next.delete(key)
      else next.set(key, value)
      return next
    })
  }

  // Tur 5 E2a: firma/yıl + alan süzgeci sunucuda uygulanır (liste, sayaçlar)
  const base = useMemo(
    () => ({ ...apiQuery, search: ara || undefined, sekme: sekmeApi, ...tedarikciSiralamasi(sort, katalogHam), tf: katalog && adres.tf.length ? adres.tf : undefined }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [apiQuery, ara, sekmeApi, sort?.key, sort?.dir, katalogHam, katalog, adres.tf],
  )
  const gorunum = useTabloGorunumleri({ tablo: 'tedarikciler', katalog, adres, siralama: sp.get('siralama'), setSiralama: (v) => setParam('siralama', v), siralamaParam: 'siralama' })
  const cnt = (api: string | undefined, ozet?: boolean) => ({ query: { ...apiQuery, search: ara || undefined, sekme: api, page: 1, page_size: 1, ozet } })
  // Tur 10 T10B: "Tümü" sayaç isteği KPI şeridinin özetini de getirir (firma/yıl + alan süzgeci kapsamı)
  const cTum = useApiGet('/api/suppliers/', cnt(undefined, true))
  const cStr = useApiGet('/api/suppliers/', cnt('stratejik'))
  const otif = useOtifDurumu(apiQuery, ara ? 'aramada hesaplanmaz' : null)
  const countOf = (d: unknown) => {
    const n = d !== undefined ? parseSupplierPage(d).total : null
    return n === null ? '' : ` ${fmtInt(n)}`
  }
  const q = useInfiniteQuery({
    queryKey: ['suppliers-pages', base],
    initialPageParam: 1,
    queryFn: async ({ pageParam, signal }) =>
      tedarikciSayfasi(await apiGet('/api/suppliers/', { query: { ...base, page: pageParam, page_size: PAGE } }, signal)),
    getNextPageParam: (last, pages) => {
      const loaded = pages.reduce((n, p) => n + p.rows.length, 0)
      return last.total !== null && loaded < last.total && last.rows.length > 0 ? pages.length + 1 : undefined
    },
  })
  const rows = useMemo(() => q.data?.pages.flatMap((p) => p.rows) ?? [], [q.data])
  const total = q.data?.pages[0]?.total ?? null
  const cols = useMemo(() => columns(map), [map])
  const kolonlar = useMemo(() => {
    if (!katalog) return []
    const ozel = Object.fromEntries(cols.map((c) => [ESKI_KATALOG[c.key] ?? c.key, c as unknown as Column<TedarikciSatiri>]))
    return tabloKolonlari<TedarikciSatiri>(katalog, adres.sutunlar, ozel, genislik)
  }, [katalog, adres.sutunlar, cols, genislik])
  // katalog kipinde sıralama anahtarı katalog adıyla (eski kısa anahtar adreste kalabilir)
  const tabloSort: SortState = sort && katalog ? { key: ESKI_KATALOG[sort.key] ?? sort.key, dir: sort.dir } : sort && !katalog ? { key: KATALOG_ESKI[sort.key] ?? sort.key, dir: sort.dir } : sort
  // Excel (export.py) listeyle AYNI süzgeç (firma/yıl/alan), sekme, arama, sıralama ve tablo filtresini alır; görünen
  // sütunlar (yalnız sunucu kataloğundakiler) `sutunlar` ile (Tur 5 E2a son tur N2 · Mesaj 30)
  const exportUrl = buildUrl('/api/export/suppliers.xlsx', null, katalog ? { ...base, sutunlar: excelSutunlari(adres.sutunlar, katalogHam) } : base)
  const [bolum, setBolum] = useListeBolumu()
  const gorunenler = useMemo(() => rows.map((r) => String(r.id)), [rows])
  const secim = useSecim('tedarikciler', { tur: 'tedarikci', sayfaAdi: 'Tedarikçiler', gorunenler })
  const selRows = rows.filter((r) => secim.secili.has(String(r.id)))
  const selHarcamali = selRows.filter((r) => r.spend !== null)
  const kaydet = useSeciminKaydetEylemi('tedarikci', secim.ids)
  const eylemler = [...useSecimEylemleri({ sayfa: 'tedarikciler', tur: 'tedarikci', ids: secim.ids, hedef: 'tedarikci', excel: secimExcelUrl('tedarikci', secim.ids) }), kaydet.eylem]
  // Tek kural (Tur 18E2): seçim varsa `e`/düğme seçimi, yoksa süzgeçli listeyi indirir; Listeler bölümünde `e` yok.
  const disaAktar = useDisaAktar({ secimSayisi: secim.ids.length, secimUrl: secimExcelUrl('tedarikci', secim.ids), listeUrl: exportUrl, kisayol: bolum !== 'listeler' })
  // Mesaj 40 (Tur 52 P1): Excel tablo çatısından eylem çubuğuna; seçim varsa çubuk "Tümü / Seçili" sorar
  const excelEylem = useExcelEylemi(disaAktar, {
    sayi: kapsamMetni(total, 'tedarikçi', 'şu anki süzgeçle'),
    secili: secim.ids.length,
    tumu: total,
    listeUrl: exportUrl,
    testId: 'tedarikci-excel',
  })
  const aramayiTemizle = arama.temizle

  // Klavye: `e` = useDisaAktar · Esc = SelectionBar (Tur 18E1/E2 — sayfa düzeyi dinleyici gerekmez).

  const oz = parseTedarikciOzeti(cTum.data)
  const kartlar = tedarikciKartlari({
    oz,
    loading: cTum.isPending,
    tekKaynakEtkin: sekme === 'tek_kaynakli',
    onTekKaynak: () => setParam('sekme', sekme === 'tek_kaynakli' ? null : 'tek_kaynakli'),
    lock: <KatalogKilidi sutun="soz_teslim_tarihi" need="Söz verilen teslim tarihi" size="metric" title="Teslim güvenilirliği" />,
    otif,
  })

  // Sekme satırı kalktı (Mesaj 10): Tek kaynak kartla, Stratejik "⋯" menüsünden süzülür; etkin sekme çip olur
  useSayfaCipi('tedarikci-sekme', 'Görünüm', sekme === 'tum' ? null : sekme === 'stratejik' ? 'Stratejik' : 'Tek kaynak', ['sekme'])
  const sekmeOgeleri = [
    { key: 'sekme-stratejik', label: `Stratejik tedarikçiler${countOf(cStr.data)}`, icon: 'filter' as const, onSelect: () => setParam('sekme', sekme === 'stratejik' ? null : 'stratejik') },
  ]

  return (
    <PageFrame
      density="liste"
      className="page dui-listpage dui-ritim"
      yol="Kayıtlar"
      baslik="Tedarikçiler"
      amac="Tedarikçi başına harcama, risk ve teslim karnesi"
      dahaFazla={sekmeOgeleri}
      eylemler={
          <ActionBar
            eylemler={{ excel: bolum === 'listeler' ? { ...excelEylem, kilit: 'Listeler bölümünde her listenin kendi Excel’i var' } : excelEylem }}
            label="Tedarikçi eylemleri"
          />
        }
      suzgec={
        <>
          <ListeBolumu bolum={bolum} onChange={setBolum} />
        </>
      }
    >
      <TelefonAraci className="dui-ritim__kpi">
        <KpiStrip cards={kartlar} label="Tedarikçi göstergeleri" />
      </TelefonAraci>
      {/* Tur 67-B (karar): özet cümlesi kalktı — ilk N payı ve tek kaynak (ürün + tedarikçi) kartlarda */}
      <BulguSatiri />
      {scQ.isError && (
        <NoticeCard kind="kismi" title="Karne alınamadı">
          {errorText(scQ.error)} — OTIF ve karne sütunları boş kaldı.
        </NoticeCard>
      )}
      {bolum === 'listeler' ? (
        <ListelerPaneli tur="tedarikci" />
      ) : (
      <TabloArama arama={arama} etiket="Tedarikçilerde ara" yer="Ad, VKN, kod, tutar, tarih…" yerKisa="Ad, VKN, kod" testId="tedarikci-ara" ek={<AramaUyarisi q={arama.taslak} />}>
      {q.isPending ? (
        <Skeleton layout="tablo" label="Tedarikçiler yükleniyor" />
      ) : aramaSiniriHatasi(q.error) ? (
        <AramaSiniriNotu error={q.error} />
      ) : q.isError ? (
        <ErrorState title="Tedarikçiler alınamadı" message={`${errorText(q.error)} — eski liste gösterilmez.`} code={errorCode(q.error)} onRetry={() => void q.refetch()} />
      ) : katalog ? (
        <FiltreliTablo
          katalog={katalog}
          filtreler={adres.filtreler}
          onFiltreler={adres.setFiltreler}
          sutunlar={adres.sutunlar}
          onSutunlar={adres.setSutunlar}
          degerYukle={degerYukleyici('tedarikciler', apiQuery)}
          ozet={q.data?.pages[0]?.tabloOzet ?? null}
          ozetBekliyor={q.isFetching && !q.isFetchingNextPage}
          hazirSetler={HAZIR_SETLER}
          goreliEk={GORELI_EK}
          terfi={adres.terfi}
          terfiNotu={adres.terfiNotu}
          indir={adres.indir}
          birakilincaSay={satirSayaci('/api/suppliers/', { ...base, tf: undefined })}
          gorunum={
            <TabloGorunumMenusu
              tabloAdi="Tedarikçiler"
              gorunumler={gorunum.gorunumler}
              aktifId={gorunum.aktifId}
              degisti={gorunum.degisti}
              hata={gorunum.hata}
              onAc={gorunum.onAc}
              onKaydet={() => void gorunum.onKaydet()}
              onYeni={gorunum.onYeni}
              onGeriAl={gorunum.onGeriAl}
            />
          }
        >
          {(h) => (
            <DataTable
              rows={rows}
              columns={kolonlar}
              rowKey={(r) => String(r.id)}
              label="Tedarikçi listesi"
              onOpen={(r) => open({ kind: 'tedarikci', id: r.id })}
              selectable
              selected={secim.secili}
              onSelectionChange={secim.tablodan}
              sort={tabloSort}
              onSortChange={(s) => setParam('siralama', s ? `${s.key}:${s.dir}` : null)}
              height="fill"
              onSayfa={setTabloSayfasi}
              minWidth={minTableWidth(kolonlar, { selectable: true })}
              headerExtra={h.basEki}
              headerClass={h.basSinifi}
              pinFirst
              onResize={genislikYaz}
              elleGenislik={genislik}
              onSiraDegis={katalog ? adres.setSutunlar : undefined}
              empty={<TedarikciBos ara={ara} filtreli={adres.filtreler.length > 0} onTemizle={aramayiTemizle} />}
            />
          )}
        </FiltreliTablo>
      ) : (
        <DataTable
          rows={rows}
          columns={cols}
          rowKey={(r) => String(r.id)}
          label="Tedarikçi listesi"
          onOpen={(r) => open({ kind: 'tedarikci', id: r.id })}
          selectable
          selected={secim.secili}
          onSelectionChange={secim.tablodan}
          sort={tabloSort}
          onSortChange={(s) => setParam('siralama', s ? `${s.key}:${s.dir}` : null)}
          height="fill"
          onSayfa={setTabloSayfasi}
          minWidth={minTableWidth(cols, { selectable: true })}
          empty={<TedarikciBos ara={ara} filtreli={false} onTemizle={aramayiTemizle} />}
        />
      )}
      </TabloArama>
      )}
      {/* Tur 76: seçim çubuğu alt çubuktan ÖNCE (Siparişler'deki sıra) — ikisi dipte yapışıkken sıra ters dönmez */}
      {bolum !== 'listeler' && (
        <SelectionBar
          count={secim.ids.length}
          unit="tedarikçi"
          summary={
            selRows.length > 0
              ? `Harcama ${selHarcamali.length ? `${fmtAmount(selHarcamali.reduce((n, r) => n + (r.spend ?? 0), 0))} TL` : 'veri yok'}${
                  selRows.length > selHarcamali.length ? ` · ${fmtInt(selRows.length - selHarcamali.length)} tedarikçide harcama yok` : ''
                }`
              : undefined
          }
          note={secim.gizli > 0 ? `${fmtInt(secim.gizli)} seçili bu süzgeçte görünmüyor · seçimde kalır, toplama girmedi` : undefined}
          actions={eylemler}
          onClear={secim.temizle}
          emptyHint="Satır seçerek karşılaştırın ya da toplu analiz açın · en çok 1.000"
        />
      )}
      <ListFooter sayfa={tabloSayfasi}
        hints={[
          { keys: ['j', 'k'], label: 'satır' },
          { keys: ['↵'], label: 'karne' },
          { keys: ['x'], label: 'seç' },
          { keys: ['e'], label: 'dışa aktar' },
        ]}
        count={total !== null ? `${fmtInt(rows.length)} / ${fmtInt(total)} tedarikçi yüklendi` : undefined}
        more={q.hasNextPage ? { label: `Sonraki ${fmtInt(PAGE)} tedarikçiyi yükle`, busy: q.isFetchingNextPage, onLoad: () => void q.fetchNextPage() } : null}
      />
      {kaydet.diyalog}
    </PageFrame>
  )
}

/** Boş liste (Mesaj 40 kural G): arama/tablo filtresi varsa "süzgeçle boş" + temizle, yoksa "veri yok". */
function TedarikciBos({ ara, filtreli, onTemizle }: { ara: string; filtreli: boolean; onTemizle: () => void }) {
  if (ara)
    return (
      <EmptyState kind="suzgecle-bos" title="Tedarikçi bulunamadı" action={{ label: 'Aramayı temizle', onClick: onTemizle }}>
        {`“${ara}” aramasıyla eşleşen tedarikçi yok.`}
      </EmptyState>
    )
  if (filtreli)
    return (
      <EmptyState kind="suzgecle-bos" title="Bu filtrelerle tedarikçi yok">
        Tablo filtresini gevşetin.
      </EmptyState>
    )
  return (
    <EmptyState kind="veri-yok" title="Tedarikçi bulunamadı">
      Henüz tedarikçi içeri aktarılmamış.
    </EmptyState>
  )
}
