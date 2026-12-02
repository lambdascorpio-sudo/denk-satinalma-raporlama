import { useLayoutEffect, useMemo, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { useApiGet, useApiGetWithBasis } from '../../api/query'
import { buildUrl } from '../../api/client'
import { useDisaAktar } from '../../components/indirme'
import { useExcelEylemi } from '../../components/IndirmeBildirimi'
import { errorCode, errorText } from '../../components/ErrorBox'
import { filterSearch, oncekiYilSorgusu, useFilters } from '../../shell/filters'
import { VeriEskiSeridi } from '../satinalma/VeriEskiSeridi'
import {
  ActionBar,
  Button,
  DecisionHeader,
  EmptyState,
  ErrorState,
  Icon,
  KpiTile,
  PageFrame,
  Skeleton,
  TouchRow,
  fmtAmount,
  fmtDate,
  fmtInt,
  fmtOne,
  fmtPct,
  fmtScaled,
  fmtSigned,
  pctChange,
  type KpiCompare,
  type SentencePart,
} from '../../ui'
import { buildComparison, donemsizKiyas, useOncekiYilKilidi, type Pair } from '../ozet/karar'
import { harcamaNotlari, parseCompanyBasis, parseKpis, parseTrend, type Kpis } from '../ozet/veri'
import { parseRiskData, riskIslemSayilari, riskSayaci } from '../satinalma/veri'
import { bekleyenler, TUR_IKON, type Bekleyen } from './bekleyenler'
import { FirmaYetkisiz, firmaYetkisizMi, useFirmaVeriYokMetni } from './FirmaYetkisi'
import { HARITA_PARAM } from './mobilEkran'

const OZET_SATIR = 4

/** "Paranın yolu" adresi: süzgeç + harita işareti (işaretsiz /analizler/harcama telefonda Harcama analizini açar) */
export function haritaAdresi(keep: string): string {
  const s = new URLSearchParams(keep)
  s.set(HARITA_PARAM, '1')
  return `?${s.toString()}`
}

/**
 * Tur 94-E Z: bekleyen listesinin altından alt menüye (ana alanın alt payı) kadar kaç satır daha sığar; eksi = taşan
 * satır. Liste dolu değilse (yükleniyor/boş/hata) ya da ölçülemezse null — satır sayısı değişmez.
 */
export function ekSatirSayisi(kutu: HTMLElement | null): number | null {
  const main = kutu?.closest('main')
  const cerceve = kutu?.parentElement
  const son = kutu?.lastElementChild
  if (!kutu || !main || !cerceve || !son || !kutu.hasAttribute('data-dolu')) return null
  const h = son.getBoundingClientRect().height
  if (!(h > 0)) return null
  const sinir = window.innerHeight - (parseFloat(getComputedStyle(main).paddingBottom) || 0)
  const bos = sinir - (cerceve.getBoundingClientRect().bottom + window.scrollY)
  return Math.floor(bos / h)
}

export function notr(p: Pair | null, reason: string): KpiCompare {
  const ch = p ? pctChange(p.cur, p.prev) : null
  if (!p || ch === null) return { available: false, reason }
  const flat = Math.abs(ch) < 0.05
  return {
    available: true,
    deltaText: fmtPct(ch, { signed: true }) ?? '',
    tone: 'notr',
    direction: flat ? 'flat' : ch > 0 ? 'up' : 'down',
    note: flat ? 'değişmedi' : ch > 0 ? 'arttı' : 'azaldı',
    cur: p.cur,
    prev: p.prev,
    prevLabel: `önceki dönem · ${reason}`,
  }
}

export function yargili(p: Pair | null, yukariIyi: boolean, birim: string, reason: string): KpiCompare {
  if (!p) return { available: false, reason }
  const d = p.cur - p.prev
  const flat = Math.abs(d) < 0.05
  const iyi = yukariIyi ? d > 0 : d < 0
  return {
    available: true,
    deltaText: `${fmtSigned(d) ?? ''} ${birim}`,
    tone: flat ? 'notr' : iyi ? 'iyi' : 'kotu',
    direction: flat ? 'flat' : d > 0 ? 'up' : 'down',
    note: flat ? 'değişmedi' : iyi ? 'iyileşiyor' : 'kötüleşiyor',
    cur: p.cur,
    prev: p.prev,
    prevLabel: `önceki dönem · ${reason}`,
  }
}

/**
 * Kısa cümle (mobil-ozet): bekleyen konu sayısı. Tur 94-E: harcama hemen altındaki Harcama göstergesinde (değer + fark)
 * yazılı — cümlede tekrar etmez; yalnız konu sayısı bilinmiyorsa (uyum ucu yok) cümle harcamayla kurulur. Veri yoksa parça düşer.
 */
export function kisaCumle(kpis: Kpis | null, spendPair: Pair | null, konu: number | null): SentencePart[] {
  const parts: SentencePart[] = []
  const s = konu === null ? fmtAmount(kpis?.spend) : null
  if (s) {
    const ch = spendPair ? pctChange(spendPair.cur, spendPair.prev) : null
    const basis = kpis?.basis
    const detail = `Σ KDV hariç kalem tutarı × kalemin kendi kuru (TL olduğu gibi).${basis?.spend.n != null && basis.itemCount != null ? ` ${fmtInt(basis.spend.n)} / ${fmtInt(basis.itemCount)} kalem hesaba girdi.` : ''}`
    if (ch !== null) {
      parts.push('Harcama ', { text: fmtPct(ch, { signed: true }) ?? '', mono: true, title: 'Değişim · dayanak', detail: 'Önceki yılın aynı aylarıyla (onay tarihli kalemler).' }, ch >= 0 ? ' arttı: ' : ' azaldı: ')
    } else {
      parts.push('Harcama ')
    }
    parts.push({ text: `${s} TL`, mono: true, title: 'Harcama · dayanak', detail }, '.')
  }
  if (konu !== null) {
    if (parts.length) parts.push(' ')
    parts.push(konu > 0 ? 'Sizi bekleyen ' : 'Sizi bekleyen konu yok', ...(konu > 0 ? [{ text: `${fmtInt(konu)} konu`, tone: 'uyari' as const, title: 'Bekleyen konular', detail: 'Gecikmiş sipariş + faturası gelmemiş (tümü) tedarikçi + tek kaynaklı ürün + onay kaydı boş sipariş sayısı (Risk sayacıyla aynı tanım). Tutarları toplanmaz: birimleri farklı.' }, ' var.'] : ['.']))
  }
  return parts
}

/**
 * Tur 94-E: satır iki satırda biter (sarmaz): 1) ad · alt (kim/ne), 2) durum · ek (ne oldu, tarih). Durum (ör. "542 gündür
 * teslim yok") ikinci satırın BAŞINDA — kesilen kısım sondaki tarih olur, süre kaybolmaz. Ekran okuyucu tam başlığı
 * (ad · durum) okur; görünen durum ikinci kez okunmaz.
 */
export function BekleyenSatiri({ b, onOpen }: { b: Bekleyen; onOpen?: () => void }) {
  const ikinci = b.durum || b.ek
  return (
    <TouchRow
      icon={<Icon name={TUR_IKON[b.tur]} size={18} />}
      tone={b.tur === 'tekkaynak' ? 'tehlike' : 'uyari'}
      primary={
        <>
          {b.ad}
          {b.durum && <span className="dui-sr">{` · ${b.durum}`}</span>}
          {b.alt && ` · ${b.alt}`}
        </>
      }
      secondary={
        ikinci ? (
          <>
            {b.durum && <span aria-hidden="true">{b.durum}</span>}
            {b.durum && b.ek ? ' · ' : ''}
            {b.ek}
          </>
        ) : undefined
      }
      value={fmtAmount(b.tutar) ?? 'veri yok'}
      unit={b.birim}
      onOpen={onOpen}
    />
  )
}

/** Cepteki özet (390): "Beni bekleyen bir şey var mı?" — kısa cümle, kaydırmalı KPI, bekleyenler, tazelik. */
export function MobilOzet() {
  const { apiQuery, yil, firma } = useFilters()
  const [sp] = useSearchParams()
  const navigate = useNavigate()
  const firmaVeriYok = useFirmaVeriYokMetni()
  const keep = filterSearch(sp)
  const prevQuery = useMemo(() => oncekiYilSorgusu(apiQuery), [apiQuery])   // Tur 83-G: alan süzgeci de gider

  const kpisQ = useApiGet('/api/analytics/kpis', { query: apiQuery })
  const kpisPrevQ = useApiGet('/api/analytics/kpis', { query: prevQuery }, { enabled: yil !== null })
  const trendQ = useApiGetWithBasis('/api/analytics/monthly-trend', { query: apiQuery })
  const trendPrevQ = useApiGetWithBasis('/api/analytics/monthly-trend', { query: prevQuery }, { enabled: yil !== null })
  const riskQ = useApiGet('/api/analytics/risk', { query: apiQuery })
  // T12D: "Sizi bekleyen N konu" = üst çubuk Risk sayacı ve telefon Risk başlığıyla TEK tanım (dört tür; onay kaydı boş uyum ucundan)
  const uyumQ = useApiGet('/api/analytics/uyum', { query: apiQuery })
  const compQ = useApiGetWithBasis('/api/analytics/companies')
  // X1: önceki yıl verisi yoksa karşılaştırma kilitli — fark/gölge çizilmez (Özet ve kabuk çipiyle aynı karar)
  const kilitli = useOncekiYilKilidi(yil, firma).locked
  // Tur 60-A: telefonda da pano Excel'i (masaüstü Özet ile aynı dosya; "Eylemler" alt sayfası)
  const da = useDisaAktar({ secimSayisi: 0, secimUrl: null, listeUrl: buildUrl('/api/export/ozet.xlsx', null, apiQuery) })
  const excel = useExcelEylemi(da, { sayi: 'Her kart ayrı sayfa', testId: 'mobil-ozet-excel' })
  const liste = useMemo(() => (riskQ.data !== undefined ? bekleyenler(riskQ.data) : []), [riskQ.data])
  // Tur 94-E Z: alt menüye kadar boş kalan yer daha çok bekleyen satırıyla dolar (en az OZET_SATIR; satır uzatılmaz)
  const listeRef = useRef<HTMLDivElement>(null)
  const [satir, setSatir] = useState(OZET_SATIR)
  const ustSinir = Math.max(OZET_SATIR, liste.length)
  // Satır yükseklikleri farklıysa +1/−1 gidip gelmesin: ölçüm başına en çok 4 düzeltme, boyut değişince sıfırlanır
  const ayar = useRef(0)
  useLayoutEffect(() => { ayar.current = 0 }, [liste])
  useLayoutEffect(() => {
    const olc = () => {
      const ek = ekSatirSayisi(listeRef.current)
      if (ek === null || ek === 0 || ayar.current >= 4) return
      ayar.current += 1
      setSatir((n) => Math.min(ustSinir, Math.max(OZET_SATIR, n + ek)))
    }
    const yeniden = () => { ayar.current = 0; olc() }
    olc()
    window.addEventListener('resize', yeniden)
    return () => window.removeEventListener('resize', yeniden)
  })

  if (kpisQ.isError && firmaYetkisizMi(kpisQ.error, firma !== null)) {
    return (
      <PageFrame density="pano" className="page dui-pocket" baslik="Özet" baslikSinifi="dui-sr">
        <FirmaYetkisiz hata={kpisQ.error} />
      </PageFrame>
    )
  }

  const kpis = kpisQ.data !== undefined ? parseKpis(kpisQ.data) : null
  const kpisPrev = kpisPrevQ.data !== undefined ? parseKpis(kpisPrevQ.data) : null
  const cmp = buildComparison(
    yil,
    trendQ.data ? parseTrend(trendQ.data.data) : null,
    trendPrevQ.data ? parseTrend(trendPrevQ.data.data) : null,
    kpis,
    kpisPrev,
    kilitli,
  )
  const risk = riskQ.data !== undefined ? parseRiskData(riskQ.data) : null
  const konu = risk && uyumQ.data !== undefined ? riskSayaci(riskIslemSayilari(risk, uyumQ.data)) : null
  const b = kpis?.basis
  const spend = fmtScaled(kpis?.spend)
  const cb = compQ.data ? parseCompanyBasis(compQ.data.basis) : null
  const toRisk = (anahtar?: string) =>
    navigate({ pathname: '/risk', search: anahtar ? `${keep ? `${keep}&` : '?'}risk=${encodeURIComponent(anahtar)}` : keep })

  return (
    // Mesaj 40: telefon özeti de tek çerçevede (pano yoğunluğu); ad + cümle DecisionHeader'da (gizli h1 + Answer)
    <PageFrame density="pano" className="page dui-pocket dui-pocket--dolu" telefonUstEylem eylemler={<ActionBar eylemler={{ excel }} label="Özet eylemleri" />}>
      <DecisionHeader
        title="Özet"
        parts={kisaCumle(kpis, cmp.spend, konu)}
        status={
          kpisQ.isPending ? (
            <Skeleton layout="cumle" label="Karar cümlesi yükleniyor" />
          ) : kpisQ.isError ? (
            <ErrorState title="Özet alınamadı" message={<>{errorText(kpisQ.error)} — ekranda eski sayı bırakılmaz.</>} onRetry={() => void kpisQ.refetch()} />
          ) : undefined
        }
      >
        <VeriEskiSeridi />
      </DecisionHeader>

      {!kpisQ.isError && (
        <div className="dui-kpi-rail" data-testid="kpi-list" aria-label="Göstergeler (yana kaydırın)" role="group">
          <KpiTile
            label="Harcama"
            loading={kpisQ.isPending}
            value={spend ? spend.value : null}
            unit={spend ? `${spend.scale} TL`.trim() : undefined}
            compare={donemsizKiyas(cmp, notr(cmp.spend, cmp.reason))}
            why={
              b
                ? {
                    title: 'Harcama nasıl hesaplandı?',
                    basis: {
                      formula: 'Σ (KDV hariç kalem tutarı × kalemin kendi kuru)',
                      included: b.spend.n !== null && b.itemCount !== null ? { n: b.spend.n, total: b.itemCount, unit: 'kalem' } : undefined,
                      notes: harcamaNotlari(b.spend),
                    },
                  }
                : null
            }
          />
          <KpiTile
            label="Tam teslim"
            loading={kpisQ.isPending}
            value={kpis?.otif != null ? fmtPct(kpis.otif) : null}
            compare={donemsizKiyas(cmp, yargili(cmp.otif, true, 'puan', cmp.reason))}
            why={
              b
                ? {
                    title: 'Tam teslim nasıl hesaplandı?',
                    basis: {
                      formula: 'teslim durumu “OK” kalem / teslim durumu bilinen kalem × 100 · termine bakmaz · iptal kalem paydada değil',
                      included: b.otif.n !== null && b.otif.missingStatus !== null ? { n: b.otif.n - b.otif.missingStatus, total: b.otif.n, unit: 'kalem' } : undefined,
                      notes: [{ count: b.otif.missingStatus, text: 'kalemde teslim durumu boş; zamanında teslim SAYILMADI' }].filter((n) => (n.count ?? 0) > 0),
                    },
                  }
                : null
            }
          />
          <KpiTile
            label="Sipariş"
            loading={kpisQ.isPending}
            value={fmtInt(kpis?.orderCount)}
            sub={kpis?.supplierCount != null ? `${fmtInt(kpis.supplierCount)} tedarikçi` : undefined}
            compare={donemsizKiyas(cmp, notr(cmp.orders, cmp.reason))}
          />
          <KpiTile
            label="Ort. teslim süresi"
            loading={kpisQ.isPending}
            value={fmtOne(kpis?.leadTime)}
            unit={kpis?.leadTime != null ? 'gün' : undefined}
            compare={donemsizKiyas(cmp, yargili(cmp.lead, false, 'gün', cmp.reason))}
            why={
              b
                ? {
                    title: 'Ort. teslim süresi nasıl hesaplandı?',
                    basis: {
                      formula: 'ortalama(stok giriş tarihi − onay tarihi; onay yoksa sipariş tarihi)',
                      included: b.lead.n !== null && b.itemCount !== null ? { n: b.lead.n, total: b.itemCount, unit: 'kalem' } : undefined,
                      notes: [{ count: b.lead.missingStockDate, text: 'kalemde stok giriş tarihi yok, hesaba girmedi' }, { count: b.lead.onayYok, text: 'kalemde onay tarihi yok — sipariş tarihi kullanıldı' }, { count: b.lead.terminOnce, text: 'kalemde termin onaydan önce (söz verilen süre tutarsız sayılır)' }, { count: b.lead.baslangicYok, text: 'kalemde onay da sipariş tarihi de yok, hesaba girmedi' }].filter((n) => (n.count ?? 0) > 0),
                    },
                  }
                : null
            }
          />
        </div>
      )}

      <div ref={listeRef} className="dui-touchlist" aria-labelledby="bekleyenler-baslik" data-dolu={!riskQ.isPending && !riskQ.isError && liste.length > 0 ? '' : undefined}>
        <div className="dui-touchlist__head">
          <h2 id="bekleyenler-baslik">Sizi bekleyenler</h2>
          <Button variant="ghost" onClick={() => toRisk()}>
            Tümü{konu !== null ? ` · ${fmtInt(konu)}` : ''}
          </Button>
        </div>
        {riskQ.isPending ? (
          <Skeleton layout="tablo" label="Bekleyenler yükleniyor" />
        ) : riskQ.isError ? (
          firmaYetkisizMi(riskQ.error, firma !== null) ? (
            <FirmaYetkisiz hata={riskQ.error} />
          ) : (
            <ErrorState title="Bekleyenler alınamadı" message={errorText(riskQ.error)} code={errorCode(riskQ.error)} onRetry={() => void riskQ.refetch()} />
          )
        ) : liste.length === 0 ? (
          <EmptyState kind="veri-yok" title="Sizi bekleyen konu yok">
            Gecikmiş sipariş, faturası gelmemiş (tümü) kalem ve tek kaynaklı ürün bulunmadı.
          </EmptyState>
        ) : (
          liste.slice(0, satir).map((x) => <BekleyenSatiri key={x.sira} b={x} onOpen={x.anahtar ? () => toRisk(x.anahtar ?? undefined) : undefined} />)
        )}
      </div>

      <div className="dui-pocket__alt">
        <Button icon="route" onClick={() => navigate({ pathname: '/analizler/harcama', search: haritaAdresi(keep) })}>
          Paranın yolu
        </Button>
        <p className="dui-freshness" data-testid="tazelik">
          <span>
            <Icon name="database" size={14} />{' '}
            {/* Tur 94-E Z: düğmeyle aynı satıra sığsın — "Veri aralığı" ekran okuyucuda, görünen yalnız simge + tarih */}
            {b?.dateMax ? (
              <>
                <span className="dui-sr">Veri aralığı </span>
                {`${fmtDate(b.dateMin) ?? '—'} – ${fmtDate(b.dateMax) ?? b.dateMax.slice(0, 10)}`}
              </>
            ) : (
              'Veri aralığı bilinmiyor'
            )}
          </span>
          {cb && (cb.withoutItems ?? 0) > 0 && (
            <span>
              <Icon name="pie-chart" size={14} /> {firmaVeriYok.metin(cb.withoutItems)}
            </span>
          )}
        </p>
      </div>
    </PageFrame>
  )
}
