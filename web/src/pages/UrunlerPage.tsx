import { TelefonAraci } from '../ui/PageFrame'
import { useContext, useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router'
import { useInfiniteQuery } from '@tanstack/react-query'
import { apiGet, buildUrl } from '../api/client'
import { AramaSiniriNotu, AramaUyarisi, aramaSiniriHatasi, aramaSiniriMetni, errorCode, errorText } from '../components/ErrorBox'
import { useDrawerStack } from '../drawer/drawerState'
import { useFilters } from '../shell/filters'
import { useSayfaCipi } from '../shell/FilterBar'
import { useSecim } from './secim/secimDeposu'
import { ListeBolumu, ListelerPaneli, useListeBolumu } from './secim/Listeler'
import { useSecimEylemleri, useSeciminKaydetEylemi } from './secim/SecimParcalari'
import { useExcelEylemi } from '../components/IndirmeBildirimi'
import { useDisaAktar } from '../components/indirme'
import { KategoriAta } from './ayarlar/Kategoriler'
import { useApiGet } from '../api/query'
import { MeContext } from '../auth/MeContext'
import {
  BulguSatiri,
  ActionBar,
  BasisPanel,
  Button,
  Card,
  CoverageMeter,
  DataTable,
  EmptyState,
  ErrorState,
  FiltreliTablo,
  FindingRow,
  KpiStrip,
  SentenceView,
  sentencePlain,
  type KpiCardProps,
  Fact,
  FactStrip,
  Icon,
  ListFooter,
  LockedPanel,
  MQ_PHONE,
  PageFrame,
  kapsamMetni,
  SelectionBar,
  Skeleton,
  InfoHint,
  fmtAmount,
  fmtInt,
  fmtPct,
  minTableWidth,
  useMedia,
  parseTabloOzeti,
  TabloGorunumMenusu,
  type BasisExplain,
  type Column,
  type SentencePart,
  type SortState,
  type TabloOzeti,
  useSutunGenislik,
  TabloArama,
  useTabloArama,
  useListeSayfasi,
} from '../ui'
import { VeriYetkisiKapsamDisi, useKapsamDisi } from './mobil/FirmaYetkisi'
import { ParaBirimleri, urunSutunlari } from './urunler/sutunlar'
import { UrunlerTelefon } from './urunler/UrunlerTelefon'
import { TarihAraligiSecici, useUrunAraligi } from './urunler/TarihAraligi'
import { URUN_SEKME, URUN_SIRALA, parseUrunPage, parseUrunSekme, type UrunBasis, type UrunPage, type UrunRow, type UrunSekme } from './urunler/veri'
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
/** Seçili ürün Excel'i: sunucu sınırı (export products.xlsx `product_ids` ≤1000). */
export const SECILI_URUN_SINIRI = 1000

/**
 * Mesaj 30 (G1): katalog kipi — sayfanın zengin sütunları katalog sütunlarına bağlanır (Risk yerel); varsayılan görünüm
 * eski tabloyla aynı. Eski kısa sıralama anahtarı ↔ katalog anahtarı aynı `sort_by`'a gider.
 */
const ESKI_KATALOG: Record<string, string> = { urun: 'name', tutar: 'total_spend', pay: 'share_pct', abc: 'abc_class', tedarikci: 'supplier_count', fiyat: 'last_unit_price', sapma: 'deviation_pct', siparis: 'order_count', son: 'last_order_date', risk: 'yerel_risk' }
const KATALOG_ESKI: Record<string, string> = Object.fromEntries(Object.entries(ESKI_KATALOG).map(([a, b]) => [b, a]))
export const URUN_YEREL: YerelSutun[] = [
  { anahtar: 'yerel_risk', ad: 'Risk', kural: 'tek kaynak, eşik altı, tasarruf fırsatı rozetleri (ürün satırından)' },
]
export const URUN_VARSAYILAN = ['name', 'total_spend', 'share_pct', 'abc_class', 'supplier_count', 'last_unit_price', 'deviation_pct', 'order_count', 'teklif_alma_orani', 'quantity', 'last_quantity', 'last_order_date', 'yerel_risk']

function parseSort(v: string | null): SortState {
  return parseTabloSiralama(v, { key: 'tutar', dir: 'desc' })
}
/** Sıralama → liste ucu: eski `sort_by` (iki kipte aynı) ya da katalog `siralama`. */
export function urunSiralamasi(sort: SortState, katalog: Parameters<typeof sunucuSiralamasi>[0]): { sort_by?: string; sort_dir?: 'asc' | 'desc'; siralama?: string } {
  if (!sort) return {}
  const eski = URUN_SIRALA[sort.key] ?? URUN_SIRALA[KATALOG_ESKI[sort.key] ?? '']
  if (eski) return { sort_by: eski, sort_dir: sort.dir }
  const s = sunucuSiralamasi(katalog, sort)
  return s ? { siralama: s } : { sort_by: 'total_spend', sort_dir: 'desc' }
}

export type UrunSatiri = UrunRow & { ham: Record<string, unknown> }
export function urunSayfasi(raw: unknown): Omit<UrunPage, 'rows'> & { rows: UrunSatiri[]; tabloOzet: TabloOzeti | null } {
  const p = parseUrunPage(raw)
  // ürün satırının kimliği `product_id` (parseUrunRow ile aynı)
  const ham = hamSatirlar(raw, (r) => (typeof r.product_id === 'number' ? String(r.product_id) : null))
  const o = raw && typeof raw === 'object' ? (raw as Record<string, unknown>) : {}
  return { ...p, rows: p.rows.map((r) => ({ ...r, ham: ham.get(String(r.id)) ?? {} })), tabloOzet: parseTabloOzeti(o.tablo_ozet) }
}

/** `product_ids` tekrarlı parametre — buildUrl dizi taşımadığı için ekte kurulur. */
export function urunExportUrl(params: Record<string, unknown>, ids: readonly number[] = []): string {
  const url = buildUrl('/api/export/products.xlsx', null, params)
  if (ids.length === 0) return url
  const extra = ids.map((id) => `product_ids=${encodeURIComponent(String(id))}`).join('&')
  return url.includes('?') ? `${url}&${extra}` : `${url}?${extra}`
}

export function sapmaDayanagi(b: UrunBasis): BasisExplain {
  const k = b.karsilastirma
  const toplam = (k.compared ?? 0) + k.excluded.reduce((n, e) => n + (e.count ?? 0), 0)
  return {
    formula: `son birim fiyat ÷ ortalama − 1 ≥ %${b.esikler.sapan ?? '—'}`,
    formulaNote: b.sapmaKurali ?? undefined,
    included: k.compared !== null ? { n: k.compared, total: toplam, unit: 'ürün karşılaştırıldı' } : undefined,
    notes: [
      ...k.excluded.map((e) => ({ count: e.count, text: `hariç · ${e.text}` })),
      {
        count: b.ozet.outliers,
        text: `%${b.esikler.sapan ?? '—'} ve üstü sapan`,
      },
      {
        text: `±%${b.esikler.notr ?? '—'} içi nötr (renksiz). Birim bilinmediği için farklı ürünler karşılaştırılmaz; para birimleri toplanmaz.`,
      },
    ],
  }
}

export function kararCumlesi(b: UrunBasis): SentencePart[] {
  const o = b.ozet
  if (o.aProducts === null || (b.sayilar.products ?? 0) === 0) return []
  const parts: SentencePart[] = [
    'Harcamanın ',
    {
      text: fmtPct(o.aShare) ?? 'veri yok',
      mono: true,
      title: 'A sınıfı nasıl belirlendi?',
      detail: (
        <BasisPanel
          basis={{
            formula: b.abcKurali ?? '',
            notes: [{ text: b.shareDenominator ?? '' }, { text: b.kurKurali ?? '' }],
          }}
        />
      ),
    },
    ' kadarı ',
    {
      text: `${fmtInt(o.aProducts)} üründe`,
      mono: true,
      title: 'A sınıfı ürünler',
      detail: <p>{b.sekmeTanim.a_sinifi ?? ''}</p>,
    },
    ' (A sınıfı); bunlardan ',
    {
      text: `${fmtInt(o.aSingle)} tanesi tek kaynaklı`,
      tone: (o.aSingle ?? 0) > 0 ? 'tehlike' : 'notr',
      title: 'Tek kaynak nasıl belirlendi?',
      detail: (
        <BasisPanel
          basis={{
            formula: b.tekKaynakTanim ?? '',
            notes: [{ text: b.esikAltiTanim ?? '' }],
          }}
        />
      ),
    },
    '. ',
    {
      text: `${fmtInt(o.outliers)} ürünün`,
      mono: true,
      tone: (o.outliers ?? 0) > 0 ? 'uyari' : 'notr',
      title: '“Fiyatı sapan” nasıl belirlendi?',
      detail: <BasisPanel basis={sapmaDayanagi(b)} />,
    },
    ` son fiyatı ortalamanın %${b.esikler.sapan ?? '—'}+ üstünde.`,
  ]
  const top = o.topSaving.find((t) => t.currency === 'TL') ?? o.topSaving[0]
  if (top) {
    parts.push(
      ' Teklifle en büyük fırsat ',
      {
        text: `${top.name ?? top.code ?? `#${top.id}`}, ${fmtAmount(top.saving)} ${top.currency}`,
        title: 'Tasarruf fırsatı nasıl hesaplandı?',
        detail: (
          <BasisPanel
            basis={{
              formula: b.tasarrufTanim ?? '',
              notes: o.topSaving.map((t) => ({
                text: `${t.currency}: ${t.name ?? t.code ?? `#${t.id}`} · ${fmtAmount(t.saving)} ${t.currency}`,
              })),
              footer: 'Para birimleri ayrı; karşılaştırılmaz, toplanmaz.',
            }}
          />
        ),
      },
      '.',
    )
  }
  return parts
}

// ── KPI şeridi (Tur 10 T10B · mesaj10 N1): ürün listesi + `/api/analiz/fiyat` (Fiyat ekranıyla AYNI uç ve kural) ──

export interface UrunFiyatOzeti {
  pahaliKalem: number | null
  karsilastirilan: number | null
  pahaliEtkiTry: number | null
  supheKalem: number | null
  supheKurali: string | null
  /** TL sepeti zincir endeksi (para birimleri birleştirilmez — yalnız TL serisi) */
  endeksPct: number | null
  endeksUrun: number | null
  endeksDegerler: (number | null)[]
  endeksKurali: string | null
  donem: string | null
}
const rec = (v: unknown): Record<string, unknown> | null => (v && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null)
const nm = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null)
const st = (v: unknown): string | null => (typeof v === 'string' && v ? v : null)

