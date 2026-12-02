import { useMemo, useState } from 'react'
import { excelSatirSuzgeci, satirAnahtari } from '../ui/tabloKurali'
import { FiltreliDataTable } from './satinalma/tabloFiltreBag'
import { buildUrl } from '../api/client'
import { useApiGet, useApiGetWithBasis } from '../api/query'
import { errorText } from '../components/ErrorBox'
import { useDisaAktar } from '../components/indirme'
import { useExcelEylemi } from '../components/IndirmeBildirimi'
import { useFilters } from '../shell/filters'
import { useDrawerStack } from '../drawer/drawerState'
import {
  Card,
  Chip,
  DecisionHeader,
  Matrix,
  NoData,
  NoticeCard,
  ParetoCurve,
  Segmented,
  Skeleton,
  StatusBadge,
  fmtAmount,
  fmtInt,
  fmtOne,
  fmtPct,
  fmtScaled,
  type Column,
  type MatrixPoint,
  type SentencePart,
  PanoSatir,
  BilgiNotu,
  EmptyState,
  ActionBar,
  PageFrame,
} from '../ui'
import { ParaninYolu } from './ozet/ParaninYolu'
import { parseFlowBasis, parseFlows, parseKpis, parseRisk, type Kpis } from './ozet/veri'
import { AnalysisLock, arr, findAnalysis, num, obj, str, useCaps } from './satinalma/kapsam'

// ── Veri ────────────────────────────────────────────────────────────────────

export interface ParetoItem {
  productId: number | null
  name: string | null
  spend: number | null
  suppliers: number | null
}
export interface ParetoBasis {
  spendTotal: number | null
  groups: number | null
  returned: number | null
  truncated: number | null
  unknownProductItems: number | null
  itemCount: number | null
  /** M1b: TÜM ürünlerden A/B/C özeti (80/95; 200 sınırından bağımsız); tek kaynak = /risk tanımı */
  classSummary: Record<'A' | 'B' | 'C', { products: number | null; spend: number | null; single: number | null }> | null
  classSummaryProducts: number | null
}

export function parsePareto(data: unknown, basis: unknown): { items: ParetoItem[]; basis: ParetoBasis | null } {
  const items = arr(data).map((r) => ({
    productId: num(r.product_id),
    name: str(r.product_name),
    spend: num(r.total_spend),
    suppliers: num(r.supplier_count),
  }))
  const b = obj(basis)
  return {
    items,
    basis: b
      ? {
          spendTotal: num(b.spend_total),
          groups: num(b.product_groups),
          returned: num(b.returned),
          truncated: num(b.truncated_groups),
          unknownProductItems: num(b.unknown_product_items),
          itemCount: num(b.item_count),
          classSummary: parseClassSummary(b.class_summary),
          classSummaryProducts: num(b.class_summary_products),
        }
      : null,
  }
}

function parseClassSummary(v: unknown): ParetoBasis['classSummary'] {
  const o = obj(v)
  if (!o) return null
  const one = (k: string) => {
    const c = obj(o[k])
    return { products: num(c?.products), spend: num(c?.spend), single: num(c?.single_source_products) }
  }
  if (!obj(o.A) || !obj(o.B) || !obj(o.C)) return null
  return { A: one('A'), B: one('B'), C: one('C') }
}

export type Thresholds = '80/95' | '70/90'
export interface AbcClass {
  cls: 'A' | 'B' | 'C'
  products: number
  spend: number
  share: number
  single: number
}
export interface AbcResult {
  /** yalnız listelenen (API'nin verdiği) ürünler; payda = TÜM dönem harcaması */
  classes: AbcClass[]
  /** listelenmeyen ürünler: sınıfı biliniyorsa (listelenenler üst eşiği aştıysa) C'ye eklenir */
  unlisted: { products: number; spend: number | null; classKnown: boolean }
  /** eşiğe (ilk sınıf) ulaşan ürün sayısı; ulaşılamadıysa null */
  topCount: number | null
  cumulative: number[]
  /** true = sınıflar sunucunun TÜM ürün özetinden (E2); false = listelenen ürünlerden ekranda */
  fromServer: boolean
}

