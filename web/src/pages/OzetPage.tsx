import { useCallback, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { useApiGet, useApiGetWithBasis } from '../api/query'
import { VeriEskiSeridi } from './satinalma/VeriEskiSeridi'
import { useDrawerStack } from '../drawer/drawerState'
import { parseFirmalar } from '../drawer/FirmaCekmece'
import { useFilters, filterSearch, oncekiYilSorgusu } from '../shell/filters'
import { errorText } from '../components/ErrorBox'
import { buildUrl } from '../api/client'
import { useDisaAktar } from '../components/indirme'
import { useExcelEylemi } from '../components/IndirmeBildirimi'
import {
  BarTrend,
  Button,
  Card,
  DecisionHeader,
  KpiTile,
  LedgerSection,
  NoticeCard,
  Skeleton,
  fmtAmount,
  fmtInt,
  fmtOne,
  fmtPct,
  fmtScaled,
  fmtSigned,
  pctChange,
  type Bar,
  type KpiCompare,
  fmtDate,
  ActionBar,
  EmptyState,
  ErrorState,
  PageFrame,
  useDengesizSatir,
  useMedia,
  MQ_PHONE,
  MQ_TABLET_DOWN,
} from '../ui'
import { ONCEKI_YIL_YOK, useOncekiYilKilidi, buildComparison, buildDecision, donemsizKiyas, lateInvoiceTotal, oldOrdersTotal, singleSourceTotal, type Comparison, type Pair } from './ozet/karar'
import { ParaninYolu } from './ozet/ParaninYolu'
import { BosVeri, useSifirlama } from './ozet/BosVeri'
import { OzetEkBolumu } from './satinalma/yapisal'
import { firmaRenkTablosu } from '../shell/firmaRenk'
import { useFirmaVeriYokMetni } from './mobil/FirmaYetkisi'
import {
  dovizCevrildiMetni,
  harcamaNotlari,
  kurYokNotu,
  parseCompanyBasis,
  parseFlowBasis,
  parseFlows,
  parseKpis,
  parseRisk,
  parseTrend,
  parseTrendBasis,
  type Kpis,
  type MonthPoint,
  type Risk,
} from './ozet/veri'

const AY = ['Oca', 'Şub', 'Mar', 'Nis', 'May', 'Haz', 'Tem', 'Ağu', 'Eyl', 'Eki', 'Kas', 'Ara']
const AY_UZUN = ['Ocak', 'Şubat', 'Mart', 'Nisan', 'Mayıs', 'Haziran', 'Temmuz', 'Ağustos', 'Eylül', 'Ekim', 'Kasım', 'Aralık']

/** Özet: karar cümlesi · göstergeler · paranın yolu · risk defteri · aylık harcama · veri dayanağı. */
export function OzetPage() {
  // Tur 63-D: özet satırı (Risk defteri · Aylık harcama · Veri dayanağı) doğal boyları dengesizse iki sütun, dayanak kısa sütunda aylık harcamanın altında (Tur 85)
  const ozetSatiri = useRef<HTMLDivElement>(null)
  const ozetDengesiz = useDengesizSatir(ozetSatiri, 'dui-grid-summary--dengeli')
  const { apiQuery, yil, firma } = useFilters()
  const prevQuery = useMemo(() => oncekiYilSorgusu(apiQuery), [apiQuery])   // Tur 83-G: alan süzgeci de gider
  const filtered = yil !== null || firma !== null

  const kpisQ = useApiGet('/api/analytics/kpis', { query: apiQuery })
  const kpisPrevQ = useApiGet('/api/analytics/kpis', { query: prevQuery }, { enabled: yil !== null })
  const trendQ = useApiGetWithBasis('/api/analytics/monthly-trend', { query: apiQuery })
  const trendPrevQ = useApiGetWithBasis('/api/analytics/monthly-trend', { query: prevQuery }, { enabled: yil !== null })
  const flowQ = useApiGetWithBasis('/api/analytics/sankey', { query: apiQuery })
  const riskQ = useApiGet('/api/analytics/risk', { query: apiQuery })
  const compQ = useApiGetWithBasis('/api/analytics/companies')

  const kpis = kpisQ.data !== undefined ? parseKpis(kpisQ.data) : null
  const kpisPrev = kpisPrevQ.data !== undefined ? parseKpis(kpisPrevQ.data) : null
  const trend = trendQ.data ? parseTrend(trendQ.data.data) : null
  const trendPrev = trendPrevQ.data ? parseTrend(trendPrevQ.data.data) : null
  const flows = flowQ.data ? parseFlows(flowQ.data.data) : null
  const flowBasis = flowQ.data ? parseFlowBasis(flowQ.data.basis) : null
  const risk = riskQ.data !== undefined ? parseRisk(riskQ.data) : null
  const compData = compQ.data?.data
  const firmaRenk = useMemo(() => firmaRenkTablosu(compData), [compData])
  // firma adı → kimlik (firma çekmecesi; yetki sunucuda — listede olmayan firma bağlantı olmaz)
  const firmaIds = useMemo(() => new Map(parseFirmalar(compData).flatMap((f) => (f.name ? [[f.name, f.id] as const] : []))), [compData])
  const { open: openDrawer } = useDrawerStack()
  const onFirma = useCallback(
    (name: string) => {
      const id = firmaIds.get(name)
      return id === undefined ? undefined : () => openDrawer({ kind: 'firma', id })
    },
    [firmaIds, openDrawer],
  )

  // X1: kabuk çipiyle aynı karar — kayıtlarda önceki yıl yoksa karşılaştırma kilitli (aynı uç, önbellek paylaşılır)
  const kilitli = useOncekiYilKilidi(yil, firma).locked
  const cmp = buildComparison(yil, trend, trendPrev, kpis, kpisPrev, kilitli)
  const parts = buildDecision({ yil, kpis, comparison: cmp, flows, risk, filtered })
  const periodText = `Dönem: ${yil ?? 'tüm yıllar'} · Firma: ${firma ? `#${firma}` : 'tüm firmalar'}`
  // Tur 14F: sıfırlama sonrası pano sıfır göstermez — kayıtta firma yoksa ve sıfırlama kaydı varsa "Henüz veri yok"
  const sifirlama = useSifirlama()
  const bos = compData !== undefined && parseFirmalar(compData).length === 0 && !firma && sifirlama !== null
  // Mesaj 40 (Tur 52b): pano Excel'i eylem çubuğunda — her kart ayrı sayfa (/api/export/ozet.xlsx)
  const da = useDisaAktar({ secimSayisi: 0, secimUrl: null, listeUrl: bos ? null : buildUrl('/api/export/ozet.xlsx', null, apiQuery) })
  const excel = useExcelEylemi(da, { sayi: 'Her kart ayrı sayfa', testId: 'ozet-excel' })

  return (
    <PageFrame density="pano" className="page" etiketId="sayfa-baslik" eylemler={<ActionBar eylemler={{ excel }} label="Özet eylemleri" />}>
      <DecisionHeader
        title="Özet"
        parts={parts}
        rule="Cümle kurala göre yazılır: en büyük değişim, en büyük pay, açık riskler. Altı çizili her değer dayanağını açar."
        status={
          kpisQ.isPending ? (
            <Skeleton layout="cumle" label="Karar cümlesi yükleniyor" />
          ) : kpisQ.isError ? (
            <ErrorState title="Özet alınamadı" message={`${errorText(kpisQ.error)} — ekranda eski sayı bırakılmaz.`} onRetry={() => void kpisQ.refetch()} />
          ) : undefined
        }
      >
        <VeriEskiSeridi />
        {kpis && !kpis.basis && (
          <NoticeCard kind="hata" title="Sunucu dayanak bilgisi göndermedi">
            Göstergeler doğrulanamaz; kaç kayıttan hesaplandıkları bilinmiyor.
          </NoticeCard>
        )}
      </DecisionHeader>

      {bos && sifirlama && <BosVeri s={sifirlama} />}
      {!bos && !kpisQ.isError && <KpiRow kpis={kpis} loading={kpisQ.isPending} cmp={cmp} periodText={periodText} />}

      {!bos && (
        <>
      <ParaninYolu
        rows={flows}
        basis={flowBasis}
        loading={flowQ.isPending}
        error={flowQ.isError ? flowQ.error : null}
        risk={risk}
        filtered={filtered}
        firmaRenk={firmaRenk}
        onFirma={onFirma}
      />

      <div ref={ozetSatiri} className={ozetDengesiz ? 'dui-grid-summary dui-grid-summary--dengeli' : 'dui-grid-summary'}>
        <RiskDefteri risk={risk} loading={riskQ.isPending} error={riskQ.isError ? riskQ.error : null} filtered={filtered} dengesiz={ozetDengesiz} />
        <AylikHarcama
          cur={trend}
          prev={yil !== null && !kilitli ? trendPrev : null}
          yil={yil}
          kilitli={kilitli}
          loading={trendQ.isPending}
          error={trendQ.isError ? trendQ.error : null}
          excluded={trendQ.data ? parseTrendBasis(trendQ.data.basis)?.excludedMissingApproval ?? null : null}
        />
        <VeriDayanagi kpis={kpis} failed={kpisQ.isError} companyBasis={compQ.data ? parseCompanyBasis(compQ.data.basis) : null} />
      </div>
      <OzetEkBolumu query={apiQuery} />
        </>
      )}
    </PageFrame>
  )
}

// ── Göstergeler ─────────────────────────────────────────────────────────────

function neutralCompare(p: Pair | null, fmt: (v: number) => string, reason: string, note?: string): KpiCompare {
  if (!p) return { available: false, reason }
  const ch = pctChange(p.cur, p.prev)
  if (ch === null) return { available: false, reason }
  const flat = Math.abs(ch) < 0.05
  return {
    available: true,
    deltaText: fmtPct(ch, { signed: true }) ?? '',
    tone: 'notr',
    direction: flat ? 'flat' : ch > 0 ? 'up' : 'down',
    note: note ?? `${flat ? 'değişmedi' : ch > 0 ? 'arttı' : 'azaldı'} · bütçe tanımlı değil`,
    cur: p.cur,
    prev: p.prev,
    prevLabel: `önceki dönem ${fmt(p.prev)} · ${reason}`,
  }
}

/** Oran göstergeleri: yönü iyi/kötü olan tek yer (OTIF yukarı iyi, teslim süresi aşağı iyi). */
function judgedCompare(p: Pair | null, higherIsBetter: boolean, unit: string, fmt: (v: number) => string, reason: string, scaleMax?: number): KpiCompare {
  if (!p) return { available: false, reason }
  const d = p.cur - p.prev
  const flat = Math.abs(d) < 0.05
  const better = higherIsBetter ? d > 0 : d < 0
  return {
    available: true,
    deltaText: `${fmtSigned(d) ?? ''} ${unit}`,
    tone: flat ? 'notr' : better ? 'iyi' : 'kotu',
    direction: flat ? 'flat' : d > 0 ? 'up' : 'down',
    note: flat ? 'değişmedi' : better ? 'iyileşiyor' : 'kötüleşiyor',
    cur: p.cur,
    prev: p.prev,
    scaleMax,
    prevLabel: `önceki dönem ${fmt(p.prev)} · hedef yok`,
  }
}

/** Tur 94-E: grup içi alım (harcamadan çıkarılmaz) — ölçülemiyorsa satır yok, gerçek sıfır "0 TL" */
function grupIciMetni(g: Kpis['grupIci']): string | undefined {
  if (!g) return undefined
  const x = fmtScaled(g.deger)
  return `grup içi ${g.altSinir ? 'en az ' : ''}${x ? [x.value, x.scale, 'TL'].filter(Boolean).join(' ') : '0 TL'}`
}

function KpiRow({ kpis, loading, cmp, periodText }: { kpis: Kpis | null; loading: boolean; cmp: Comparison; periodText: string }) {
  const b = kpis?.basis
  const spend = fmtScaled(kpis?.spend)
  const reason = cmp.reason
  const footer = `${periodText}. Karşılaştırma: ${reason}`
  return (
    <div className="dui-grid-4" data-testid="kpi-list">
      <KpiTile
        label="Harcama"
        loading={loading}
        value={spend ? spend.value : null}
        unit={spend ? `${spend.scale} TL`.trim() : undefined}
        sub={grupIciMetni(kpis?.grupIci)}
        compare={donemsizKiyas(cmp, neutralCompare(cmp.spend, (v) => fmtAmount(v) ?? '—', reason))}
        why={
          b
            ? {
                title: 'Harcama nasıl hesaplandı?',
                basis: {
                  formula: 'Σ (KDV hariç kalem tutarı × kalemin kendi kuru)',
                  formulaNote: 'kalem başına · TL olduğu gibi',
                  included: b.spend.n !== null && b.itemCount !== null ? { n: b.spend.n, total: b.itemCount, unit: 'kalem' } : undefined,
                  notes: harcamaNotlari(b.spend),
                  footer,
                },
              }
            : null
        }
      />
      <KpiTile
        label="Sipariş"
        loading={loading}
        value={fmtInt(kpis?.orderCount)}
        sub={kpis?.supplierCount !== null && kpis?.supplierCount !== undefined ? `${fmtInt(kpis.supplierCount)} tedarikçi` : undefined}
        compare={donemsizKiyas(cmp, neutralCompare(cmp.orders, (v) => fmtInt(v) ?? '—', reason, kpis?.supplierCount != null ? `${fmtInt(kpis.supplierCount)} tedarikçi` : undefined))}
        why={
          b
            ? {
                title: 'Sipariş sayısı nasıl hesaplandı?',
                basis: {
                  formula: 'benzersiz sipariş sayısı',
                  formulaNote: 'firma/yıl filtresiyle',
                  notes: [
                    { count: b.itemCount, text: 'kalem bu siparişlerde' },
                    { count: kpis?.supplierCount ?? null, text: 'farklı tedarikçi' },
                  ].filter((n) => n.count !== null),
                  footer,
                },
              }
            : null
        }
      />
      <KpiTile
        label="Tam teslim"
        loading={loading}
        value={kpis?.otif !== null && kpis?.otif !== undefined ? fmtPct(kpis.otif) : null}
        compare={donemsizKiyas(cmp, judgedCompare(cmp.otif, true, 'puan', (v) => fmtPct(v) ?? '—', reason, 100))}
        why={
          b
            ? {
                title: 'Tam teslim nasıl hesaplandı?',
                basis: {
                  formula: 'teslim durumu “OK” kalem / teslim durumu bilinen kalem × 100 · termine bakmaz · iptal kalem paydada değil',
                  formulaNote: 'kalem başına',
                  included:
                    b.otif.n !== null && b.otif.missingStatus !== null
                      ? { n: b.otif.n - b.otif.missingStatus, total: b.otif.n, unit: 'kalem' }
                      : undefined,
                  notes: [
                    { count: b.otif.missingStatus, text: 'kalemde teslim durumu boş; paydada, zamanında teslim SAYILMADI' },
                  ].filter((n) => (n.count ?? 0) > 0),
                  footer,
                },
              }
            : null
        }
      />
      <KpiTile
        label="Ort. teslim süresi"
        loading={loading}
        value={fmtOne(kpis?.leadTime)}
        unit={kpis?.leadTime != null ? 'gün' : undefined}
        compare={donemsizKiyas(cmp, judgedCompare(cmp.lead, false, 'gün', (v) => `${fmtOne(v) ?? '—'} gün`, reason))}
        why={
          b
            ? {
                title: 'Ort. teslim süresi nasıl hesaplandı?',
                basis: {
                  formula: 'ortalama(stok giriş tarihi − onay tarihi; onay yoksa sipariş tarihi)',
                  formulaNote: 'kalem başına · takvim günü',
                  included: b.lead.n !== null && b.itemCount !== null ? { n: b.lead.n, total: b.itemCount, unit: 'kalem' } : undefined,
                  notes: [{ count: b.lead.missingStockDate, text: 'kalemde stok giriş tarihi yok, hesaba girmedi' }, { count: b.lead.onayYok, text: 'kalemde onay tarihi yok — sipariş tarihi kullanıldı' }, { count: b.lead.terminOnce, text: 'kalemde termin onaydan önce (söz verilen süre tutarsız sayılır)' }, { count: b.lead.baslangicYok, text: 'kalemde onay da sipariş tarihi de yok, hesaba girmedi' }].filter(
                    (n) => (n.count ?? 0) > 0,
                  ),
                  footer,
                },
              }
            : null
        }
      />
    </div>
  )
}

// ── Risk defteri ────────────────────────────────────────────────────────────

/** Ek satırın kararı art arda bozması sayılan süre: gerçek titreme milisaniyeler içinde döner, süzgeç/yükleme saniyeler sürer. */
const EK_SATIR_BOZMA_MS = 1000

/**
 * Tur 85 (dip farkı 768'de 113, 1366'da 122 px): risk defteri yalnız iki sütunlu yerleşimde her gruptan bir satır fazla gösterir
 * (boşluk öğeyle dolar). İki sütun: tablet bandı (768–1279, CSS kendiliğinden) ya da masaüstünde `--dengeli`. Üç sütun ve telefon aynı kalır.
 * Titreme yok: tablette karar `dengesiz`e bağlı değil. Masaüstünde `useDengesizSatir` üç sütunda ölçer; defter en kısa kutuysa ek satırlar
 * farkı kapatıp kararı bozabilir (dengeli → değil → dengeli…). Aynı genişlikte art arda ikinci bozmada ek satır o genişlik için kapanır:
 * iki sütun altı satırla sabit kalır.
 */
export function useRiskEkSatir(dengesiz: boolean): boolean {
  const telefon = useMedia(MQ_PHONE)
  const tabletAlti = useMedia(MQ_TABLET_DOWN)
  const [kapaliGenislik, setKapaliGenislik] = useState<number | null>(null)
  const ek = !telefon && (tabletAlti || (dengesiz && kapaliGenislik !== window.innerWidth))
  const iz = useRef({ ek: false, genislik: 0, bozma: 0, son: 0 })
  useLayoutEffect(() => {
    const o = iz.current
    const genislik = window.innerWidth
    const simdi = performance.now()
    if (genislik !== o.genislik || simdi - o.son > EK_SATIR_BOZMA_MS) o.bozma = 0
    const bozdu = !tabletAlti && o.ek && !dengesiz && genislik === o.genislik
    o.ek = ek
    o.genislik = genislik
    if (!bozdu) return
    o.bozma += 1
    o.son = simdi
    if (o.bozma >= 2) setKapaliGenislik(genislik)
  }, [ek, dengesiz, tabletAlti])
  return ek
}

function RiskDefteri({ risk, loading, error, filtered, dengesiz }: { risk: Risk | null; loading: boolean; error: unknown; filtered: boolean; dengesiz: boolean }) {
  const ekSatir = useRiskEkSatir(dengesiz) ? 1 : 0
  const navigate = useNavigate()
  const [sp] = useSearchParams()
  const search = filterSearch(sp)
  const toRisk = () => navigate({ pathname: '/risk', search })
  const { open } = useDrawerStack()
  // E7: satır kimliği varsa çekmece; yoksa (eski yanıt) Risk ekranına git.
  const drawerOr = (ref: { kind: 'siparis' | 'tedarikci' | 'urun'; id: number | null }) => () => (ref.id !== null ? open({ kind: ref.kind, id: ref.id }) : toRisk())
  const link = (
    <Button variant="ghost" onClick={toRisk}>
      Risk ekranı
    </Button>
  )
  if (loading) {
    return (
      <Card title="Risk defteri" labelledBy="risk-defteri" sub="üç tür · toplanmaz" right={link}>
        <Skeleton layout="tablo" satir={6} label="Risk defteri yükleniyor" />
      </Card>
    )
  }
  if (error || !risk) {
    return (
      <Card title="Risk defteri" labelledBy="risk-defteri" sub="üç tür · toplanmaz" right={link}>
        <NoticeCard kind="hata" title="Risk defteri alınamadı">
          {errorText(error)}
        </NoticeCard>
      </Card>
    )
  }
  const ss = singleSourceTotal(risk)
  const li = lateInvoiceTotal(risk)
  const old = oldOrdersTotal(risk)
  const amt = (v: number | null) => fmtAmount(v) ?? 'veri yok'
  const withQual = (t: { truncated: boolean }, v: string) =>
    t.truncated ? (
      <>
        <span className="dui-qualifier">en az</span> {v}
      </>
    ) : (
      v
    )

  const zero = (title: string, body: string, kismiCount: number | null | undefined, kismiText: string) =>
    (kismiCount ?? 0) > 0 ? (
      <NoticeCard kind="kismi" title={title}>
        {fmtInt(kismiCount)} {kismiText}
      </NoticeCard>
    ) : (
      <NoticeCard kind="gercek-sifir" title={title}>
        {body}
      </NoticeCard>
    )

  const thr = risk.basis.old?.thresholdDays ?? null
  const ssAdet = 2 + ekSatir
  const liAdet = 3 + ekSatir
  const oldAdet = 1 + ekSatir
  return (
    <Card title="Risk defteri" labelledBy="risk-defteri" sub="üç tür · toplanmaz" right={link} gap="tight">
      {risk.singleSource.length === 0 ? (
        zero('Tek kaynak riski · 0 ürün', 'Bu gerçek sıfırdır: her ürün birden çok tedarikçiden alınmış.', risk.basis.ss?.unknownProductItems, 'kalemin ürünü tanımsız; tek kaynak kontrolüne girmedi.')
      ) : (
        <LedgerSection
          icon="octagon-alert"
          tone="danger"
          title={`Tek kaynak riski · ${fmtInt(ss.count)} ürün`}
          total={withQual(ss, amt(ss.total))}
          sub={`maruz kalan harcama · ${ss.truncated ? `en büyük ${risk.singleSource.length} ürünün toplamı; ` : ''}ilk ${Math.min(ssAdet, risk.singleSource.length)} ürün gösteriliyor`}
          items={risk.singleSource.slice(0, ssAdet).map((x, i) => ({
            key: `ss${i}`,
            primary: x.product ?? 'adı olmayan ürün',
            value: amt(x.spend),
            onOpen: drawerOr({ kind: 'urun', id: x.productId }),
          }))}
        />
      )}
      {risk.lateInvoice.length === 0 ? (
        zero('Faturası gelmemiş kalem yok · 0 TL', 'Bu gerçek sıfırdır: teslim alınan kalemlerin hepsinde fatura var.', risk.basis.li?.missingInvoiceStatus, 'teslim alınmış kalemde fatura durumu boş; sayılamadı.')
      ) : (
        <LedgerSection
          icon="file-x"
          tone="warn"
          title={`Faturası gelmemiş (tümü) · ${fmtInt(li.count)} tedarikçi`}
          total={withQual(li, amt(li.total))}
          sub={`açık tutar · teslim alındı, fatura eşleşmedi${li.truncated ? ` · ilk ${risk.lateInvoice.length} tedarikçi` : ''}`}
          items={risk.lateInvoice.slice(0, liAdet).map((x, i) => ({
            key: `li${i}`,
            primary: x.supplier ?? 'adı olmayan tedarikçi',
            secondary: x.count !== null ? `${fmtInt(x.count)} kalem` : undefined,
            value: amt(x.amount),
            onOpen: drawerOr({ kind: 'tedarikci', id: x.supplierId }),
          }))}
        />
      )}
      {risk.oldOrders.length === 0 ? (
        zero('Gecikmiş sipariş yok · 0 TL', `Bu gerçek sıfırdır: sipariş tarihinden (yoksa onaydan) ${thr !== null ? `${fmtInt(thr)}+ gün` : 'eşiği'} geçip teslimi bekleyen sipariş yok.`, risk.basis.old?.nullDeliveryStatus, 'kalemde teslim durumu boş; gecikme kontrolüne girmedi.')
      ) : (
        <LedgerSection
          icon="clock"
          tone="warn"
          title={`Gecikmiş · ${fmtInt(old.count)} sipariş${thr !== null ? ` ${fmtInt(thr)}+ gün` : ''}`}
          total={withQual(old, amt(old.total))}
          sub={`açık tutar · en eski ${fmtInt(risk.basis.old?.oldestAge) ?? '—'} gün${old.truncated ? ` · TL etkisi en büyük ${risk.oldOrders.length} sipariş listelendi` : ''}${risk.basis.old?.filterApplied === false ? ' · firma/yıl filtresi bu listeye uygulanmaz' : filtered ? '' : ' · tüm firmalar ve dönemler'}`}
          items={[
            ...risk.oldOrders.slice(0, oldAdet).map((x, i) => ({
              key: `old${i}`,
              primary: `Sipariş ${x.orderNo ?? '—'}`,
              secondary: [x.supplier, x.ageDays !== null ? `${fmtInt(x.ageDays)} gün` : null].filter(Boolean).join(' · '),
              value: amt(x.amount),
              onOpen: drawerOr({ kind: 'siparis', id: x.orderId }),
            })),
            ...(risk.oldOrders.length > oldAdet
              ? [
                  {
                    key: 'old-rest',
                    primary: `Sonraki ${fmtInt(risk.oldOrders.length - oldAdet)} sipariş`,
                    secondary: (() => {
                      const ages = risk.oldOrders.slice(oldAdet).map((x) => x.ageDays).filter((v): v is number => v !== null)
                      return ages.length ? `${Math.min(...ages)}–${Math.max(...ages)} gün` : undefined
                    })(),
                    value: amt(risk.oldOrders.slice(oldAdet).reduce<number | null>((a, x) => (a === null || x.amount === null ? null : a + x.amount), 0)),
                    onOpen: toRisk,
                  },
                ]
              : []),
          ]}
        />
      )}
    </Card>
  )
}

// ── Aylık harcama ───────────────────────────────────────────────────────────

function AylikHarcama({
  cur,
  prev,
  yil,
  loading,
  error,
  excluded,
  kilitli = false,
}: {
  /** X1: önceki yıl verisi yok — gölge ve fark çizilmez */
  kilitli?: boolean
  cur: MonthPoint[] | null
  prev: MonthPoint[] | null
  yil: number | null
  loading: boolean
  error: unknown
  excluded: number | null
}) {
  const multiYear = cur ? new Set(cur.map((p) => p.month.slice(0, 4))).size > 1 : false
  const prevBy = new Map((prev ?? []).map((p) => [p.month.slice(5), p.spend]))
  const bars: Bar[] = (cur ?? []).map((p) => {
    const m = Number(p.month.slice(5)) - 1
    const pv = prev ? (prevBy.get(p.month.slice(5)) ?? null) : undefined
    const label = `${AY[m] ?? p.month}${multiYear ? ` ${p.month.slice(2, 4)}` : ''}`
    return {
      key: p.month,
      label,
      value: p.spend,
      prev: pv,
      title: `${AY_UZUN[m] ?? ''} ${p.month.slice(0, 4)}: ${fmtAmount(p.spend, 'TL') ?? 'veri yok'}${pv !== undefined ? ` · ${Number(p.month.slice(0, 4)) - 1}: ${fmtAmount(pv, 'TL') ?? 'veri yok'}` : ''}`,
    }
  })
  const last = cur?.[cur.length - 1]
  const lastPrev = last ? prevBy.get(last.month.slice(5)) : undefined
  const ch = last && lastPrev !== undefined ? pctChange(last.spend, lastPrev) : null
  const lastName = last ? `${AY_UZUN[Number(last.month.slice(5)) - 1] ?? ''} ${last.month.slice(0, 4)}` : ''

  const legend = (
    <>
      <span className="dui-legend-item">
        <span className="dui-legend-box" />
        {yil ?? 'dönem'}
      </span>
      <span className="dui-legend-item">
        <span className="dui-legend-box dui-legend-box--ghost" />
        {yil ? `${yil - 1} gölge` : 'gölge: yıl seçilince'}
      </span>
    </>
  )
  const legendKilitli = (
    <>
      <span className="dui-legend-item">
        <span className="dui-legend-box" />
        {yil ?? 'dönem'}
      </span>
      <span className="dui-legend-item">{ONCEKI_YIL_YOK.toLocaleLowerCase('tr')} · gölge çizilmez</span>
    </>
  )
  return (
    <Card title="Aylık harcama" labelledBy="aylik-harcama" sub="Mn TL · KDV hariç" right={kilitli ? legendKilitli : legend}>
      {loading ? (
        <Skeleton layout="kart" adet={1} label="Aylık harcama yükleniyor" />
      ) : error ? (
        <NoticeCard kind="hata" title="Aylık harcama alınamadı">
          {errorText(error)}
        </NoticeCard>
      ) : bars.length === 0 ? (
        <EmptyState kind="veri-yok" title="Bu seçimde aylık harcama yok">
          Dönem tarihi (sipariş tarihi, yoksa onay tarihi) olan sipariş kalemi bulunamadı.
        </EmptyState>
      ) : (
        <BarTrend
          bars={bars}
          label="Aylık harcama"
          formatValue={(v) => fmtOne(v / 1e6) ?? '—'}
          footer={
            <>
              {last && (
                <>
                  {lastName} {fmtAmount(last.spend, 'TL') ?? 'veri yok'}
                  {ch !== null ? (
                    <>
                      , geçen yılın aynı ayına göre <span className="dui-num">{fmtPct(ch, { signed: true })}</span> ({ch > 0 ? 'arttı' : ch < 0 ? 'azaldı' : 'değişmedi'}).
                    </>
                  ) : (
                    <>{kilitli ? `; ${ONCEKI_YIL_YOK.toLocaleLowerCase('tr')}, fark çizilmez.` : '; geçen yılın aynı ayı: veri yok.'}</>
                  )}
                </>
              )}{' '}
              {excluded ? `${fmtInt(excluded)} kalemin onay ve sipariş tarihi yok; grafikte yer almaz.` : ''}
            </>
          }
        />
      )}
    </Card>
  )
}

// ── Veri dayanağı ───────────────────────────────────────────────────────────

function VeriDayanagi({ kpis, failed, companyBasis }: { kpis: Kpis | null; failed: boolean; companyBasis: ReturnType<typeof parseCompanyBasis> }) {
  const firmaVeriYok = useFirmaVeriYokMetni()
  const b = kpis?.basis
  const items: ReactNode[] = []
  if (b) {
    if (b.dateMin && b.dateMax) {
      items.push(
        <NoticeCard key="aralik" kind="bilgi" title={`Veri aralığı ${fmtDate(b.dateMin) ?? b.dateMin.slice(0, 10)} – ${fmtDate(b.dateMax) ?? b.dateMax.slice(0, 10)}`}>
          {fmtInt(b.orderCount) ?? '—'} sipariş, {fmtInt(b.itemCount) ?? '—'} kalem (dönem tarihine göre: sipariş tarihi, yoksa onay tarihi).
        </NoticeCard>,
      )
    }
    if ((b.lead.missingStockDate ?? 0) > 0) {
      items.push(
        <NoticeCard key="stok" kind="veri-yok" title={`${fmtInt(b.lead.missingStockDate)} kalemde stok giriş tarihi yok`}>
          Teslim süresi bu kalemler hariç hesaplandı.
        </NoticeCard>,
      )
    }
    if ((b.otif.missingStatus ?? 0) > 0) {
      items.push(
        <NoticeCard key="otif" kind="veri-yok" title={`${fmtInt(b.otif.missingStatus)} kalemde teslim durumu boş`}>
          Tam teslim paydasına girmedi (durumu bilinmiyor).
        </NoticeCard>,
      )
    }
    if ((b.spend.missingAmount ?? 0) > 0) {
      items.push(
        <NoticeCard key="tutar" kind="veri-yok" title={`${fmtInt(b.spend.missingAmount)} kalemde tutar yok`}>
          Harcamaya girmedi; 0 gösterilmedi.
        </NoticeCard>,
      )
    }
    if ((b.spend.nonTry ?? 0) > 0) {
      items.push(
        <NoticeCard key="doviz" kind={(b.spend.missingRate ?? 0) > 0 ? 'kismi' : 'bilgi'} title={`${fmtInt(b.spend.nonTry)} kalem dövizli`}>
          {dovizCevrildiMetni(b.spend)}
          {(b.spend.missingRate ?? 0) > 0 ? ` ${kurYokNotu(b.spend)}` : ''}
        </NoticeCard>,
      )
    }
  }
  if (companyBasis && (companyBasis.withoutItems ?? 0) > 0 && companyBasis.companyCount !== null && companyBasis.withoutItems !== null) {
    items.push(
      <NoticeCard key="firma" kind="kismi" title={firmaVeriYok.metin(companyBasis.withoutItems)}>
        Toplamlar {fmtInt(companyBasis.companyCount)} firmanın {fmtInt(companyBasis.companyCount - companyBasis.withoutItems)}’ini kapsar.
      </NoticeCard>,
    )
  }
  return (
    <Card title="Veri dayanağı" labelledBy="veri-dayanagi" sub="bu sayfadaki her sayı">
      <div className="dui-stack">
        {items.length > 0 ? (
          items
        ) : b ? (
          <NoticeCard kind="gercek-sifir" title="Eksik alan bulunmadı">
            Göstergelerin dayandığı alanların hepsi dolu.
          </NoticeCard>
        ) : failed || kpis ? (
          <NoticeCard kind="hata" title="Dayanak alınamadı">
            Göstergelerin kaç kayıttan hesaplandığı bilinmiyor.
          </NoticeCard>
        ) : (
          <Skeleton layout="kart" adet={1} label="Veri dayanağı yükleniyor" />
        )}
      </div>
    </Card>
  )
}