export function parseUrunFiyatOzeti(raw: unknown): UrunFiyatOzeti | null {
  const o = rec(raw)
  if (!o) return null
  const oa = rec(o.onceki_alim)
  const su = rec(o.suphe)
  const en = rec(o.endeks)
  const tl = (Array.isArray(en?.seriler) ? en.seriler : []).map(rec).find((s) => s && (s.currency === 'TL' || s.currency === 'TRY')) ?? null
  const et = Array.isArray(en?.etiketler) ? en.etiketler.filter((x): x is string => typeof x === 'string') : []
  return {
    pahaliKalem: nm(oa?.kalem),
    karsilastirilan: nm(oa?.karsilastirilan),
    pahaliEtkiTry: nm(oa?.etki_try),
    supheKalem: nm(su?.kalem),
    supheKurali: st(su?.kural),
    endeksPct: nm(tl?.degisim_pct),
    endeksUrun: nm(tl?.urun),
    endeksDegerler: Array.isArray(tl?.degerler) ? tl.degerler.map(nm) : [],
    endeksKurali: st(en?.kural),
    donem: et.length > 1 ? `${et[0]}–${et[et.length - 1]}` : null,
  }
}

export function urunKartlari(o: {
  b: UrunBasis | null
  total: number | null
  aSinifi: number | null
  fiyat: UrunFiyatOzeti | null
  loading: boolean
  fiyatLoading: boolean
  /** Tur 39 U2 / Tur 40 R2: tarih aralığı seçili — fiyat ucu (/api/analiz/fiyat) aynı bas/bit ile hesaplar (yıl yerine;
   * önceki alım da aralığın içinde). Değer gösterilir; yalnız bağlam metni aralığı söyler. */
  aralikta?: boolean
}): KpiCardProps[] {
  const { b, loading, aralikta, fiyat, fiyatLoading } = o
  const s = b?.sayilar
  const birimsiz = s && s.products !== null && s.withUnit !== null ? s.products - s.withUnit : null
  const etki = fiyat?.pahaliEtkiTry
  return [
    {
      id: 'urun',
      label: 'Ürün',
      value: fmtInt(o.total),
      unit: 'ürün',
      context: s ? `${fmtInt(s.items) ?? '—'} kalem · ${fmtInt(s.orders) ?? '—'} sipariş` : undefined,
      loading,
    },
    {
      id: 'a-sinifi',
      label: 'A sınıfı',
      value: fmtInt(o.aSinifi),
      unit: 'ürün',
      context: b?.ozet.aShare != null ? `harcamanın ${fmtPct(b.ozet.aShare)} kadarı` : 'harcama payı veri yok',
      visual: { kind: 'share', ratio: b?.ozet.aShare != null ? b.ozet.aShare / 100 : null, label: 'A sınıfının harcama payı' },
      loading,
    },
    {
      id: 'son-alim-pahali',
      label: 'Son alıma göre pahalı',
      value: fmtInt(fiyat?.pahaliKalem),
      unit: 'kalem',
      context: fiyat
        ? `${etki != null ? `+${fmtAmount(etki)} TL · ` : ''}${fmtInt(fiyat.karsilastirilan) ?? '—'} kalem karşılaştırıldı${aralikta ? ' · önceki alım aralık içinde' : ''}`
        : undefined,
      critical: (fiyat?.pahaliKalem ?? 0) > 0,
      loading: fiyatLoading,
    },
    {
      id: 'supheli',
      label: 'Şüpheli fiyat',
      value: fmtInt(fiyat?.supheKalem),
      unit: 'alım',
      context: 'medyanın 10 katı · hesaba girmez',
      critical: (fiyat?.supheKalem ?? 0) > 0,
      loading: fiyatLoading,
    },
    {
      id: 'birimsiz',
      label: 'Birim bilinmiyor',
      value: fmtInt(birimsiz),
      unit: 'ürün',
      context: 'fiyat yalnız aynı kod içinde kıyaslanır',
      loading,
    },
    {
      id: 'enflasyon',
      label: 'Fiyat enflasyonu',
      value: fmtPct(fiyat?.endeksPct, { signed: true }),
      unit: 'TL',
      context: fiyat?.endeksPct != null ? `TL sepeti zincir endeksi · ${fmtInt(fiyat.endeksUrun)} ürün${fiyat.donem ? ` · ${fiyat.donem}` : ''}` : 'eşleşen ürün yok · zincir kurulamadı',
      visual: fiyat && fiyat.endeksDegerler.length > 1 ? { kind: 'trend', values: fiyat.endeksDegerler, label: 'TL sepeti aylık endeks' } : undefined,
      loading: fiyatLoading,
    },
  ]
}