/**
 * ABC sınıfı TÜM harcamaya göre (dayanaktaki `spend_total`) hesaplanır — sunucunun `abc_class`ı yalnız
 * listelenen ilk N ürünün toplamına göredir ve liste kesildiğinde sınıfları şişirir (kırmızı çizgi 1).
 */
export function buildAbc(items: ParetoItem[], spendTotal: number | null, groups: number | null, t: Thresholds, singleIds: ReadonlySet<number> = new Set()): AbcResult | null {
  if (spendTotal === null || !(spendTotal > 0)) return null
  const [a, b] = t === '80/95' ? [80, 95] : [70, 90]
  const sorted = items.filter((i) => i.spend !== null && i.spend > 0).sort((x, y) => (y.spend ?? 0) - (x.spend ?? 0))
  const classes: Record<'A' | 'B' | 'C', AbcClass> = {
    A: { cls: 'A', products: 0, spend: 0, share: 0, single: 0 },
    B: { cls: 'B', products: 0, spend: 0, share: 0, single: 0 },
    C: { cls: 'C', products: 0, spend: 0, share: 0, single: 0 },
  }
  let cum = 0
  let topCount: number | null = null
  const cumulative: number[] = []
  sorted.forEach((i, idx) => {
    const before = (cum / spendTotal) * 100
    cum += i.spend ?? 0
    const pct = (cum / spendTotal) * 100
    cumulative.push(pct)
    // Sınıf, ürün girmeden önceki birikime göre: eşiği geçiren ürün hâlâ o sınıftadır.
    const c = before < a ? classes.A : before < b ? classes.B : classes.C
    c.products += 1
    c.spend += i.spend ?? 0
    if (i.productId !== null && singleIds.has(i.productId)) c.single += 1 // E1: tek kaynak = Risk tanımı
    if (topCount === null && pct >= a) topCount = idx + 1
  })
  const listedPct = (cum / spendTotal) * 100
  const unlistedProducts = Math.max(0, (groups ?? sorted.length) - sorted.length)
  const unlistedSpend = unlistedProducts > 0 ? Math.max(0, spendTotal - cum) : 0
  const classKnown = unlistedProducts === 0 || listedPct >= b
  if (classKnown && unlistedProducts > 0) {
    classes.C.products += unlistedProducts
    classes.C.spend += unlistedSpend
  }
  for (const c of Object.values(classes)) c.share = (c.spend / spendTotal) * 100
  return {
    classes: [classes.A, classes.B, classes.C],
    unlisted: { products: unlistedProducts, spend: unlistedProducts > 0 ? unlistedSpend : null, classKnown },
    topCount,
    cumulative,
    fromServer: false,
  }
}

/**
 * E2: sunucunun sınıf özeti (TÜM ürünler, 80/95, tek kaynak /risk tanımı) varsa sınıflar oradan — 200 ürün
 * sınırı "sınıfı bilinemez" durumu yaratmaz. Eğri yine yalnız listelenen ürünleri çizer.
 */
export function abcFromSummary(b: ParetoBasis, cumulative: number[]): AbcResult | null {
  const cs = b.classSummary
  if (!cs || b.spendTotal === null || !(b.spendTotal > 0)) return null
  const cls = (k: 'A' | 'B' | 'C'): AbcClass => ({
    cls: k,
    products: cs[k].products ?? 0,
    spend: cs[k].spend ?? 0,
    share: ((cs[k].spend ?? 0) / (b.spendTotal as number)) * 100,
    single: cs[k].single ?? 0,
  })
  return {
    classes: [cls('A'), cls('B'), cls('C')],
    unlisted: { products: 0, spend: null, classKnown: true },
    topCount: cs.A.products,
    cumulative,
    fromServer: true,
  }
}

export interface KraljicItem {
  productId: number | null
  name: string | null
  spend: number | null
  suppliers: number | null
  spendScore: number | null
  riskScore: number | null
  quadrant: string | null
}
export function parseKraljic(data: unknown): KraljicItem[] {
  return arr(data).map((r) => ({
    productId: num(r.product_id),
    name: str(r.product_name),
    spend: num(r.total_spend),
    suppliers: num(r.supplier_count),
    spendScore: num(r.spend_score),
    riskScore: num(r.risk_score),
    quadrant: str(r.quadrant),
  }))
}

