import { useMemo, useState } from 'react'
import { excelSatirSuzgeci, satirAnahtari } from '../ui/tabloKurali'
import { FiltreliDataTable } from './satinalma/tabloFiltreBag'
import { buildUrl } from '../api/client'
import { useApiGet, useApiGetWithBasis } from '../api/query'
import { errorText } from '../components/ErrorBox'
import { useDisaAktar } from '../components/indirme'
import { useExcelEylemi } from '../components/IndirmeBildirimi'
import { useFilters, oncekiYilSorgusu } from '../shell/filters'
import { useDrawerStack } from '../drawer/drawerState'
import {
  BarTrend,
  Card,
  DecisionHeader,
  HBar,
  KpiTile,
  Metric,
  NoData,
  NoticeCard,
  Segmented,
  Skeleton,
  Sparkline,
  fmtInt,
  fmtOne,
  fmtPct,
  fmtSigned,
  type Column,
  type KpiCompare,
  type SentencePart,
  PanoSatir,
  EmptyState,
  ActionBar,
  PageFrame,
  MQ_PHONE,
  useMedia,
  TekSatirMetin,
} from '../ui'
import { parseKpis, parseTrend, type Kpis } from './ozet/veri'
import { AYNI_AY_DEGIL, ayniAylar, useOncekiYilKilidi } from './ozet/karar'
import { AnalysisLock, arr, findAnalysis, num, obj, str, useCaps } from './satinalma/kapsam'
import { FIRMA_ILK, FirmaGostergeleri, TumunuGoster, useIlkN } from './satinalma/firmaGostergeleri'
import { KARNE_BOYUT, ZAYIF_HALKA_MIN_KALEM, parseScorecardList, scoreOf, weakestLink, type KarneBoyut, type Scorecard } from './satinalma/veri'

// ── Veri ────────────────────────────────────────────────────────────────────

export interface Phase {
  median: number | null
  p90: number | null
  count: number | null
}
export interface LeadTime {
  stock: Phase
  approval: Phase
  histogram: { label: string; count: number | null }[]
  totalRows: number | null
  missingStock: number | null
  excludedNegative: number | null
  excludedOver: number | null
  /** Tur 47: onay da sipariş tarihi de yok (dışlandı) — eski adıyla "onay yok" DEĞİL */
  missingApproval: number | null
  /** Tur 47: onay yok → sipariş tarihi kullanılan · termin onaydan önce */
  onayYok: number | null
  terminOnce: number | null
}

const phase = (v: unknown): Phase => {
  const o = obj(v) ?? {}
  return { median: num(o.median), p90: num(o.p90), count: num(o.count) }
}

export function parseLeadTime(raw: unknown): LeadTime | null {
  const o = obj(raw)
  if (!o) return null
  const st = obj(o.stats) ?? {}
  const b = obj(o.basis) ?? {}
  return {
    stock: phase(st.order_to_stock),
    approval: phase(st.req_to_order),
    histogram: arr(obj(o.histogram)?.order_to_stock).map((h) => ({ label: str(h.label) ?? '?', count: num(h.count) })),
    totalRows: num(o.total_rows),
    missingStock: num(b.missing_stock_date),
    excludedNegative: num(b.excluded_negative),
    excludedOver: num(b.excluded_over_365),
    missingApproval: num(b.excluded_missing_approval_date),
    onayYok: num(b.onay_yok_kalem),
    terminOnce: num(b.termin_onaydan_once_kalem),
  }
}

/** Firma OTIF'i tek çağrıda: /api/analytics/breakdown?dim=firma&measure=otif (14 ayrı /kpis yerine). */
export interface FirmOtifRow {
  id: number
  name: string
  otif: number | null
  n: number | null
}
export function parseFirmOtif(raw: unknown): { rows: FirmOtifRow[]; excluded: number | null } {
  const o = obj(raw)
  const b = obj(o?.basis)
  const rows = arr(o?.rows)
    .filter((r) => str(r.kind) === 'deger' && num(r.key) !== null)
    .map((r) => ({ id: num(r.key) as number, name: str(r.label) ?? '—', otif: num(r.value), n: num(r.n) }))
  return { rows, excluded: num(obj(b?.measure_excluded)?.missing_delivery_status) }
}