function KapsamSeridi({ b }: { b: UrunBasis }) {
  const s = b.sayilar
  return (
    <FactStrip
      label="Bu sayfanın dayanağı"
      end={
        <span>
          <Icon name="database" /> sekmeler sunucuda süzülür
        </span>
      }
    >
      <Fact label="Kategori">
        <CoverageMeter pct={s.categoryPct} label="Kategori doluluğu" />
        {s.categoryPct === 0 ? <span>malzeme grubu sütunu yok</span> : null}
      </Fact>
      <Fact label="Birim">
        <CoverageMeter pct={s.unitPct} label="Birim doluluğu" />
        {s.unitPct === 0 ? <span>birim bilinmiyor — fiyat karşılaştırması yalnız aynı kod içinde</span> : null}
      </Fact>
      <Fact label="Kur yok">
        <span className="dui-num">{fmtInt(s.missingRate) ?? '—'}</span>
        <span>kalem TL toplamından hariç</span>
      </Fact>
      {(s.multiCurrency ?? 0) > 0 && (
        <Fact label="Çok para birimli">
          <span className="dui-num">{fmtInt(s.multiCurrency)}</span>
          <span>ürün — fiyatlar toplanmaz</span>
        </Fact>
      )}
    </FactStrip>
  )
}

function useUrunler(base: Record<string, unknown>) {
  return useInfiniteQuery({
    queryKey: ['products-pages', base],
    initialPageParam: 1,
    queryFn: async ({ pageParam, signal }) => urunSayfasi(await apiGet('/api/products/', { query: { ...base, page: pageParam, page_size: PAGE } }, signal)),
    getNextPageParam: (last: ReturnType<typeof urunSayfasi>, pages: ReturnType<typeof urunSayfasi>[]) => {
      const loaded = pages.reduce((n, p) => n + p.rows.length, 0)
      return last.total !== null && loaded < last.total && last.rows.length > 0 ? pages.length + 1 : undefined
    },
  })
}