/**
 * E1: Kraljic yalnız BÖLGE verir; "tek kaynak" Risk ekranının tanımıdır (/risk `single_source_products`,
 * 12 ay · ≥2 sipariş · eşik). Stratejik bölgede olup Risk tanımıyla tek kaynak olan ürünler.
 */
export function strategicSingle(items: KraljicItem[], singleIds: ReadonlySet<number>): KraljicItem[] {
  return items.filter((i) => i.quadrant === 'strategic' && i.productId !== null && singleIds.has(i.productId) && i.name)
}

/** /risk yanıtından tek kaynak ürün kimlikleri + tanım + tam sayı (liste sayfalıysa eksik olabilir). */
export function parseSingleSource(raw: unknown): { ids: Set<number>; tanim: string | null; total: number | null; listed: number } {
  const o = obj(raw)
  const rows = arr(o?.single_source_products)
  const ids = new Set(rows.map((r) => num(r.product_id)).filter((x): x is number => x !== null))
  return {
    ids,
    tanim: str(obj(obj(o?.basis)?.single_source_products)?.tanim),
    total: num(obj(obj(o?.totals)?.single_source_products)?.count),
    listed: rows.length,
  }
}

export function buildAnalizSentence(abc: AbcResult | null, groups: number | null, strat: KraljicItem[] | null, a: number, tanim: string | null = null): SentencePart[] {
  const parts: SentencePart[] = []
  if (abc && abc.topCount !== null) {
    parts.push(abc.fromServer ? `Harcamanın ${fmtPct(abc.classes[0]?.share) ?? '—'}’i ` : `Harcamanın %${a}’i `, {
      text: `${fmtInt(abc.topCount)} üründe`,
      mono: true,
      title: 'Pareto · dayanak',
      detail: `Ürünler harcamaya göre sıralandı; birikimli pay tüm dönem harcamasına göre hesaplandı${abc.fromServer ? ' (A sınıfı, sunucunun tüm ürün özeti)' : ''}. Ürün kimliği olmayan kalemler tek "Bilinmeyen" satırında sayılır.`,
    }, ' toplanıyor')
    if (groups !== null && groups > 0) parts.push(` (ürünlerin ${fmtPct((abc.topCount / groups) * 100)}’u)`)
  } else if (abc) {
    parts.push('Listelenen ürünler harcamanın eşiğine ulaşmıyor; ürün yoğunlaşması bu listeyle söylenemez')
  }
  if (strat && strat.length > 0) {
    if (parts.length) parts.push('. ')
    const names = strat.slice(0, 2).map((s) => s.name as string)
    parts.push(`${strat.length === 1 ? 'Biri' : `${fmtInt(strat.length)} ürün`} hem stratejik hem tek kaynaklı: `, {
      text: names.join(' ve ') + (strat.length > 2 ? ` ve ${fmtInt(strat.length - 2)} ürün daha` : ''),
      tone: 'uyari',
      title: 'Stratejik ve tek kaynak · tanım',
      detail: `Kraljic bölgesi "stratejik" ve Risk ekranının tek kaynak tanımına uyuyor${tanim ? `: ${tanim}` : ''}.`,
    })
  }
  if (parts.length) parts.push('.')
  return parts
}

/**
 * Tur 94-E: grup içi alım (`/api/analytics/kpis` grup_ici) karar cümlesinde tek öğe, Özet Harcama kutusuyla aynı metin.
 * Ölçülemiyorsa (grup VKN listesi tanımsız, kur yok) öğe yok; gerçek sıfır "0 TL"; kısmi ölçümde "en az".
 */
export function grupIciParcalari(g: Kpis['grupIci'], basta: boolean): SentencePart[] {
  if (!g) return []
  const x = fmtScaled(g.deger)
  return [
    `${basta ? '' : ' '}Grup içi ${g.altSinir ? 'en az ' : ''}`,
    {
      text: x ? [x.value, x.scale, 'TL'].filter(Boolean).join(' ') : '0 TL',
      mono: true,
      title: 'Grup içi alım · dayanak',
      detail: `Grup VKN listesindeki firmalardan alım; harcamadan çıkarılmaz${g.altSinir ? '. Kur ya da VKN eksik kalemler toplamda yok, tutar alt sınırdır' : ''}.`,
    },
    '.',
  ]
}