/** OTIF yukarı iyi, süre aşağı iyi — yargı yalnız bu iki oranda (Mesaj 2 düzeltme 2). */
export function judged(cur: number | null, prev: number | null, higherIsBetter: boolean, unit: string, fmt: (v: number) => string, scaleMax?: number): KpiCompare {
  if (cur === null || prev === null) return { available: false, reason: prev === null ? 'yıl seçilmedi ya da önceki dönemde veri yok' : undefined }
  const d = cur - prev
  const flat = Math.abs(d) < 0.05
  const better = higherIsBetter ? d > 0 : d < 0
  return {
    available: true,
    deltaText: `${fmtSigned(d) ?? ''} ${unit}`,
    tone: flat ? 'notr' : better ? 'iyi' : 'kotu',
    direction: flat ? 'flat' : d > 0 ? 'up' : 'down',
    note: flat ? 'değişmedi' : better ? 'iyileşiyor' : 'kötüleşiyor',
    cur,
    prev,
    scaleMax,
    prevLabel: `önceki dönem ${fmt(prev)}`,
  }
}

export function buildPerformansSentence(k: Kpis | null, prev: Kpis | null, weakest: Scorecard | null, lt: LeadTime | null, minItems = ZAYIF_HALKA_MIN_KALEM): SentencePart[] {
  const parts: SentencePart[] = []
  if (k?.otif !== null && k?.otif !== undefined) {
    parts.push('Tam teslim ', {
      text: fmtPct(k.otif) ?? '',
      mono: true,
      title: 'OTIF · dayanak',
      detail: `Teslim durumu "OK" olan kalem / teslim durumu bilinen kalem${k.basis?.otif.n !== null && k.basis?.otif.n !== undefined ? ` (${fmtInt(k.basis.otif.n)} kalem)` : ''}. Durumu boş kalem paydaya girmez.`,
    })
    if (prev?.otif !== null && prev?.otif !== undefined) {
      const d = k.otif - prev.otif
      parts.push(', geçen döneme göre ', { text: `${fmtSigned(d) ?? ''} puan`, mono: true, tone: d < -0.05 ? 'uyari' : 'notr', title: 'Önceki dönem', detail: `Önceki dönem OTIF ${fmtPct(prev.otif)}.` })
      parts.push(Math.abs(d) < 0.05 ? ' değişmedi' : d > 0 ? ' iyileşti' : ' kötüleşti')
    }
    if (weakest?.name && weakest.otif !== null) {
      parts.push('; en zayıf halka ', { text: weakest.name, tone: 'uyari', title: 'En düşük OTIF', detail: `En az ${fmtInt(minItems)} kalemi olan tedarikçiler içinde en düşük OTIF (${fmtPct(weakest.otif)}, ${fmtInt(weakest.items) ?? '—'} kalem). Daha az kalemli tedarikçi küçük örneklemdir, manşete çıkmaz. Karne yalnız en az 2 siparişi olan tedarikçileri alır.` }, ` (${fmtPct(weakest.otif)})`)
    }
    parts.push('. ')
  }
  const avg = k?.leadTime ?? null
  const med = lt?.stock.median ?? null
  if (avg !== null) {
    parts.push('Teslim süresi ortalaması ', { text: `${fmtOne(avg)} gün`, mono: true, title: 'Ortalama teslim süresi', detail: 'Sipariş onayı → stok girişi; negatif ve üst sınırı aşan süreler dışlanır.' })
    if (med !== null) {
      parts.push(', medyanı ', { text: `${fmtInt(med)} gün`, mono: true, title: 'Medyan teslim süresi', detail: `Kalemlerin yarısı ${fmtInt(med)} günde girdi (${fmtInt(lt?.stock.count) ?? '—'} kalem).` })
      if (avg > med * 1.15) parts.push(': uzun kuyruk ortalamayı yukarı çekiyor')
    }
    parts.push('.')
  }
  return parts
}

// ── Ekran ──────────────────────────────────────────────────────────────────