export function UrunlerPage() {
  const phone = useMedia(MQ_PHONE)
  return phone ? <UrunlerTelefon /> : <UrunlerMasaustu />
}

function UrunlerMasaustu() {
  const [tabloSayfasi, setTabloSayfasi] = useListeSayfasi()
  const [sp, setSp] = useSearchParams()
  const { apiQuery } = useFilters()
  // Tur 64-A: ortak tablo araması (URL `ara`; sunucuda tüm ürünlerde — görünen her sütun, tutar/tarih Türkçe yazımla)
  const arama = useTabloArama('ara', { gecerli: (q) => !aramaSiniriMetni(q) })
  const ara = arama.deger
  const sekme = parseUrunSekme(sp.get('sekme'))
  const sort = parseSort(sp.get('siralama'))
  const [bolum, setBolum] = useListeBolumu()
  const { open: openDrawer, stack } = useDrawerStack()
  const searchRef = useRef<HTMLInputElement>(null)
  // Mesaj 30 (G1): tablo filtresi — katalog gelirse; tf yalnız listeye + Excel'e (KPI/sekme sayıları Süzgeç'le kalır)
  const katalogHam = useTabloKatalogu('urunler', apiQuery)
  const katalog = useMemo(() => (katalogHam ? katalogVarsayilani(katalogaYerelSutunlar(katalogHam, URUN_YEREL), URUN_VARSAYILAN) : null), [katalogHam])
  const adres = useTabloAdresi(katalog)
  const { genislikler: genislik, onResize: genislikYaz } = useSutunGenislik('urunler')
  // Tur 39 U2: tarih aralığı (adreste bas/bit) — liste, Excel, değer listesi ve sayaç aynı aralıkla; yıl yerine geçer
  const donem = useUrunAraligi()
  const kapsam = useMemo(() => ({ ...apiQuery, ...donem.sorgu }), [apiQuery, donem.sorgu.bas, donem.sorgu.bit]) // eslint-disable-line react-hooks/exhaustive-deps

  function setParam(key: string, value: string | null) {
    setSp((prev) => {
      const next = new URLSearchParams(prev)
      if (value === null || value === '') next.delete(key)
      else next.set(key, value)
      return next
    })
  }

  const base = useMemo(
    () => ({
      ...kapsam,
      search: ara || undefined,
      sekme: sekme === 'tumu' ? undefined : sekme,
      ...urunSiralamasi(sort, katalogHam),
      tf: katalog && adres.tf.length ? adres.tf : undefined,
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [kapsam, ara, sekme, sort?.key, sort?.dir, katalogHam, katalog, adres.tf],
  )
  const gorunum = useTabloGorunumleri({ tablo: 'urunler', katalog, adres, siralama: sp.get('siralama'), setSiralama: (v) => setParam('siralama', v), siralamaParam: 'siralama' })
  const q = useUrunler(base)
  const rows = useMemo(() => q.data?.pages.flatMap((p) => p.rows) ?? [], [q.data])
  const first = q.data?.pages[0] ?? null
  const b = first?.basis ?? null
  const total = first?.total ?? null
  const [acilim, setAcilim] = useState<number | null>(null)
  const cols = useMemo(() => urunSutunlari(setAcilim), [])
  const kolonlar = useMemo(() => {
    if (!katalog) return []
    const ozel = Object.fromEntries(cols.map((c) => [ESKI_KATALOG[c.key] ?? c.key, c as unknown as Column<UrunSatiri>]))
    return tabloKolonlari<UrunSatiri>(katalog, adres.sutunlar, ozel, genislik)
  }, [katalog, adres.sutunlar, cols, genislik])
  const tabloSort: SortState = sort && katalog ? { key: ESKI_KATALOG[sort.key] ?? sort.key, dir: sort.dir } : sort && !katalog ? { key: KATALOG_ESKI[sort.key] ?? sort.key, dir: sort.dir } : sort
  const acilimRow = acilim !== null ? (rows.find((r) => r.id === acilim) ?? null) : null
  // Excel: liste ile aynı süzgeç + tablo filtresi; görünen sütunlar (yalnız sunucu kataloğundakiler) `sutunlar` ile
  const exportUrl = urunExportUrl(katalog ? { ...base, sutunlar: excelSutunlari(adres.sutunlar, katalogHam) } : base)

  const byId = useMemo(() => new Map(rows.map((r) => [String(r.id), r])), [rows])
  const gorunenler = useMemo(() => rows.map((r) => String(r.id)), [rows])
  const secim = useSecim('urunler', { tur: 'urun', sayfaAdi: 'Ürünler', gorunenler })
  const selected = secim.secili
  const selRows = [...selected].map((k) => byId.get(k)).filter((r): r is UrunSatiri => r !== undefined)
  const over = secim.ids.length > SECILI_URUN_SINIRI
  const ozet = urunSecimOzeti(selRows)
  // Seçim süzgeçten bağımsız (Tur 18E2): yalnız kimlik + sıralama
  const selectedUrl = urunExportUrl({ sort_by: base.sort_by, sort_dir: base.sort_dir }, secim.ids.map(Number))
  const disaAktar = useDisaAktar({ secimSayisi: secim.ids.length, secimUrl: over ? null : selectedUrl, listeUrl: exportUrl, kisayol: bolum !== 'listeler' })
  // Mesaj 40 (Tur 52 P1): Excel tablo çatısından eylem çubuğuna; seçim varsa çubuk "Tümü / Seçili" sorar
  const excelEylem = useExcelEylemi(disaAktar, {
    sayi: kapsamMetni(total, 'ürün', 'şu anki süzgeçle'),
    secili: secim.ids.length,
    tumu: total,
    listeUrl: exportUrl,
    testId: 'urun-excel',
  })
  const temelEylem = useSecimEylemleri({ sayfa: 'urunler', tur: 'urun', ids: secim.ids, hedef: 'urun', excel: over ? null : selectedUrl })
  const kaydet = useSeciminKaydetEylemi('urun', secim.ids)
  const yonetici = useContext(MeContext)?.role === 'admin'
  const [katAta, setKatAta] = useState(false)
  // Tur 18E4: seçimi kaydet (herkes, kişisel liste) · kategori ata (yalnız yönetici; izleyiciye eylem gösterilmez)
  const eylemler = [
    ...temelEylem,
    kaydet.eylem,
    ...(yonetici ? [{ key: 'kategori', label: 'Kategori ata', icon: 'tag' as const, enabled: secim.ids.length > 0 && !over, reason: over ? `Kategori ataması en çok ${fmtInt(SECILI_URUN_SINIRI)} ürün` : undefined, onClick: () => setKatAta(true), testId: 'secim-kategori' }] : []),
  ]

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const t = e.target as HTMLElement | null
      const typing = !!t && (t.tagName === 'INPUT' || t.tagName === 'SELECT' || t.tagName === 'TEXTAREA' || t.isContentEditable)
      if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey) return
      if (typing || stack.length > 0) return
      if (e.key === '/') {
        e.preventDefault()
        searchRef.current?.focus()
      }
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [stack.length])

  const tabItems = urunSekmeleri(first)
  const sayilar = b?.sayilar
  // Tur 10 T10B: eski büyük analiz bloğu (karar cümlesi + kapsam şeridi) → KPI şeridi + tek satır bulgu (mesaj10 N1/N2)
  // Tur 40 R2: fiyat kartları da aralıkla (kapsam = apiQuery + bas/bit); aralık yoksa sorgu Fiyat ekranınınkiyle birebir
  const fiyatQ = useApiGet('/api/analiz/fiyat', { query: kapsam })
  const fiyat = parseUrunFiyatOzeti(fiyatQ.data)
  const me = useContext(MeContext)
  const cumle = b ? kararCumlesi(b) : []

  // Sekme satırı kalktı (Mesaj 10): görünümler "⋯" menüsünde, etkin görünüm "Etkin süzgeç" satırında çip (Temizle kaldırır)
  useSayfaCipi('urun-sekme', 'Görünüm', sekme === 'tumu' ? null : tabItems.find((t) => t.key === sekme)?.label ?? sekme, ['sekme'])
  const sekmeOgeleri = tabItems
    .filter((t) => t.key !== 'tumu')
    .map((t) => ({
      key: `sekme-${t.key}`,
      label: t.label,
      icon: 'filter' as const,
      onSelect: () => setParam('sekme', sekme === t.key ? null : t.key),
    }))

  return (
    <PageFrame
      density="liste"
      className="page dui-listpage dui-ritim"
      yol="Kayıtlar"
      baslik="Ürünler"
      amac="Ürün başına harcama, fiyat sapması ve kaynak sayısı"
      dahaFazla={sekmeOgeleri}
      eylemler={
          <ActionBar
            eylemler={{ excel: bolum === 'listeler' ? { ...excelEylem, kilit: 'Listeler bölümünde her listenin kendi Excel’i var' } : excelEylem }}
            label="Ürün eylemleri"
          />
        }
      suzgec={
        <>
          <ListeBolumu bolum={bolum} onChange={setBolum} />
          <TarihAraligiSecici aralik={donem.aralik} yil={donem.yil} onChange={donem.ayarla} />
          <InfoHint
            label="Görünüm kuralı"
            title="Görünüm kuralı"
            testId="urun-sekme-kurali"
            ne={b?.sekmeTanim[sekme] ?? null}
            nasil={b ? `Sapma: aynı kod + aynı para birimi ortalamasına göre, ±%${b.esikler.notr ?? '—'} nötr.` : null}
            kaynak={
              <span data-testid="urun-ozet-sayilar">
                {sayilar
                  ? `${fmtInt(sayilar.products) ?? '—'} ürün · ${fmtInt(sayilar.items) ?? '—'} kalem · ${fmtInt(sayilar.orders) ?? '—'} sipariş · TL toplamları kalemin kendi kuruyla`
                  : 'veri yok'}
              </span>
            }
          />
        </>
      }
    >
      <TelefonAraci className="dui-ritim__kpi">
        <KpiStrip cards={urunKartlari({ b, total: first?.counts.tumu ?? null, aSinifi: first?.counts.a_sinifi ?? null, fiyat, loading: q.isPending, fiyatLoading: fiyatQ.isPending, aralikta: donem.aralik !== null })} label="Ürün göstergeleri" />
      </TelefonAraci>
      <BulguSatiri>
          <FindingRow
            sentence={cumle.length ? sentencePlain(cumle) : null}
            loading={q.isPending}
            storageKey={me ? `denk.bulgu.urunler.${me.id}` : undefined}
            detail={
              b && (
                <div className="dui-stack">
                  <SentenceView parts={cumle} />
                  <KapsamSeridi b={b} />
                  {b.kurKurali && <span>Harcama TL’ye kur çevrimli: {b.kurKurali}</span>}
                  {fiyat?.endeksKurali && <span>Fiyat enflasyonu: {fiyat.endeksKurali}</span>}
                  {fiyat?.supheKurali && <span>Şüpheli fiyat: {fiyat.supheKurali}</span>}
                </div>
              )
            }
          />
      </BulguSatiri>
      {aramaSiniriHatasi(q.error) ? (
        <AramaSiniriNotu error={q.error} />
      ) : q.isError && (
        <ErrorState title="Ürünler alınamadı" message={`${errorText(q.error)} — eski liste gösterilmez.`} code={errorCode(q.error)} onRetry={() => void q.refetch()} />
      )}
      {sekme === 'kategorisiz' && sayilar?.categoryPct === 0 && (
        <LockedPanel need="Malzeme grubu sütunu" inline>
          Kategori sütunu bugün %0 dolu; “Kategorisiz” sekmesi tüm ürünleri gösterir. Uydurulmuş kategori yok.
        </LockedPanel>
      )}
      {acilimRow && (
        <Card
          title={`${acilimRow.name} · ${fmtInt(acilimRow.currencies.length)} para birimi`}
          sub={`${acilimRow.code ?? 'kod yok'} · TL harcama ${fmtAmount(acilimRow.spend) ?? 'kur yok'} (kuru olan kalemlerin toplamı)`}
          right={<Button icon="x" label="Açılımı kapat" onClick={() => setAcilim(null)} />}
        >
          <ParaBirimleri list={acilimRow.currencies} />
        </Card>
      )}
      {bolum === 'listeler' ? (
        <ListelerPaneli tur="urun" />
      ) : (
      <TabloArama arama={arama} etiket="Ürünlerde ara" yer="Ürün adı, kodu, tutar, tarih…" yerKisa="Ürün adı ya da kodu" inputRef={searchRef} testId="urun-ara" ek={<AramaUyarisi q={arama.taslak} />}>
      {q.isPending ? (
        <Skeleton layout="tablo" label="Ürünler yükleniyor" />
      ) : q.isError ? null : katalog ? (
        <FiltreliTablo
          katalog={katalog}
          filtreler={adres.filtreler}
          onFiltreler={adres.setFiltreler}
          sutunlar={adres.sutunlar}
          onSutunlar={adres.setSutunlar}
          degerYukle={degerYukleyici('urunler', apiQuery, donem.sorgu)}
          ozet={first?.tabloOzet ?? null}
          ozetBekliyor={q.isFetching && !q.isFetchingNextPage}
          hazirSetler={HAZIR_SETLER}
          goreliEk={GORELI_EK}
          terfi={adres.terfi}
          terfiNotu={adres.terfiNotu}
          indir={adres.indir}
          birakilincaSay={satirSayaci('/api/products/', { ...base, tf: undefined })}
          gorunum={
            <TabloGorunumMenusu
              tabloAdi="Ürünler"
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
              label="Ürün listesi"
              onOpen={(r) => openDrawer({ kind: 'urun', id: r.id })}
              selectable
              selected={selected}
              onSelectionChange={secim.tablodan}
              sort={tabloSort}
              onSortChange={(s) => setParam('siralama', s ? `${s.key}:${s.dir}` : null)}
              height="fill"
              onSayfa={setTabloSayfasi}
              rowHeight={48}
              minWidth={minTableWidth(kolonlar, { selectable: true })}
              headerExtra={h.basEki}
              headerClass={h.basSinifi}
              pinFirst
              onResize={genislikYaz}
              elleGenislik={genislik}
              onSiraDegis={katalog ? adres.setSutunlar : undefined}
              empty={
                adres.filtreler.length ? (
                  <EmptyState kind="suzgecle-bos" title="Bu filtrelerle ürün yok">Tablo filtresini gevşetin.</EmptyState>
                ) : (
                  <BosDurum
                    ara={ara}
                    sekme={sekme}
                    b={b}
                    kapsamDisi={first?.kapsamDisi}
                    onClear={() => {
                      arama.temizle()
                    }}
                    onTumu={() => setParam('sekme', null)}
                  />
                )
              }
            />
          )}
        </FiltreliTablo>
      ) : (
        <DataTable
          rows={rows}
          columns={cols}
          rowKey={(r) => String(r.id)}
          label="Ürün listesi"
          onOpen={(r) => openDrawer({ kind: 'urun', id: r.id })}
          selectable
          selected={selected}
          onSelectionChange={secim.tablodan}
          sort={tabloSort}
          onSortChange={(s) => setParam('siralama', s ? `${s.key}:${s.dir}` : null)}
          height="fill"
          onSayfa={setTabloSayfasi}
          rowHeight={48}
          minWidth={minTableWidth(cols, { selectable: true })}
          empty={
            <BosDurum
              ara={ara}
              sekme={sekme}
              b={b}
              kapsamDisi={first?.kapsamDisi}
              onClear={() => {
                arama.temizle()
              }}
              onTumu={() => setParam('sekme', null)}
            />
          }
        />
      )}
      </TabloArama>
      )}
      {/* Tur 76: seçim çubuğu alt çubuktan ÖNCE (Siparişler'deki sıra) — ikisi dipte yapışıkken sıra ters dönmez */}
      {bolum !== 'listeler' && (
        <SelectionBar
          count={secim.ids.length}
          unit="ürün"
          summary={
            selRows.length > 0 ? (
              <span data-testid="urun-secim-ozet">
                {ozet}
              </span>
            ) : undefined
          }
          note={secim.gizli > 0 ? `${fmtInt(secim.ids.length)} seçiliden ${fmtInt(secim.gizli)}’i bu süzgeçte görünmüyor · seçimde kalır, toplama girmedi` : undefined}
          actions={eylemler}
          onClear={secim.temizle}
          emptyHint={`Satır seçerek karşılaştırın ya da toplu analiz açın · en çok ${fmtInt(SECILI_URUN_SINIRI)}`}
        />
      )}
    <ListFooter sayfa={tabloSayfasi}
      hints={[
        { keys: ['j', 'k'], label: 'satır' },
        { keys: ['↵'], label: 'ürün çekmecesi' },
        { keys: ['x'], label: 'seç' },
        { keys: ['e'], label: 'dışa aktar' },
        { keys: ['/'], label: 'ara' },
      ]}
      count={total !== null ? `${fmtInt(rows.length)} / ${fmtInt(total)} ürün yüklendi` : undefined}
      more={q.hasNextPage ? { label: `Sonraki ${fmtInt(PAGE)} ürünü yükle`, busy: q.isFetchingNextPage, onLoad: () => void q.fetchNextPage() } : null}
    />
      {kaydet.diyalog}
      {yonetici && <KategoriAta open={katAta} ids={secim.ids} onClose={() => setKatAta(false)} />}
    </PageFrame>
  )
}