// ── Ekran ──────────────────────────────────────────────────────────────────

export function AnalizPage() {
  const { apiQuery, yil, firma } = useFilters()
  const filtered = yil !== null || firma !== null
  const { caps } = useCaps()
  const { open } = useDrawerStack()
  const paretoQ =useApiGetWithBasis('/api/analytics/pareto', { query: apiQuery })
  const kraljicQ = useApiGetWithBasis('/api/analytics/kraljic', { query: apiQuery })
  const flowQ = useApiGetWithBasis('/api/analytics/sankey', { query: apiQuery })
  const riskQ = useApiGet('/api/analytics/risk', { query: apiQuery })
  const kpisQ = useApiGet('/api/analytics/kpis', { query: apiQuery })
  // E1: tek kaynak = Risk tanımı; kimlik kümesi için tam liste (sunucu sınırı 500)
  const singleQ = useApiGet('/api/analytics/risk', { query: { ...apiQuery, limit: 500 } })
  const single = useMemo(() => (singleQ.data !== undefined ? parseSingleSource(singleQ.data) : null), [singleQ.data])
  const singleIds = useMemo(() => single?.ids ?? new Set<number>(), [single])
  const [thr, setThr] = useState<Thresholds>('80/95')
  // Tur 19A2: pano — ana sayfa Ürünler tablosu, kart tabloları (ABC, Kraljic, Paranın yolu) ayrı sayfa; ABC eşiği ekrandaki
  // ekrandaki Ürünler tablosu filtresi (istemci) → Excel satırları (sunucu `urunler.anahtar` = ürün kimliği)
  const [suz, setSuz] = useState<{ anahtarlar: string[]; etiketler: string[] } | null>(null)
  const disaAktar = useDisaAktar({ secimSayisi: 0, secimUrl: null, listeUrl: buildUrl('/api/export/harcama.xlsx', null, { ...apiQuery, esik: thr, ...excelSatirSuzgeci(suz?.anahtarlar ?? null, suz?.etiketler) }) })
  // Tur 48-H (KAPI karar 4): Excel ana tablonun (Ürünler) çatısında, tablo yoksa başlıkta yedek; dosya tüm kart tablolarını verir
  const excelE = useExcelEylemi(disaAktar, { sayi: 'Tüm tablolar tek dosyada', testId: 'harcama-excel' })

  const paretoData = paretoQ.data
  const pareto = useMemo(() => (paretoData ? parsePareto(paretoData.data, paretoData.basis) : null), [paretoData])
  const abc = useMemo(() => {
    if (!pareto?.basis) return null
    const listed = buildAbc(pareto.items, pareto.basis.spendTotal, pareto.basis.groups, thr, singleIds)
    return (thr === '80/95' ? abcFromSummary(pareto.basis, listed?.cumulative ?? []) : null) ?? listed
  }, [pareto, thr, singleIds])
  const kraljic = kraljicQ.data ? parseKraljic(kraljicQ.data.data) : null
  const kraljicBasis = kraljicQ.data ? obj(kraljicQ.data.basis) : null
  const strat = kraljic && single ? strategicSingle(kraljic, singleIds) : null
  const flows = flowQ.data ? parseFlows(flowQ.data.data) : null
  const flowBasis = flowQ.data ? parseFlowBasis(flowQ.data.basis) : null
  const risk = riskQ.data !== undefined ? parseRisk(riskQ.data) : null

  const a = thr === '80/95' ? 80 : 70
  const paretoKapsam = findAnalysis(caps, 'pareto_abc')
  const anaParcalar = buildAnalizSentence(abc, pareto?.basis?.groups ?? null, strat, a, single?.tanim ?? null)
  const grupIci = kpisQ.data !== undefined ? parseKpis(kpisQ.data).grupIci : null
  const parts = [...anaParcalar, ...grupIciParcalari(grupIci, anaParcalar.length === 0)]

  return (
    <PageFrame density="pano" className="page dui-listpage dui-listpage--pano dui-pano" eylemler={<ActionBar eylemler={{ excel: excelE }} label="Harcama eylemleri" />}>
      <DecisionHeader
        title="Harcama"
        parts={parts}
        rule={`Yoğunlaşma tüm dönem harcamasına göre. Tek kaynak Risk ekranıyla aynı tanım${single?.tanim ? `: ${single.tanim}` : ''}. Kraljic yalnız bölge verir.`}
        status={
          paretoQ.isPending ? (
            <Skeleton layout="cumle" label="Karar cümlesi yükleniyor" />
          ) : paretoQ.isError ? (
            <NoticeCard kind="hata" title="Analiz alınamadı">
              {errorText(paretoQ.error)} — ekranda eski sayı bırakılmaz.
            </NoticeCard>
          ) : undefined
        }
      >
      </DecisionHeader>
      <PanoSatir>
        <AnalysisLock caps={caps} analysisKey="pareto_abc" what="Ürünler harcamaya göre sıralanamaz; sınıf uydurulmaz.">
          <Card
            title="Pareto · ABC"
            sub={pareto?.basis ? `${fmtInt(pareto.basis.groups) ?? '—'} ürün / hizmet · birikimli harcama` : undefined}
            right={
              <>
                <span className="dui-card__sub">Eşikler</span>
                <Segmented<Thresholds> label="ABC eşikleri" value={thr} onChange={setThr} options={[{ value: '80/95', label: '80 / 95' }, { value: '70/90', label: '70 / 90' }]} />
              </>
            }
          >
            <ParetoBody loading={paretoQ.isPending} error={paretoQ.isError ? paretoQ.error : null} pareto={pareto} abc={abc} thr={thr} single={single} partialPct={paretoKapsam?.status === 'kismi' ? paretoKapsam.requires.find((r) => r.status === 'kismi')?.pct ?? null : null} />
          </Card>
        </AnalysisLock>
        <AnalysisLock caps={caps} analysisKey="kraljic" what="Ürünler bölgelere yerleştirilemez; nokta uydurulmaz.">
          <Card title="Kraljic matrisi" sub="nokta = ürün · büyüklük = harcama" right={<StatusBadge kind="tehlike" icon="octagon-alert">tek kaynak</StatusBadge>}>
            <KraljicBody loading={kraljicQ.isPending} error={kraljicQ.isError ? kraljicQ.error : null} items={kraljic} basis={kraljicBasis} single={single} />
          </Card>
        </AnalysisLock>
      </PanoSatir>
      {/* Tur 70 (karar: "Kraljic ile ABC yan yanaydı, bozuldu"): ürün listesi Pareto kartının İÇİNDEydi → kart Kraljic'ten
          ~3× uzun, denge kuralı (useDengesizSatir) satırı alt alta yığıyordu. Liste kendi tam genişlik kartında, satırın altında. */}
      {caps && !paretoQ.isPending && !paretoQ.isError && pareto && pareto.items.length > 0 && pareto.basis && abc && (
        <AnalysisLock caps={caps} analysisKey="pareto_abc" what="Ürünler harcamaya göre sıralanamaz.">
          <Card title="Ürünler" sub="harcamaya göre">
            <ProductList items={pareto.items} singleIds={single?.ids ?? null} onOpen={(id) => open({ kind: 'urun', id })} onSuz={(rows, etiketler) => setSuz(rows ? { anahtarlar: rows.map((r) => satirAnahtari(r.productId)), etiketler } : null)} />
          </Card>
        </AnalysisLock>
      )}
      <ParaninYolu rows={flows} basis={flowBasis} loading={flowQ.isPending} error={flowQ.isError ? flowQ.error : null} risk={risk} filtered={filtered} />
    </PageFrame>
  )
}