export function PerformansPage() {
  const { apiQuery, yil, firma } = useFilters()
  const prevQuery = useMemo(() => oncekiYilSorgusu(apiQuery), [apiQuery])   // Tur 83-G: alan süzgeci de gider
  const { caps } = useCaps()
  const kpisQ = useApiGet('/api/analytics/kpis', { query: apiQuery })
  const kpisPrevQ = useApiGet('/api/analytics/kpis', { query: prevQuery }, { enabled: yil !== null })
  const ltQ = useApiGet('/api/analytics/lead-time', { query: apiQuery })
  const ltPrevQ = useApiGet('/api/analytics/lead-time', { query: prevQuery }, { enabled: yil !== null })
  const cardQ = useApiGetWithBasis('/api/analytics/supplier-scorecard', { query: apiQuery })
  const cardPrevQ = useApiGetWithBasis('/api/analytics/supplier-scorecard', { query: prevQuery }, { enabled: yil !== null })
  // X4 aynı aylar: Özet'le aynı uçlar (önbellek paylaşılır) ve aynı kural (ozet/karar ayniAylar)
  const trendQ = useApiGetWithBasis('/api/analytics/monthly-trend', { query: apiQuery })
  const trendPrevQ = useApiGetWithBasis('/api/analytics/monthly-trend', { query: prevQuery }, { enabled: yil !== null })
  const compQ = useApiGetWithBasis('/api/analytics/companies')
  const firmQ = useApiGet('/api/analytics/breakdown', { query: { ...apiQuery, dim: 'firma', measure: 'otif', limit: 50 } })

  const k = kpisQ.data !== undefined ? parseKpis(kpisQ.data) : null
  const kp = kpisPrevQ.data !== undefined ? parseKpis(kpisPrevQ.data) : null
  const lt = ltQ.data !== undefined ? parseLeadTime(ltQ.data) : null
  const ltPrev = yil !== null && ltPrevQ.data !== undefined ? parseLeadTime(ltPrevQ.data) : null
  const sup = useMemo(() => (cardQ.data ? parseScorecardList(cardQ.data.data) : null), [cardQ.data])
  const supPrev = useMemo(() => {
    const m = new Map<number, number | null>()
    if (cardPrevQ.data) for (const s of parseScorecardList(cardPrevQ.data.data)) m.set(s.supplierId, s.otif)
    return m
  }, [cardPrevQ.data])
  const weakest = sup ? weakestLink(sup) : null
  // X1: önceki yıl verisi yoksa karşılaştırma KİLİTLİ — fark, "geçen döneme göre" ve Önceki sütunu çizilmez
  const kilit = useOncekiYilKilidi(yil, firma)
  // X4: önceki yıl yalnız AYNI AYLARLA kıyaslanır (7 ay × 7 ay); ay kümesi farklıysa fark çizilmez
  const trendCur = trendQ.data ? parseTrend(trendQ.data.data) : null
  const trendPrev = trendPrevQ.data ? parseTrend(trendPrevQ.data.data) : null
  const ayni = ayniAylar(trendCur, trendPrev)
  const karsilastir = yil !== null && !kilit.locked && ayni
  const kilitli: KpiCompare | null = kilit.locked
    ? { available: false, reason: kilit.text }
    : yil !== null && trendCur && trendPrev && trendPrev.length > 0 && !ayni
      ? { available: false, reason: AYNI_AY_DEGIL }
      : null
  const parts = buildPerformansSentence(k, karsilastir ? kp : null, weakest, lt)
  const approvalCap = findAnalysis(caps, 'talep_onay_suresi')
  // Tedarikçi karnesi kapsamı (≥N kalem / Tümü) sayfada tutulur: ekran ve Excel aynı kapsamı kullanır
  const [kapsam, setKapsam] = useState<KarneKapsam>('esik')
  // ekrandaki tablo filtresi (istemci) → Excel satırları (sunucu `karne.anahtar` = tedarikçi kimliği)
  const [suz, setSuz] = useState<{ anahtarlar: string[]; etiketler: string[] } | null>(null)
  const setSuzulmus = (rows: { supplierId: number | null }[] | null, etiketler: string[]) => setSuz(rows ? { anahtarlar: rows.map((r) => satirAnahtari(r.supplierId)), etiketler } : null)
  // Tur 19A1: ana tablo Tedarikçi karnesi (ekrandaki kapsam; "Önceki" yalnız ekran gösteriyorsa) + firma/teslim kartları
  const disaAktar = useDisaAktar({
    secimSayisi: 0,
    secimUrl: null,
    listeUrl: buildUrl('/api/export/performans.xlsx', null, {
      ...apiQuery,
      min_kalem: kapsam === 'esik' ? ZAYIF_HALKA_MIN_KALEM : undefined,
      onceki: karsilastir ? 1 : undefined,
      ...excelSatirSuzgeci(suz?.anahtarlar ?? null, suz?.etiketler),
    }),
  })
  // Tur 48-H (KAPI karar 4): Excel sayfa başlığında değil ana tablonun (Tedarikçi karnesi) çatısında
  const excelE = useExcelEylemi(disaAktar, { sayi: 'Tüm tablolar tek dosyada', testId: 'performans-excel' })

  return (
    <PageFrame density="pano" className="page dui-listpage dui-listpage--pano dui-pano" eylemler={<ActionBar eylemler={{ excel: excelE }} label="Performans eylemleri" />}>
      <DecisionHeader
        title="Performans"
        parts={parts}
        rule="Renk yalnız nesnel yönde: OTIF yukarı, süre aşağı iyidir."
        status={
          kpisQ.isPending ? (
            <Skeleton layout="cumle" label="Karar cümlesi yükleniyor" />
          ) : kpisQ.isError ? (
            <NoticeCard kind="hata" title="Performans alınamadı">
              {errorText(kpisQ.error)} — ekranda eski sayı bırakılmaz.
            </NoticeCard>
          ) : undefined
        }
      >
      </DecisionHeader>
      <PanoSatir>
        <KpiTile
          label="Tam teslim"
          value={k?.otif !== null && k?.otif !== undefined ? fmtOne(k.otif) : null}
          unit="%"
          loading={kpisQ.isPending}
          compare={kilitli ?? judged(k?.otif ?? null, karsilastir ? kp?.otif ?? null : null, true, 'puan', (v) => fmtPct(v) ?? '—', 100)}
          why={k?.basis ? { title: 'Tam teslim · dayanak', basis: { formula: 'OK kalem / teslim durumu bilinen kalem (termine bakmaz, iptal hariç)', included: k.basis.otif.n !== null && k.basis.itemCount !== null ? { n: k.basis.otif.n, total: k.basis.itemCount, unit: 'kalem' } : undefined, notes: [{ count: k.basis.otif.missingStatus, text: 'kalemde teslim durumu boş (paydaya girmez)' }] } } : null}
        />
        <KpiTile
          label="Ort. teslim süresi"
          value={k?.leadTime !== null && k?.leadTime !== undefined ? fmtOne(k.leadTime) : null}
          unit="gün"
          loading={kpisQ.isPending}
          compare={kilitli ?? judged(k?.leadTime ?? null, karsilastir ? kp?.leadTime ?? null : null, false, 'gün', (v) => `${fmtOne(v)} gün`)}
          why={k?.basis ? { title: 'Ortalama teslim süresi · dayanak', basis: { formula: 'onay (yoksa sipariş tarihi) → stok girişi (gün)', included: k.basis.lead.n !== null && k.basis.itemCount !== null ? { n: k.basis.lead.n, total: k.basis.itemCount, unit: 'kalem' } : undefined, notes: [{ count: k.basis.lead.missingStockDate, text: 'kalemde stok giriş tarihi yok' }, { count: k.basis.lead.tutarsizTarih, text: 'kalemde tutarsız tarih (stok girişi onaydan önce), süreye girmedi' }, { count: k.basis.lead.onayYok, text: 'kalemde onay tarihi yok — sipariş tarihi kullanıldı' }, { count: k.basis.lead.terminOnce, text: 'kalemde termin onaydan önce (söz verilen süre tutarsız sayılır)' }, { count: k.basis.lead.baslangicYok, text: 'kalemde onay da sipariş tarihi de yok, hesaba girmedi' }].filter((n) => (n.count ?? 0) > 0) } } : null}
        />
        <KpiTile
          label="Medyan teslim süresi"
          value={lt?.stock.median !== null && lt?.stock.median !== undefined ? fmtInt(lt.stock.median) : null}
          unit="gün"
          loading={ltQ.isPending}
          compare={kilitli ?? judged(lt?.stock.median ?? null, karsilastir ? ltPrev?.stock.median ?? null : null, false, 'gün', (v) => `${fmtInt(v)} gün`)}
          sub={lt?.stock.median !== null && lt?.stock.median !== undefined ? `kalemlerin yarısı ${fmtInt(lt.stock.median)} günde girdi` : undefined}
          why={lt ? { title: 'Medyan · dayanak', basis: { formula: 'onay (yoksa sipariş tarihi) → stok girişi, sıralı ortanca', notes: [{ count: lt.stock.count, text: 'kalem hesaba girdi' }, { count: lt.excludedNegative, text: 'tutarsız tarih (stok girişi onaydan önce) dışlandı' }, { count: lt.excludedOver, text: 'üst sınırı aşan süre dışlandı' }, { count: lt.onayYok, text: 'kalemde onay tarihi yok — sipariş tarihi kullanıldı' }, { count: lt.terminOnce, text: 'kalemde termin onaydan önce (söz verilen süre tutarsız sayılır)' }, { count: lt.missingApproval, text: 'kalemde onay da sipariş tarihi de yok, dışlandı' }].filter((n) => (n.count ?? 0) > 0) } } : null}
        />
        <KpiTile
          label="Onay hızı · medyan"
          value={lt?.approval.median !== null && lt?.approval.median !== undefined ? fmtInt(lt.approval.median) : null}
          unit="gün"
          loading={ltQ.isPending}
          compare={{ available: false }}
          sub={
            <>
              talep → onay · {fmtInt(lt?.approval.count) ?? '—'} kalem
              {approvalCap?.status === 'kismi' && ` · kısmi veri (${fmtPct(approvalCap.requires.find((r) => r.status === 'kismi')?.pct) ?? '—'})`}
            </>
          }
          why={lt ? { title: 'Onay hızı · dayanak', basis: { formula: 'sipariş onay tarihi − talep tarihi (gün), kalem bazında', notes: [{ count: lt.approval.count, text: 'kalem hesaba girdi (talep tarihi dolu)' }] } } : null}
        />
      </PanoSatir>

      <AnalysisLock caps={caps} analysisKey="otif" what="Tedarikçi OTIF’i hesaplanmaz.">
        <KarneCard kapsam={kapsam} onKapsam={setKapsam} onSuz={setSuzulmus} rows={sup} prev={karsilastir ? supPrev : null} kilitMetni={kilitli?.available === false ? kilitli.reason ?? null : null} loading={cardQ.isPending} error={cardQ.isError ? cardQ.error : null} basis={cardQ.data ? obj(cardQ.data.basis) : null} />
      </AnalysisLock>

      <PanoSatir>
        <AnalysisLock caps={caps} analysisKey="otif" what="OTIF hesaplanmaz; 0 yazılmaz.">
          <FirmOtif companies={compQ.data?.data} companiesError={compQ.isError ? compQ.error : null} breakdown={firmQ.data} loading={firmQ.isPending} error={firmQ.isError ? firmQ.error : null} />
        </AnalysisLock>
        {/* Tur 60-E: kısa iki kart (dağılım + onay hızı) uzun firma listesinin yanında üst üste — satır boşuna uzamaz */}
        <div className="dui-stack">
          <AnalysisLock caps={caps} analysisKey="teslim_suresi" what="Teslim süresi dağılımı çizilmez.">
            <Card title="Teslim süresi dağılımı" sub="gün · onay (yoksa sipariş tarihi) → stok girişi · kalem sayısı · 30 günlük kovalar">
              {ltQ.isPending ? (
                <Skeleton layout="kart" adet={1} label="Dağılım yükleniyor" />
              ) : ltQ.isError ? (
                <NoticeCard kind="hata" title="Teslim süresi alınamadı">{errorText(ltQ.error)}</NoticeCard>
              ) : lt && lt.histogram.length > 0 ? (
                <BarTrend
                  label="Teslim süresi dağılımı"
                  highlightLast={false}
                  formatValue={(v) => fmtInt(v) ?? ''}
                  bars={lt.histogram.map((h) => ({ key: h.label, label: h.label.replace('g', ''), value: h.count, title: `${h.label}: ${fmtInt(h.count) ?? 'veri yok'} kalem` }))}
                  footer={
                    <>
                      medyan {fmtInt(lt.stock.median) ?? '—'} gün · ortalama {fmtOne(k?.leadTime) ?? '—'} gün · %90 {fmtInt(lt.stock.p90) ?? '—'} gün · {fmtInt(lt.missingStock) ?? '—'} kalemde stok giriş tarihi yok
                    </>
                  }
                />
              ) : (
                <EmptyState kind="veri-yok" title="Bu seçimde teslim süresi hesaplanan kalem yok" />
              )}
            </Card>
          </AnalysisLock>
          <AnalysisLock caps={caps} analysisKey="talep_onay_suresi" what="Talep → onay süresi hesaplanmaz.">
            <Card title="Onay hızı" sub="talep → onay · gün">
              {ltQ.isPending ? (
                <Skeleton layout="kart" adet={1} label="Onay hızı yükleniyor" />
              ) : lt ? (
                <>
                  <div className="dui-grid-3">
                    <Metric label="%50" value={lt.approval.median !== null ? <span className="dui-num">{fmtInt(lt.approval.median)} gün</span> : null} sub="içinde onaylandı" />
                    <Metric label="%90" value={lt.approval.p90 !== null ? <span className="dui-num">{fmtInt(lt.approval.p90)} gün</span> : null} sub="içinde onaylandı" />
                    <Metric label="Hesaba giren" value={lt.approval.count !== null ? <span className="dui-num">{fmtInt(lt.approval.count)}</span> : null} sub="kalem (talep tarihi dolu)" />
                  </div>
                  <NoticeCard kind="veri-yok" title="Firma bazında onay hızı yok">
                    Sunucu talep → onay süresini firma kırılımıyla vermiyor; firma satırları uydurulmaz.
                  </NoticeCard>
                </>
              ) : null}
            </Card>
          </AnalysisLock>
        </div>
      </PanoSatir>

      {/* T24A: Sipariş süreleri (talep → sipariş · sipariş → onay) — sipariş tarihi yoksa kilitli. Tur 60-E: ayrı kart değil,
          firma göstergeleri tablosunun iki sütunu (aynı uç, aynı firma listesi ikinci kez çizilmez). */}
      <AnalysisLock caps={caps} analysisKey="siparis_sureleri" what="Sipariş süreleri (talep → sipariş · sipariş → onay) hesaplanmaz; sipariş tarihi sütunu yüklenince açılır.">
        {null}
      </AnalysisLock>

      {/* Mesaj 14 N3: firma göstergeleri (Zamanında · ortalama gecikme · kapanma süresi) + T24A sipariş süreleri */}
      <FirmaGostergeleri bolum="performans" sureler={findAnalysis(caps, 'siparis_sureleri')?.status !== 'kapali'} />
    </PageFrame>
  )
}