/** Seçim özeti: TL harcama (kur çevrimli) · sipariş · harcaması olmayan (0 değil, ayrı sayılır) · dövizli son fiyat. */
export function urunSecimOzeti(rows: readonly UrunRow[]): string {
  const harcamali = rows.filter((r) => r.spend !== null)
  const tl = harcamali.reduce((n, r) => n + (r.spend ?? 0), 0)
  const siparis = rows.reduce((n, r) => n + (r.orders ?? 0), 0)
  const bos = rows.length - harcamali.length
  const parts = [`Harcama ${harcamali.length ? `${fmtAmount(tl)} TL` : 'veri yok'}`, `${fmtInt(siparis)} sipariş`]
  if (bos > 0) parts.push(`${fmtInt(bos)} üründe bu süzgeçte harcama yok`)
  return parts.join(' · ')
}

/** Sekme etiketleri: sayı varsa sayı; sütun kuralı sayıyı gizliyorsa "kapsam dışı" (0 yazılmaz, Tur 5 F son tur). */
export function urunSekmeleri(p: UrunPage | null): { key: UrunSekme; label: string }[] {
  const counts = p?.counts ?? {}
  return URUN_SEKME.map((t) => ({
    key: t.key as UrunSekme,
    label: `${t.label}${counts[t.key] !== undefined ? ` ${fmtInt(counts[t.key])}` : p?.kapsamDisi[`counts.${t.key}`] ? ' · kapsam dışı' : ''}`,
  }))
}

