import { useEffect, useMemo, useRef } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { useApiGet, useApiGetWithBasis } from '../../api/query'
import { errorCode, errorText } from '../../components/ErrorBox'
import { filterSearch, oncekiYilSorgusu, useFilters } from '../../shell/filters'
import { Bilgi, BilgiToplayiciContext, Button, DecisionHeader, ErrorState, Icon, KpiTile, MQ_PHONE, Skeleton, Tabs, fmtDate, fmtInt, fmtOne, fmtPct, fmtScaled, useBilgiToplayici, useMedia } from '../../ui'
import { buildComparison, buildDecision, donemsizKiyas, useOncekiYilKilidi } from '../ozet/karar'
import { ParaninYolu } from '../ozet/ParaninYolu'
import { parseCompanyBasis, parseFlowBasis, parseFlows, parseKpis, parseRisk, parseTrend } from '../ozet/veri'
import { buildRiskSentence } from '../RiskPage'
import { parseRiskData } from '../satinalma/veri'
import { bekleyenler } from './bekleyenler'
import { BekleyenSatiri, notr, yargili } from './MobilOzet'
import { FirmaYetkisiz, firmaYetkisizMi, useFirmaVeriYokMetni } from './FirmaYetkisi'
import { BaglantiSeridi } from '../../shell/BaglantiSeridi'

/**
 * Tablet toplantı modu (tablet-toplanti): sunum görünümü — büyük yazı, kaydırarak görünümler, SALT OKUNUR
 * (düzenleme/filtre kromu yok). Görünüm URL'de (`?gorunum=`) → paylaşılabilir, geri tuşu çalışır.
 */
export const GORUNUMLER = [
  { id: 'ozet', ad: 'Özet' },
  { id: 'riskler', ad: 'Riskler' },
] as const
type GorunumId = (typeof GORUNUMLER)[number]['id']