function ParetoBody({
  loading,
  error,
  pareto,
  abc,
  thr,
  single,
  partialPct,
}: {
  loading: boolean
  error: unknown
  pareto: ReturnType<typeof parsePareto> | null
  abc: AbcResult | null
  thr: Thresholds
  single: ReturnType<typeof parseSingleSource> | null
  partialPct: number | null
}) {
  if (loading) return <Skeleton layout="kart" adet={1} label="Pareto yükleniyor" />
  if (error) return <NoticeCard kind="hata" title="Pareto alınamadı">{errorText(error)}</NoticeCard>
  if (!pareto) return null
  if (pareto.items.length === 0) return <EmptyState kind="veri-yok" title="Bu seçimde ürün harcaması yok" />
  if (!pareto.basis) {
    return (
      <NoticeCard kind="hata" title="Sunucu dayanak bilgisi göndermedi">
        Toplam harcama bilinmeden birikimli pay ve sınıf hesaplanmaz.
      </NoticeCard>
    )
  }
  if (!abc) return <NoticeCard kind="veri-yok" title="Toplam harcama yok">Tutar alanı dolu kalem yok; sınıf hesaplanmaz.</NoticeCard>
  const [a, b] = thr === '80/95' ? [80, 95] : [70, 90]
  const n = pareto.basis.groups ?? abc.cumulative.length
  const cols: Column<AbcClass>[] = [
    { key: 'sinif', header: 'Sınıf', cell: (c) => c.cls, width: '70px', mono: true, phoneSlot: 'title' },
    { key: 'urun', header: 'Ürün', tur: 'sayi', cell: (c) => fmtInt(c.products), phoneSlot: 'meta' },
    { key: 'harcama', header: 'Harcama', tur: 'tutar', cell: (c) => fmtAmount(c.spend), width: 'minmax(110px, 1fr)', phoneSlot: 'value' },
    { key: 'pay', header: 'Pay', tur: 'sayi', cell: (c) => fmtPct(c.share) },
    {
      key: 'tek',
      header: 'Tek kaynak',
      cell: (c) =>
        abc.fromServer ? (
          <span title={single?.tanim ?? 'Risk ekranının tek kaynak tanımı'}>{fmtInt(c.single)} ürün</span>
        ) : c.cls === 'C' && abc.unlisted.products > 0 ? (
          <span title="Listelenmeyen ürünlerin tek kaynak durumu bu listede yok">{fmtInt(c.single)} ürün (listelenen)</span>
        ) : (
          `${fmtInt(c.single)} ürün`
        ),
      tur: 'sayi',
      width: '150px',
      mono: true,
    },
  ]
  return (
    <>
      <ParetoCurve
        values={abc.cumulative}
        // Tur 70: x paydası TÜM ürünler (bantlarla aynı) — liste ilk N ürünle kesikse eğri N'de biter, %100'e yayılmaz
        toplam={n}
        // Tur 94-E: yan karttaki Kraljic (380) ile boy dengesi — eğri kısalır, kartlar uzatılmaz
        yukseklik={190}
        label="Birikimli harcama eğrisi"
        guides={[
          { y: a, label: `%${a}` },
          { y: b, label: `%${b}` },
        ]}
        bands={
          n > 0
            ? [
                { x: Math.min(100, ((abc.classes[0]?.products ?? 0) / n) * 100), label: 'A' },
                { x: Math.min(100, (((abc.classes[0]?.products ?? 0) + (abc.classes[1]?.products ?? 0)) / n) * 100), label: 'B' },
                { x: 100, label: 'C' },
              ]
            : []
        }
      />
      <FiltreliDataTable tablo="abc-siniflari" rows={abc.classes} columns={cols} rowKey={(c) => c.cls} label="ABC sınıfları" minWidth={480} />
      <BilgiNotu label="Sınıf kaynağı" testId="abc-kaynak">
        {abc.fromServer
          ? `Sınıflar tüm ${fmtInt(pareto.basis.classSummaryProducts) ?? '—'} üründen (sunucu özeti, 80/95); eğri yalnız en büyük ${fmtInt(pareto.basis.returned) ?? '—'} ürünü çizer.`
          : thr === '70/90'
            ? 'Sunucunun tüm ürün özeti yalnız 80/95 eşiğinde; 70/90 sınıfları listelenen ürünlerden hesaplandı.'
            : 'Sunucu sınıf özeti göndermedi; sınıflar listelenen ürünlerden hesaplandı.'}
        {single && single.total !== null && single.listed < single.total ? ` Tek kaynak kümesi ilk ${fmtInt(single.listed)} / ${fmtInt(single.total)} üründen.` : ''}
      </BilgiNotu>
      {abc.unlisted.products > 0 && (
        <NoticeCard kind={abc.unlisted.classKnown ? 'bilgi' : 'kismi'} title={`${fmtInt(abc.unlisted.products)} ürün listede yok`}>
          Sunucu yalnız en büyük {fmtInt(pareto.basis.returned) ?? '—'} ürünü veriyor; kalanların toplamı {fmtAmount(abc.unlisted.spend) ?? 'veri yok'}.{' '}
          {abc.unlisted.classKnown
            ? `Listelenenler %${b} eşiğini aştığı için kalanlar C sınıfına eklendi; eğri yalnız listelenenleri çizer.`
            : 'Listelenenler üst eşiğe ulaşmadığı için kalanların sınıfı bilinemez; C satırı eksiktir.'}
        </NoticeCard>
      )}
      {pareto.basis.unknownProductItems !== null && pareto.basis.unknownProductItems > 0 && (
        <NoticeCard kind="veri-yok" title={`${fmtInt(pareto.basis.unknownProductItems)} kalemde ürün kodu yok`}>
          Bu kalemler tek “Bilinmeyen” satırında toplandı; birleştirilmediği için ürün sayısını şişirmez.
        </NoticeCard>
      )}
      {partialPct !== null && (
        <NoticeCard kind="kismi" title={`Kısmi kapsam · ${fmtPct(partialPct)}`}>
          Gereken alanlardan biri eşiğin altında dolu; eksik kısım hesaba girmedi.
        </NoticeCard>
      )}
    </>
  )
}