/** Tur 60-E: masaüstünde “Firmaya göre tam teslim” ilk bu kadar firmayla açılır (yan kartlarla dengeli). */
export const FIRMA_OTIF_ILK = 10

function FirmOtif({ companies, companiesError, breakdown, loading, error }: { companies: unknown; companiesError: unknown; breakdown: unknown; loading: boolean; error: unknown }) {
  const { firma } = useFilters()
  const telefon = useMedia(MQ_PHONE)
  const list = arr(companies)
    .map((c) => ({ id: num(c.id), name: str(c.name) ?? str(c.code) ?? '—' }))
    .filter((c): c is { id: number; name: string } => c.id !== null && (firma === null || c.id === firma))
  const bd = breakdown !== undefined ? parseFirmOtif(breakdown) : null
  const byId = new Map((bd?.rows ?? []).map((r) => [r.id, r]))
  // Kırılımda satırı olmayan firma = bu süzgeçte kalemi yok → OTIF 0 DEĞİL, veri yok.
  const rows = list
    .map((c) => {
      const r = byId.get(c.id)
      return { ...c, otif: r?.otif ?? null, n: r?.n ?? null }
    })
    .sort((a, b) => (b.otif ?? -1) - (a.otif ?? -1))
  const none = rows.filter((r) => r.otif === null)
  // Tur 60-E: uzun firma listesi yan kartı boşuna uzatmasın — ilk N (telefonda FIRMA_ILK) + "Tümünü göster (N)", sessiz kesme yok
  const ilk = telefon ? FIRMA_ILK : FIRMA_OTIF_ILK
  const ilkN = useIlkN(rows, ilk)
  if (companiesError) return <Card title="Firmaya göre OTIF"><NoticeCard kind="hata" title="Firma listesi alınamadı">{errorText(companiesError)}</NoticeCard></Card>
  return (
    <Card title="Firmaya göre tam teslim" sub="%, kalem bazında · termine bakmaz · tek kırılım çağrısı">
      {loading ? (
        <Skeleton layout="kart" adet={1} label="Firma OTIF yükleniyor" />
      ) : error ? (
        <NoticeCard kind="hata" title="Firma OTIF’i alınamadı">{errorText(error)}</NoticeCard>
      ) : rows.length === 0 ? (
        <EmptyState kind="veri-yok" title="Firma yok" />
      ) : (
        <div className="dui-stack">
          {ilkN.gorunen.map((r) => (
            <HBar
              key={r.id}
              label={r.name}
              value={r.otif}
              max={100}
              valueText={r.otif !== null ? fmtPct(r.otif) : undefined}
              note={r.n !== null ? `${fmtInt(r.n)} kalem` : undefined}
              title={`${r.name}: ${r.otif !== null ? fmtPct(r.otif) : 'veri yok'}`}
            />
          ))}
          {ilkN.fazla && <TumunuGoster toplam={rows.length} ilk={ilk} tum={ilkN.tum} onClick={ilkN.degistir} birim="firmayı" testId="firma-otif-tumu" />}
        </div>
      )}
      {!loading && !error && none.length > 0 && (
        <span className="dui-card__sub">
          {none.map((r) => r.name).join(', ')}: {none.length === 1 ? 'bu firmada' : 'bu firmalarda'} teslim durumu bilinen kalem yok; OTIF 0 değil, hesaplanmadı.
        </span>
      )}
      {bd !== null && bd.excluded !== null && bd.excluded > 0 && <span className="dui-card__sub">{fmtInt(bd.excluded)} kalemde teslim durumu boş (paydaya girmez)</span>}
    </Card>
  )
}