export function TabletToplanti() {
  const [sp, setSp] = useSearchParams()
  const navigate = useNavigate()
  const { apiQuery, yil, firma } = useFilters()
  const filtered = yil !== null || firma !== null
  const idx = Math.max(0, GORUNUMLER.findIndex((g) => g.id === sp.get('gorunum')))
  const g: GorunumId = GORUNUMLER[idx]?.id ?? 'ozet'
  const git = (i: number) => {
    const n = GORUNUMLER[(i + GORUNUMLER.length) % GORUNUMLER.length]
    if (!n) return
    setSp((prev) => {
      const next = new URLSearchParams(prev)
      next.set('gorunum', n.id)
      return next
    })
  }
  const cik = () => navigate({ pathname: '/ozet', search: filterSearch(sp) })

  // Klavye (sunum kumandası) ve parmakla yana kaydırma
  const gitRef = useRef(git)
  const cikRef = useRef(cik)
  useEffect(() => {
    gitRef.current = git
    cikRef.current = cik
  })
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key === 'ArrowRight' || e.key === 'PageDown') gitRef.current(idx + 1)
      else if (e.key === 'ArrowLeft' || e.key === 'PageUp') gitRef.current(idx - 1)
      else if (e.key === 'Escape') cikRef.current()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [idx])
  const x0 = useRef<number | null>(null)

  const prevQuery = useMemo(() => oncekiYilSorgusu(apiQuery), [apiQuery])   // Tur 83-G: alan süzgeci de gider
  const kpisQ = useApiGet('/api/analytics/kpis', { query: apiQuery })
  const kpisPrevQ = useApiGet('/api/analytics/kpis', { query: prevQuery }, { enabled: yil !== null })
  const trendQ = useApiGetWithBasis('/api/analytics/monthly-trend', { query: apiQuery })
  const trendPrevQ = useApiGetWithBasis('/api/analytics/monthly-trend', { query: prevQuery }, { enabled: yil !== null })
  const flowQ = useApiGetWithBasis('/api/analytics/sankey', { query: apiQuery })
  const riskQ = useApiGet('/api/analytics/risk', { query: apiQuery })
  // T12: telefonla aynı dört tür (onay kaydı boş dahil) — uyum sorgusu olmadan liste üç türde kalıyordu
  const uyumQ = useApiGet('/api/analytics/uyum', { query: apiQuery })
  const compQ = useApiGetWithBasis('/api/analytics/companies')

  const kpis = kpisQ.data !== undefined ? parseKpis(kpisQ.data) : null
  const kpisPrev = kpisPrevQ.data !== undefined ? parseKpis(kpisPrevQ.data) : null
  // X1: önceki yıl verisi yoksa karşılaştırma kilitli — fark çizilmez (Özet ve kabuk çipiyle aynı karar)
  const kilitli = useOncekiYilKilidi(yil, firma).locked
  const cmp = buildComparison(yil, trendQ.data ? parseTrend(trendQ.data.data) : null, trendPrevQ.data ? parseTrend(trendPrevQ.data.data) : null, kpis, kpisPrev, kilitli)
  const flows = flowQ.data ? parseFlows(flowQ.data.data) : null
  const riskOzet = riskQ.data !== undefined ? parseRisk(riskQ.data) : null
  const riskData = riskQ.data !== undefined ? parseRiskData(riskQ.data) : null
  const cb = compQ.data ? parseCompanyBasis(compQ.data.basis) : null
  const firmaVeriYok = useFirmaVeriYokMetni()
  const b = kpis?.basis
  const spend = fmtScaled(kpis?.spend)
  const yetkisiz = kpisQ.isError && firmaYetkisizMi(kpisQ.error, firma !== null)
  // Tur 86: telefonda bilgi simgeleri "Bilgi" alt sayfasında toplanır, tazelik tek satır (tam hali orada)
  const telefon = useMedia(MQ_PHONE)
  const bilgi = useBilgiToplayici()
  const firmaYazi = firma ? `#${firma}` : 'tüm yetkili firmalar'
  const veriYazi = b?.dateMax ? `Veri aralığı sonu ${fmtDate(b.dateMax) ?? b.dateMax.slice(0, 10)}` : 'Veri aralığı bilinmiyor'
  const eksikFirma = cb && (cb.withoutItems ?? 0) > 0 ? firmaVeriYok.metin(cb.withoutItems) : null
  const kisaTazelik = [b?.dateMax ? `Veri sonu ${fmtDate(b.dateMax) ?? b.dateMax.slice(0, 10)}` : 'Veri sonu bilinmiyor', eksikFirma ? 'kısmi' : null, firma ? `#${firma}` : 'tüm firmalar', yil ?? 'tüm yıllar']
    .filter((x) => x !== null)
    .join(' · ')

  return (
    <BilgiToplayiciContext.Provider value={telefon ? bilgi.deger : null}>
    <div className="dui-meeting" data-testid="toplanti-modu">
      <header className="dui-meeting__bar">
        {!telefon && (
          <>
            <span className="dui-brand">
              <Icon name="route" size={18} />
              <span className="dui-brand__name">Satınalma</span>
            </span>
            <span className="dui-freshness">
              <Icon name="eye" size={14} /> toplantı modu · salt okunur
            </span>
          </>
        )}
        {/* Mesaj 40: görünüm seçimi tek Tabs bileşeni (sığan sekmeler; toplantıda taşma menüsü yok) */}
        <div className="dui-meeting__tabs">
          <Tabs
            size="md"
            overflow={false}
            items={GORUNUMLER.map((v) => ({ key: v.id, label: v.ad }))}
            active={g}
            onChange={(k) => git(GORUNUMLER.findIndex((v) => v.id === k))}
            label="Görünümler"
            idBase="toplanti"
          />
        </div>
        {!telefon && (
          <span className="dui-meeting__count">
            {idx + 1} / {GORUNUMLER.length}
          </span>
        )}
        {telefon && bilgi.n > 0 && <Button onClick={bilgi.ac}>Bilgi</Button>}
        <Button icon="x" onClick={cik}>
          Çık
        </Button>
      </header>
      <BaglantiSeridi />
      <main
        className="dui-meeting__body"
        key={g}
        id="toplanti-panel"
        onPointerDown={(e) => {
          x0.current = e.clientX
        }}
        onPointerUp={(e) => {
          if (x0.current === null) return
          const dx = e.clientX - x0.current
          x0.current = null
          if (Math.abs(dx) > 80) git(idx + (dx < 0 ? 1 : -1))
        }}
      >
        {telefon ? (
          <p className="dui-freshness dui-meeting__tazelik" data-testid="toplanti-tazelik">
            <span>{kisaTazelik}</span>
            <Bilgi label="Toplantı kapsamı" title="Toplantı kapsamı" testId="toplanti-kapsam">
              <span className="dui-stack">
                <span>Toplantı modu · salt okunur</span>
                <span>Firma: {firmaYazi}</span>
                <span>Dönem: {yil ?? 'tüm yıllar'}</span>
                <span>{veriYazi}</span>
                {eksikFirma && <span>{eksikFirma}</span>}
              </span>
            </Bilgi>
          </p>
        ) : (
          <p className="dui-freshness">
            <span>Firma: {firmaYazi}</span>
            <span>Dönem: {yil ?? 'tüm yıllar'}</span>
            <span>{veriYazi}</span>
            {eksikFirma && <span>{eksikFirma}</span>}
          </p>
        )}
        {yetkisiz ? (
          <FirmaYetkisiz hata={kpisQ.error} />
        ) : g === 'ozet' ? (
          <>
            <DecisionHeader
              title="Toplantı · Özet"
              parts={buildDecision({ yil, kpis, comparison: cmp, flows, risk: riskOzet, filtered })}
              status={
                kpisQ.isPending ? (
                  <Skeleton layout="cumle" label="Karar cümlesi yükleniyor" />
                ) : kpisQ.isError ? (
                  <ErrorState title="Özet alınamadı" message={errorText(kpisQ.error)} code={errorCode(kpisQ.error)} onRetry={() => void kpisQ.refetch()} />
                ) : undefined
              }
            />
            <div className="dui-grid-4">
              <KpiTile label="Harcama" loading={kpisQ.isPending} value={spend?.value ?? null} unit={spend ? `${spend.scale} TL`.trim() : undefined} compare={donemsizKiyas(cmp, notr(cmp.spend, cmp.reason))} />
              <KpiTile label="Sipariş" loading={kpisQ.isPending} value={fmtInt(kpis?.orderCount)} compare={donemsizKiyas(cmp, notr(cmp.orders, cmp.reason))} />
              <KpiTile label="Tam teslim" loading={kpisQ.isPending} value={kpis?.otif != null ? fmtPct(kpis.otif) : null} compare={donemsizKiyas(cmp, yargili(cmp.otif, true, 'puan', cmp.reason))} />
              <KpiTile label="Teslim süresi" loading={kpisQ.isPending} value={fmtOne(kpis?.leadTime)} unit={kpis?.leadTime != null ? 'gün' : undefined} compare={donemsizKiyas(cmp, yargili(cmp.lead, false, 'gün', cmp.reason))} />
            </div>
            <ParaninYolu
              rows={flows}
              basis={flowQ.data ? parseFlowBasis(flowQ.data.basis) : null}
              loading={flowQ.isPending}
              error={flowQ.isError ? flowQ.error : null}
              risk={riskOzet}
              filtered={filtered}
            />
          </>
        ) : (
          <>
            <DecisionHeader
              title="Toplantı · Riskler"
              parts={riskData ? buildRiskSentence(riskData) : []}
              status={
                riskQ.isPending ? (
                  <Skeleton layout="cumle" label="Risk cümlesi yükleniyor" />
                ) : riskQ.isError ? (
                  <ErrorState title="Risk verisi alınamadı" message={errorText(riskQ.error)} code={errorCode(riskQ.error)} onRetry={() => void riskQ.refetch()} />
                ) : undefined
              }
            />
            {riskData && (
              <div className="dui-touchlist">
                {bekleyenler(riskQ.data, uyumQ.data)
                  .slice(0, 8)
                  .map((x) => (
                    <BekleyenSatiri
                      key={x.sira}
                      b={x}
                      onOpen={
                        x.anahtar
                          ? () => navigate({ pathname: '/risk', search: `${filterSearch(sp) ? `${filterSearch(sp)}&` : '?'}risk=${encodeURIComponent(x.anahtar ?? '')}` })
                          : undefined
                      }
                    />
                  ))}
              </div>
            )}
          </>
        )}
      </main>
      <footer className="dui-meeting__foot">
        <span>kaydır ya da ← → : görünümler · Esc: çık</span>
        <Button variant="ghost" icon="arrow-right" onClick={() => git(idx + 1)}>
          sonraki: {GORUNUMLER[(idx + 1) % GORUNUMLER.length]?.ad}
        </Button>
      </footer>
      {telefon && bilgi.sayfa}
    </div>
    </BilgiToplayiciContext.Provider>
  )
}