function ProductList({ items, singleIds, onOpen, onSuz }: { items: ParetoItem[]; singleIds: ReadonlySet<number> | null; onOpen: (id: number) => void; onSuz?: (rows: ParetoItem[] | null, etiketler: string[]) => void }) {
  const cols: Column<ParetoItem>[] = [
    { key: 'ad', header: 'Ürün / hizmet', cell: (i) => <span className="dui-truncate" title={i.name ?? undefined}>{i.name ?? <NoData />}</span>, sortValue: (i) => i.name, width: 'minmax(200px, 3fr)', phoneSlot: 'title' },
    {
      key: 'ted',
      header: 'Tedarikçi',
      cell: (i) => (i.suppliers === null ? <NoData /> : singleIds && i.productId !== null && singleIds.has(i.productId) ? <Chip label={`${fmtInt(i.suppliers)} · tek kaynak`} /> : fmtInt(i.suppliers)),
      sortValue: (i) => i.suppliers,
      tur: 'sayi',
      width: '130px',
      mono: true,
      phoneSlot: 'badge',
    },
    { key: 'harcama', header: 'Harcama', tur: 'tutar', cell: (i) => fmtAmount(i.spend, 'TL') ?? <NoData />, sortValue: (i) => i.spend, phoneSlot: 'value' },
  ]
  return (
    <FiltreliDataTable
      tablo="harcama-urunler"
      onSuz={onSuz}
      rows={items}
      columns={cols}
      rowKey={(i) => String(i.productId ?? `bilinmeyen-${i.name}`)}
      label="Ürünler (harcamaya göre)"
      sayfaBoyu={20}
      onOpen={(i) => {
        if (i.productId !== null) onOpen(i.productId)
      }}
      minWidth={480}
      initialSort={{ key: 'harcama', dir: 'desc' }}
    />
  )
}