/** Boş hâller: arama sonuçsuz ≠ gerçek sıfır ≠ veri yok ≠ veri yetkisi dışında (kırmızı çizgi 1). */
export function BosDurum({
  ara,
  sekme,
  b,
  kapsamDisi,
  onClear,
  onTumu,
}: {
  ara: string
  sekme: UrunSekme
  b: UrunBasis | null
  kapsamDisi?: Record<string, string>
  onClear: () => void
  onTumu: () => void
}) {
  const alanlar = useKapsamDisi('teklif')
  const sekmeAdi = URUN_SEKME.find((t) => t.key === sekme)?.label ?? ''
  if (kapsamDisi?.[`counts.${sekme}`]) return <VeriYetkisiKapsamDisi tur="teklif" alanlar={alanlar ?? []} />
  if (ara)
    return (
      <EmptyState
        kind="suzgecle-bos"
        title={`“${ara}” için ürün yok`}
        action={
          <>
            {sekme !== 'tumu' && <Button onClick={onTumu}>Tümü’nde ara</Button>}
            <Button onClick={onClear}>Aramayı temizle</Button>
          </>
        }
      >
        Ürün adı ve kodunda eşleşme yok
        {sekme !== 'tumu' ? `; arama ${sekmeAdi} sekmesinde yapıldı` : ''}.
      </EmptyState>
    )
  if ((b?.sayilar.products ?? 0) === 0)
    return (
      <EmptyState kind="veri-yok" title="Bu seçimde ürün yok">
        Seçili firma/dönemde sipariş kalemi yok — sayılar 0 değil, veri yok.
      </EmptyState>
    )
  if (sekme === 'fiyati_sapan' && b)
    return (
      <EmptyState kind="suzgecle-bos" title="Fiyatı sapan ürün yok" action={{ label: 'Tümü sekmesine dön', onClick: onTumu }}>
        Gerçek sıfır: {fmtInt(b.karsilastirma.compared) ?? '—'} ürün karşılaştırıldı, hiçbiri %{b.esikler.sapan ?? '—'} eşiğini geçmedi.{' '}
        {b.karsilastirma.excluded.filter((e) => (e.count ?? 0) > 0).map((e) => `${fmtInt(e.count)} ürün karşılaştırılamadı (${e.text}). `)}
      </EmptyState>
    )
  return (
    <EmptyState kind="suzgecle-bos" title={`${sekmeAdi} ürün yok`} action={sekme !== 'tumu' ? { label: 'Tümü sekmesine dön', onClick: onTumu } : undefined}>
      Gerçek sıfır — {b?.sekmeTanim[sekme] ?? ''}
    </EmptyState>
  )
}