function DimCell({ s, k }: { s: Scorecard; k: KarneBoyut }) {
  const v = scoreOf(s, k)
  if (v !== null) return <>{fmtInt(v)}</>
  const why = s.reasons[k] ?? 'veri yok'
  return (
    <span title={why} aria-label={`veri yok: ${why}`} data-testid="karne-null">
      <NoData />
    </span>
  )
}

type KarneKapsam = 'esik' | 'tum'
type KarneRow = Scorecard & { prevOtif: number | null }

function KarneCard({ kapsam, onKapsam: setKapsam, onSuz, rows, prev, kilitMetni = null, loading, error, basis }: { kapsam: KarneKapsam; onKapsam: (k: KarneKapsam) => void; onSuz?: (rows: { supplierId: number | null }[] | null, etiketler: string[]) => void; rows: Scorecard[] | null; prev: Map<number, number | null> | null; kilitMetni?: string | null; loading: boolean; error: unknown; basis: Record<string, unknown> | null }) {
  const { open } = useDrawerStack()
  // Tur 83: telefonda karne 10'ar sayfa (20 satır sayfayı 1.800 px uzatıyordu); gezgin aynı
  const telefon = useMedia(MQ_PHONE)
  const all: KarneRow[] = (rows ?? []).map((r) => ({ ...r, prevOtif: prev ? prev.get(r.supplierId) ?? null : null }))
  const big = all.filter((r) => r.items !== null && r.items >= ZAYIF_HALKA_MIN_KALEM)
  const data = kapsam === 'esik' ? big : all
  const minDims = num(basis?.min_dims_for_total)
  const dimCols: Column<KarneRow>[] = KARNE_BOYUT.map((b) => ({
    key: b.key,
    header: b.label,
    cell: (r: KarneRow) => <DimCell s={r} k={b.key} />,
    sortValue: (r: KarneRow) => scoreOf(r, b.key),
    tur: 'sayi' as const,
    width: b.key === 'price_stability' ? '96px' : '64px',
    mono: true,
    ...(b.key === 'otif_pct' ? { phoneSlot: 'value' as const } : { priority: 2 as const }),
  }))
  const cols: Column<KarneRow>[] = [
    { key: 'ad', header: 'Tedarikçi', cell: (r) => <span className="dui-truncate" title={r.name ?? undefined}>{r.name ?? <NoData />}</span>, sortValue: (r) => r.name, width: 'minmax(180px, 3fr)', phoneSlot: 'title' },
    ...dimCols,
    {
      key: 'toplam',
      header: 'Toplam',
      cell: (r) =>
        r.total !== null ? (
          fmtInt(r.total)
        ) : (
          <span title={`${fmtInt(r.totalDims) ?? '—'} boyut dolu; toplam için en az ${fmtInt(minDims) ?? '—'} dolu boyut gerekir`}>
            <NoData />
          </span>
        ),
      sortValue: (r) => r.total,
      tur: 'sayi',
      width: '64px',
      mono: true,
      phoneSlot: 'badge',
    },
    {
      key: 'seri',
      header: '6 ay OTIF',
      cell: (r) => (
        <Sparkline
          values={r.otif6m.map((m) => m.pct)}
          width={72}
          height={18}
          label={`son 6 ay OTIF: ${r.otif6m.map((m) => `${m.month} ${m.pct === null ? 'veri yok' : fmtPct(m.pct)}`).join(', ')}`}
        />
      ),
      width: '84px',
      priority: 3,
    },
    { key: 'once', header: 'Önceki', tur: 'sayi', cell: (r) => (prev ? fmtPct(r.prevOtif) ?? <NoData /> : '—'), sortValue: (r) => r.prevOtif, priority: 3 },
    { key: 'kalem', header: 'Kalem', tur: 'sayi', cell: (r) => fmtInt(r.items) ?? <NoData />, sortValue: (r) => r.items, phoneSlot: 'meta' },
  ]
  const nullCounts = obj(basis?.null_dimension_counts_eligible)
  return (
    <Card
      title="Tedarikçi karnesi · 5 boyut"
      sub={`OTIF artan · varsayılan en az ${fmtInt(ZAYIF_HALKA_MIN_KALEM)} kalem · ${prev ? 'önceki = geçen yılın aynı süzgeci' : kilitMetni ? `önceki OTIF: ${kilitMetni}` : 'önceki OTIF için yıl seçin'}`}
      right={
        <Segmented
          label="Karne kapsamı"
          value={kapsam}
          onChange={setKapsam}
          options={[
            { value: 'esik', label: `≥${fmtInt(ZAYIF_HALKA_MIN_KALEM)} kalem · ${fmtInt(big.length) ?? '0'}` },
            { value: 'tum', label: `Tümü · ${fmtInt(all.length) ?? '0'}` },
          ]}
        />
      }
    >
      {loading ? (
        <Skeleton layout="tablo" satir={6} label="Tedarikçi karnesi yükleniyor" />
      ) : error ? (
        <NoticeCard kind="hata" title="Tedarikçi karnesi alınamadı">{errorText(error)}</NoticeCard>
      ) : (
        <>
          <FiltreliDataTable
            tablo="performans"
            onSuz={onSuz}
            rows={data}
            columns={cols}
            rowKey={(r) => String(r.supplierId)}
            label="Tedarikçi karnesi"
            sayfaBoyu={telefon ? 10 : 20}
            onOpen={(r) => open({ kind: 'tedarikci', id: r.supplierId })}
            minWidth={820}
            initialSort={{ key: 'otif_pct', dir: 'asc' }}
            empty={<EmptyState kind="veri-yok" title={all.length === 0 ? 'Karnede tedarikçi yok' : `En az ${fmtInt(ZAYIF_HALKA_MIN_KALEM)} kalemi olan tedarikçi yok`} />}
          />
          {/* Tur 83: açıklama ve dayanak telefonda 8-10 satıra sarıyordu — tek satır, tamamı (i) içinde */}
          <TekSatirMetin className="dui-card__sub" baslik="Karne açıklaması">
            Boş hücre = veri yok (0 değil), nedeni ipucunda. {fmtInt(ZAYIF_HALKA_MIN_KALEM)} kalem eşiği ekranın sabitidir (sunucuda ayarı yok); altındaki tedarikçi “en zayıf halka” olamaz.
          </TekSatirMetin>
          {basis && (
            <TekSatirMetin className="dui-card__sub" baslik="Karne dayanağı" testId="karne-dayanak">
              {fmtInt(num(basis.excluded_under_2_orders)) ?? '—'} tedarikçi 2’den az siparişi olduğu için karnede yok
              {nullCounts ? ` · veri yok: ${KARNE_BOYUT.map((b) => `${b.label} ${fmtInt(num(nullCounts[b.key])) ?? '—'}`).join(', ')}` : ''}
              {num(basis.total_score_null_eligible) !== null ? ` · toplamı hesaplanmayan ${fmtInt(num(basis.total_score_null_eligible))}` : ''}
              {str(basis.total_score_rule) ? ` · ${str(basis.total_score_rule)}` : ''}
              {num(basis.tutarsiz_tarih) ? ` · tutarsız tarih ${fmtInt(num(basis.tutarsiz_tarih))} kalem (stok girişi onaydan önce; teslim süresine girmedi)` : ''}
              {num(basis.onay_yok_kalem) ? ` · onay tarihi yok — sipariş tarihi kullanılan ${fmtInt(num(basis.onay_yok_kalem))} kalem` : ''}
              {num(basis.termin_onaydan_once_kalem) ? ` · termin onaydan önce ${fmtInt(num(basis.termin_onaydan_once_kalem))} kalem` : ''}
              {str(obj(basis.tutarsiz_tarih_tablo_disi)?.etiket) ? ` · tablo dışı: ${str(obj(basis.tutarsiz_tarih_tablo_disi)?.etiket)}` : ''}
            </TekSatirMetin>
          )}
        </>
      )}
    </Card>
  )
}