function KraljicBody({ loading, error, items, basis, single }: { loading: boolean; error: unknown; items: KraljicItem[] | null; basis: Record<string, unknown> | null; single: ReturnType<typeof parseSingleSource> | null }) {
  const { open } = useDrawerStack()
  if (loading) return <Skeleton layout="kart" adet={1} label="Kraljic yükleniyor" />
  if (error) return <NoticeCard kind="hata" title="Kraljic alınamadı">{errorText(error)}</NoticeCard>
  if (!items) return null
  if (items.length === 0) return <EmptyState kind="veri-yok" title="Bu seçimde harcaması olan ürün yok" />
  const maxSpend = Math.max(...items.map((i) => i.spend ?? 0))
  const plotted = items.filter((i) => i.spendScore !== null && i.riskScore !== null)
  const singleIds = single?.ids ?? new Set<number>()
  const strat = strategicSingle(items, singleIds)
  const labelled = new Set(strat.slice(0, 2).map((s) => s.name))
  const isSingle = (i: KraljicItem) => i.productId !== null && singleIds.has(i.productId)
  const points: MatrixPoint[] = plotted.map((i, idx) => ({
    key: i.productId !== null ? `p${i.productId}` : `x${idx}`,
    x: i.riskScore as number,
    y: i.spendScore as number,
    size: maxSpend > 0 ? (i.spend ?? 0) / maxSpend : 0,
    tone: isSingle(i) ? 'tehlike' : 'notr',
    label: i.name && labelled.has(i.name) ? `${i.name} · ${fmtAmount(i.spend) ?? '—'}` : undefined,
    title: `${i.name ?? 'Bilinmeyen'} · ${fmtAmount(i.spend, 'TL') ?? 'veri yok'} · ${fmtInt(i.suppliers) ?? '—'} tedarikçi${isSingle(i) ? ' · tek kaynak (Risk tanımı)' : ''}`,
  }))
  const truncated = num(basis?.truncated_groups)
  const excluded = num(basis?.excluded_nonpositive_spend_groups)
  return (
    <>
      <Matrix
        points={points}
        onSelect={(k) => {
          const id = /^p(\d+)$/.exec(k)?.[1]
          if (id) open({ kind: 'urun', id: Number(id) })
        }}
        label="Kraljic matrisi"
        // Tur 94-E: açıklama kutuları ipucuna gitti; matris Pareto kartıyla yan yana dengede kalsın diye daha yüksek (noktalar ayrışır)
        yukseklik={380}
        quadrants={[
          { title: 'Kaldıraç', sub: 'teklifle pazarlık' },
          { title: 'Stratejik', sub: 'ortaklık, yedek kaynak' },
          { title: 'Rutin', sub: 'süreci sadeleştir' },
          { title: 'Darboğaz', sub: 'kaynağı çeşitlendir' },
        ]}
        xLabel="tedarik riski →"
        yLabel="↑ harcama (en büyük ürüne göre)"
      />
      {/* Tur 94-E: matris dışı kalan ürünler açıklama kutusu değil — sayısı etikette, nedeni ipucunda (ekran kuralı 1) */}
      <BilgiNotu label={`${fmtInt(plotted.length)} ürün${(truncated ?? 0) + (excluded ?? 0) > 0 ? ` · ${fmtInt((truncated ?? 0) + (excluded ?? 0))} ürün matriste yok` : ''}`}>
        En büyük harcama {fmtOne((maxSpend || 0) / 1e6) ?? '—'} Mn TL.
        {(truncated ?? 0) > 0 && ` ${fmtInt(truncated)} ürün matriste yok: sunucu yalnız en büyük ${fmtInt(items.length)} ürünü veriyor.`}
        {(excluded ?? 0) > 0 &&
          ` ${fmtInt(excluded)} ürün yerleştirilmedi: harcaması sıfır ya da boş olan ürünler matrise girmez (${fmtInt(num(basis?.excluded_nonpositive_spend_items)) ?? '—'} kalem).`}
        {' '}Tedarik riski bu sürümde yalnız tedarikçi sayısından: 100 − (tedarikçi sayısı − 1) × 20. Tedarikçisi bilinmeyen ürün tek kaynak sayılır
        {num(basis?.no_supplier_as_single_source) ? ` (${fmtInt(num(basis?.no_supplier_as_single_source))} ürün)` : ''} — bu yalnız bölgeyi belirler. Kırmızı nokta Risk ekranının tek kaynak tanımıdır. Noktaya tıklayınca ürün çekmecesi açılır.
      </BilgiNotu>
    </>
  )
}
